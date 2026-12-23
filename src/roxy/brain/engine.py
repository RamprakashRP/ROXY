"""ROXY Brain Orchestrator — integrates memory, cost cascade, persona, and tools."""

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from roxy.brain.builtin_tools import create_default_tool_registry
from roxy.brain.cache import ResponseCache
from roxy.brain.llm_client import (
    ConversationMessage,
    FallbackLLMClient,
    GeminiLLMClient,
    LLMClientProtocol,
    LLMResponse,
    MediaAttachment,
    PooledOpenAICompatibleLLMClient,
    TokenUsage,
)
from roxy.brain.local_tier0 import LocalTier0Handler
from roxy.brain.persona import (
    FlirtLevel,
    PersonaProfile,
    ResponseMode,
    build_system_prompt,
)
from roxy.brain.router import HybridRouter, RouteDecision, RouteTier
from roxy.brain.tools import (
    PendingConfirmation,
    ToolContext,
    ToolExecutionResult,
    ToolRegistry,
)
from roxy.brain.usage import UsageTracker
from roxy.brain.weather import try_fetch_local_weather
from roxy.config import RoxySettings
from roxy.memory.embeddings import EmbeddingProvider, GeminiEmbedder, LocalHashedEmbedder
from roxy.memory.manager import MemoryManager, MemoryMatch
from roxy.memory.retention import ChatRetentionManager
from roxy.memory.store import SQLiteMemoryStore
from roxy.personal.service import PersonalProfileService
from roxy.tasks.store import DailyTaskStore
from roxy.tasks.web_deals import DealHunter, WebSearchClient

_APPROVE_RE = re.compile(
    r"^\s*(yes|y|yeah|yep|yup|confirm|confirmed|go ahead|proceed|do it|ok|okay|sure)"
    r"(\s*[,!.]?\s*(please|go ahead|do it|confirm|confirmed|sir|roxy))*\s*[!.]*\s*$",
    re.IGNORECASE,
)
_REJECT_RE = re.compile(
    r"^\s*(no|n|nope|nah|cancel|stop|abort|never mind|nevermind|don't|dont)"
    r"(\s*[,!.]?\s*(thanks|thank you|cancel|stop|abort|do it|roxy|it|that))*\s*[!.]*\s*$",
    re.IGNORECASE,
)
_HAS_CONTENT_RE = re.compile(r"[A-Za-z0-9]")


@dataclass(frozen=True)
class BrainTurnResult:
    """Complete structured output from a single ROXY brain turn."""

    reply_text: str
    route: RouteDecision
    total_latency_ms: float
    usage: TokenUsage
    tool_results: list[ToolExecutionResult] = field(default_factory=list)
    pending_confirmation: PendingConfirmation | None = None
    recalled_memories: list[MemoryMatch] = field(default_factory=list)
    error: str | None = None


class RoxyBrain:
    """Central brain orchestrating persistent memory, Tier 0, cache, and Gemini cloud tiers."""

    def __init__(
        self,
        settings: RoxySettings,
        *,
        llm_client: LLMClientProtocol | None = None,
        registry: ToolRegistry | None = None,
        cache: ResponseCache | None = None,
        usage_tracker: UsageTracker | None = None,
        memory_manager: MemoryManager | None = None,
        personal_service: PersonalProfileService | None = None,
        task_store: DailyTaskStore | None = None,
        web_search: WebSearchClient | None = None,
        session_id: str | None = None,
        device_type: str = "laptop",
        device_id: str | None = None,
        room: str | None = None,
    ) -> None:
        self.settings = settings
        self.session_id = session_id or settings.roxy_memory_session_id
        if llm_client is not None:
            self.llm_client: LLMClientProtocol = llm_client
        else:
            gemini_client = GeminiLLMClient(
                api_key=settings.google_ai_studio_api_key.get_secret_value()
            )
            mesh_endpoints: list[dict[str, Any]] = []
            if settings.roxy_omniroute_url and settings.roxy_omniroute_url.strip():
                mesh_endpoints.append(
                    {
                        "name": "omniroute",
                        "base_url": settings.roxy_omniroute_url.strip(),
                        "api_key": (
                            settings.roxy_omniroute_api_key.get_secret_value().strip()
                            if settings.roxy_omniroute_api_key is not None
                            else ""
                        ),
                        "model": settings.roxy_omniroute_model,
                    }
                )
            for idx, item in enumerate(settings.roxy_free_llm_endpoints):
                if item.get("base_url") and item.get("model"):
                    mesh_endpoints.append(
                        {
                            "name": str(item.get("name") or f"free-{idx + 1}"),
                            "base_url": str(item["base_url"]).strip(),
                            "api_key": str(item.get("api_key") or "").strip(),
                            "model": str(item["model"]).strip(),
                        }
                    )
            if (
                settings.roxy_fallback_llm_base_url
                and settings.roxy_fallback_llm_api_key is not None
                and settings.roxy_fallback_llm_model
            ):
                mesh_endpoints.append(
                    {
                        "name": "fallback",
                        "base_url": settings.roxy_fallback_llm_base_url,
                        "api_key": settings.roxy_fallback_llm_api_key.get_secret_value(),
                        "model": settings.roxy_fallback_llm_model,
                    }
                )

            if mesh_endpoints:
                pooled_client = PooledOpenAICompatibleLLMClient(
                    mesh_endpoints,
                    failure_threshold=settings.roxy_circuit_breaker_threshold,
                    cooldown_seconds=settings.roxy_circuit_breaker_cooldown_seconds,
                    round_robin=len(settings.roxy_free_llm_endpoints) > 1
                    and not settings.roxy_omniroute_url,
                )
                prefer_fast = bool(
                    settings.roxy_prefer_fallback_for_fast
                    or (settings.roxy_omniroute_url and settings.roxy_prefer_omniroute_for_fast)
                    or (settings.roxy_free_llm_endpoints and settings.roxy_prefer_omniroute_for_fast)
                )
                prefer_models = {settings.roxy_fast_model} if prefer_fast else set()
                self.llm_client = FallbackLLMClient(
                    gemini_client,
                    pooled_client,
                    prefer_secondary_models=prefer_models,
                )
            else:
                self.llm_client = gemini_client
        self.registry = registry or create_default_tool_registry()
        self.router = HybridRouter(
            fast_model=settings.roxy_fast_model,
            reasoning_model=settings.roxy_reasoning_model,
        )
        weather_fetcher = (
            (
                lambda q: try_fetch_local_weather(
                    q,
                    default_city=settings.roxy_weather_default_city,
                    default_lat=settings.roxy_weather_default_lat,
                    default_lon=settings.roxy_weather_default_lon,
                    default_country=settings.roxy_weather_country_code,
                )
            )
            if settings.roxy_enable_local_weather
            else None
        )
        self.local_handler = LocalTier0Handler(weather_fetcher=weather_fetcher)
        self._histories_by_session: dict[str, list[ConversationMessage]] = {}
        self._digests_by_session: dict[str, list[str]] = {}
        self.cache = (
            cache
            if cache is not None
            else ResponseCache(
                ttl_seconds=settings.roxy_response_cache_ttl_seconds,
                max_entries=settings.roxy_response_cache_max_entries,
            )
        )
        self.usage_tracker = (
            usage_tracker
            if usage_tracker is not None
            else UsageTracker(daily_token_budget=settings.roxy_daily_token_budget)
        )

        if memory_manager is not None:
            self.memory = memory_manager
        else:
            embedder: EmbeddingProvider
            if settings.roxy_embedding_provider == "gemini":
                embedder = GeminiEmbedder(
                    api_key=settings.google_ai_studio_api_key.get_secret_value(),
                    model_name=settings.roxy_gemini_embedding_model,
                )
            else:
                embedder = LocalHashedEmbedder()
            store = SQLiteMemoryStore(
                settings.roxy_memory_db_path,
                journal_mode=settings.roxy_sqlite_journal_mode,
            )
            self.memory = MemoryManager(
                store=store,
                embedder=embedder,
                default_session_id=self.session_id,
            )

        self.retention = ChatRetentionManager(self.memory)
        self.personal = (
            personal_service
            if personal_service is not None
            else PersonalProfileService(self.memory)
        )
        self.tasks = (
            task_store
            if task_store is not None
            else DailyTaskStore(self.memory.store._conn, self.memory.store._lock)
        )
        self.web_search = web_search if web_search is not None else WebSearchClient()
        self.deal_hunter = DealHunter(search_client=self.web_search)

        # Load persisted persona preferences if previously customized
        persisted_honorific = self.memory.load_preference("honorific")
        persisted_flirt = self.memory.load_preference("flirt_level")
        persisted_mode = self.memory.load_preference("response_mode")

        honorific = (
            str(persisted_honorific)
            if isinstance(persisted_honorific, str) and persisted_honorific.strip()
            else settings.roxy_user_honorific
        )
        flirt_level: FlirtLevel = (
            persisted_flirt
            if persisted_flirt in ("off", "subtle", "playful")
            else settings.roxy_persona_flirt_level
        )
        response_mode: ResponseMode = (
            persisted_mode
            if persisted_mode in ("conversational", "concise")
            else settings.roxy_default_response_mode
        )

        self.persona = PersonaProfile(
            honorific=honorific,
            flirt_level=flirt_level,
            response_mode=response_mode,
        )
        self.context = ToolContext(
            honorific=honorific,
            device_type=device_type,
            device_id=device_id,
            room=room,
            session_id=self.session_id,
            fast_model=settings.roxy_fast_model,
            reasoning_model=settings.roxy_reasoning_model,
            flirt_level=flirt_level,
            response_mode=response_mode,
            memory=self.memory,
            retention=self.retention,
            personal=self.personal,
            tasks=self.tasks,
            web_search=self.web_search,
            deal_hunter=self.deal_hunter,
        )

        # Hydrate short-term conversation buffer for active session
        self._ensure_session_loaded(self.session_id)
        self.pending_confirmation: PendingConfirmation | None = None

    @property
    def history(self) -> list[ConversationMessage]:
        return self._histories_by_session.setdefault(self.session_id, [])

    @history.setter
    def history(self, value: list[ConversationMessage]) -> None:
        self._histories_by_session[self.session_id] = value

    @property
    def history_digest(self) -> list[str]:
        return self._digests_by_session.setdefault(self.session_id, [])

    @history_digest.setter
    def history_digest(self, value: list[str]) -> None:
        self._digests_by_session[self.session_id] = value

    def _ensure_session_loaded(self, session_id: str) -> None:
        if session_id not in self._histories_by_session:
            recent = self.memory.load_recent_turns(
                session_id=session_id,
                limit=self.settings.roxy_max_history_turns * 2,
            )
            self._histories_by_session[session_id] = [
                ConversationMessage(role=turn.role, text=turn.text) for turn in recent
            ]
            self._digests_by_session.setdefault(session_id, [])

    def resolve_session_id(
        self,
        *,
        device_id: str | None = None,
        explicit_session_id: str | None = None,
    ) -> str:
        """Resolve chat session ID based on `roxy_chat_scope` while keeping long-term memory unified."""
        if explicit_session_id and explicit_session_id.strip():
            return explicit_session_id.strip()
        if self.settings.roxy_chat_scope == "per_device" and device_id and device_id.strip():
            return f"device:{device_id.strip()}"
        return self.settings.roxy_memory_session_id

    def switch_device(
        self,
        device_type: str,
        *,
        room: str | None = None,
        device_id: str | None = None,
        session_id: str | None = None,
    ) -> None:
        """Switch active device/room/chat session while preserving unified cross-device memory."""
        self.context.device_type = device_type.strip() or self.context.device_type
        self.context.room = room.strip() if room else None
        self.context.device_id = device_id
        resolved_sid = self.resolve_session_id(
            device_id=device_id,
            explicit_session_id=session_id,
        )
        self.session_id = resolved_sid
        self.context.session_id = resolved_sid
        self._ensure_session_loaded(resolved_sid)

    def set_honorific(self, honorific: str) -> None:
        cleaned = honorific.strip()
        if not cleaned:
            raise ValueError("Honorific cannot be empty")
        self.persona.honorific = cleaned
        self.context.honorific = cleaned
        self.memory.save_preference("honorific", cleaned, category="persona")

    def set_response_mode(self, mode: ResponseMode) -> None:
        self.persona.response_mode = mode
        self.context.response_mode = mode
        self.memory.save_preference("response_mode", mode, category="persona")

    def set_flirt_level(self, level: FlirtLevel) -> None:
        self.persona.flirt_level = level
        self.context.flirt_level = level
        self.memory.save_preference("flirt_level", level, category="persona")

    def clear_history(self) -> None:
        self.history.clear()
        self.history_digest.clear()
        self.pending_confirmation = None
        self.memory.clear_short_term_history(session_id=self.session_id)

    def get_usage_summary(self) -> dict[str, Any]:
        summary: dict[str, Any] = dict(self.usage_tracker.summary_dict())
        if hasattr(self.llm_client, "status_dict"):
            summary["llm_mesh"] = self.llm_client.status_dict()
        return summary

    def process_turn(
        self,
        user_text: str,
        *,
        force_tier: RouteTier | None = None,
        image_base64: str | None = None,
        image_mime_type: str = "image/jpeg",
        vision_profile: str | None = None,
    ) -> BrainTurnResult:
        """Process one user turn through Confirmation -> Tier 0 -> Cache -> Memory -> Gemini."""
        cleaned = user_text.strip()
        if not cleaned or not _HAS_CONTENT_RE.search(cleaned):
            raise ValueError("User message must contain meaningful text")

        attachment: MediaAttachment | None = None
        if image_base64 is not None and image_base64.strip():
            cleaned_b64 = "".join(image_base64.split())
            if len(cleaned_b64) > 11_000_000:
                raise ValueError("Attached image exceeds maximum allowed size")
            attachment = MediaAttachment(
                data_b64=cleaned_b64,
                mime_type=(image_mime_type or "image/jpeg").strip(),
            )

        discarded_note: str | None = None

        # Handle pending Tier 2 confirmation first before treating input as a new request
        if self.pending_confirmation is not None:
            pending = self.pending_confirmation
            confirm_route = self.router.route(
                cleaned,
                force_tier=force_tier,
                has_pending_confirmation=True,
            )
            if _APPROVE_RE.match(cleaned):
                self.pending_confirmation = None
                exec_result = self.registry.invoke(
                    pending.tool_name,
                    pending.arguments,
                    self.context,
                    confirmed=True,
                    confirmation_id=pending.confirmation_id,
                )
                return self._finalize_confirmed_tool(cleaned, confirm_route, pending, exec_result)

            if _REJECT_RE.match(cleaned):
                self.pending_confirmation = None
                rejected = ToolExecutionResult(
                    tool_name=pending.tool_name,
                    status="rejected",
                    output={"cancelled": True, "summary": pending.summary},
                )
                reply = (
                    f"Understood, {self.persona.honorific}—I cancelled that right away "
                    f"({pending.summary}). Anything else you need?"
                )
                self._append_history(cleaned, reply)
                self.usage_tracker.record_local_hit()
                return BrainTurnResult(
                    reply_text=reply,
                    route=RouteDecision(
                        tier=RouteTier.LOCAL,
                        model_name="local:confirmation_cancel",
                        reason="Cancelled pending Tier 2 action locally at zero cost",
                    ),
                    total_latency_ms=0.1,
                    usage=TokenUsage(),
                    tool_results=[rejected],
                    pending_confirmation=None,
                )

            self.pending_confirmation = None
            discarded_note = (
                f"[System Note: Previous unconfirmed Tier 2 action "
                f"({pending.summary}) was NOT executed.]"
            )

        # Tier 0: Zero-API deterministic local handlers
        if (
            force_tier is None
            and discarded_note is None
            and attachment is None
            and self.settings.roxy_enable_local_tier0
        ):
            t0 = time.perf_counter()
            local_match = self.local_handler.try_handle(
                cleaned,
                self.persona,
                self.context,
                self.registry,
            )
            if local_match is not None:
                if local_match.handler_name == "local_honorific_tool":
                    self.memory.save_preference(
                        "honorific", self.persona.honorific, category="persona"
                    )
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                if local_match.handler_name == "local_save_chat":
                    self.history.clear()
                    self.history_digest.clear()
                else:
                    self._append_history(cleaned, local_match.reply_text)
                self.usage_tracker.record_local_hit()
                return BrainTurnResult(
                    reply_text=local_match.reply_text,
                    route=RouteDecision(
                        tier=RouteTier.LOCAL,
                        model_name=f"local:{local_match.handler_name}",
                        reason="Handled locally at zero API cost",
                    ),
                    total_latency_ms=latency_ms,
                    usage=TokenUsage(),
                    tool_results=local_match.tool_results,
                )

        # Cache lookup: Zero-API hit for repeated informational queries
        if (
            force_tier is None
            and discarded_note is None
            and attachment is None
            and self.settings.roxy_enable_response_cache
        ):
            t0 = time.perf_counter()
            cached = self.cache.get(cleaned, self.persona)
            if cached is not None:
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                self._append_history(cleaned, cached.reply_text)
                self.usage_tracker.record_cache_hit()
                return BrainTurnResult(
                    reply_text=cached.reply_text,
                    route=RouteDecision(
                        tier=RouteTier.CACHE,
                        model_name=f"cache:{cached.model_name}",
                        reason="Served from normalized TTL response cache at zero API cost",
                    ),
                    total_latency_ms=latency_ms,
                    usage=TokenUsage(),
                )

        route = self.router.route(
            cleaned,
            force_tier=force_tier,
            has_image=attachment is not None,
            vision_profile=vision_profile,
        )

        if self.usage_tracker.is_budget_exhausted():
            return BrainTurnResult(
                reply_text=(
                    f"I've hit today's cloud token budget ({self.settings.roxy_daily_token_budget:,} tokens), "
                    f"{self.persona.honorific}, so I paused cloud calls to protect your credits. "
                    "Local commands (greetings, time, status, math, memory lookup/save) still work at zero cost."
                ),
                route=route,
                total_latency_ms=0.0,
                usage=TokenUsage(),
                error="daily_token_budget_exhausted",
            )

        return self._run_llm_turn(
            cleaned,
            route,
            discarded_note=discarded_note,
            attachment=attachment,
        )

    def _thinking_level_for(self, tier: RouteTier) -> str | None:
        if tier == RouteTier.REASONING:
            level = self.settings.roxy_reasoning_thinking_level
        else:
            level = self.settings.roxy_fast_thinking_level
        return None if level == "AUTO" else level

    def _generate_with_fallback(
        self,
        *,
        route: RouteDecision,
        system_instruction: str,
        messages: list[ConversationMessage],
        tool_declarations: list[dict[str, Any]] | None,
    ) -> tuple[LLMResponse | None, RouteDecision, str | None]:
        """Call LLM client with automatic reasoning->fast fallback and graceful error handling."""
        max_tokens = self._max_output_tokens_for(route.tier)
        try:
            response = self._call_client(
                model_name=route.model_name,
                system_instruction=system_instruction,
                messages=messages,
                temperature=self._temperature_for(route.tier),
                tool_declarations=tool_declarations,
                max_output_tokens=max_tokens,
                thinking_level=self._thinking_level_for(route.tier),
            )
            return response, route, None
        except Exception as primary_exc:  # noqa: BLE001
            if route.tier == RouteTier.REASONING and not route.forced:
                fallback_route = RouteDecision(
                    tier=RouteTier.FAST,
                    model_name=self.settings.roxy_fast_model,
                    reason=f"Fallback to fast tier after reasoning error: {type(primary_exc).__name__}",
                )
                try:
                    response = self._call_client(
                        model_name=fallback_route.model_name,
                        system_instruction=system_instruction,
                        messages=messages,
                        temperature=self._temperature_for(RouteTier.FAST),
                        tool_declarations=tool_declarations,
                        max_output_tokens=self._max_output_tokens_for(RouteTier.FAST),
                        thinking_level=self._thinking_level_for(RouteTier.FAST),
                    )
                    return response, fallback_route, None
                except Exception as fallback_exc:  # noqa: BLE001
                    return None, fallback_route, str(fallback_exc)
            return None, route, str(primary_exc)

    def _call_client(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list[ConversationMessage],
        temperature: float,
        tool_declarations: list[dict[str, Any]] | None,
        max_output_tokens: int | None,
        thinking_level: str | None = None,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model_name": model_name,
            "system_instruction": system_instruction,
            "messages": messages,
            "temperature": temperature,
            "tool_declarations": tool_declarations,
            "max_output_tokens": max_output_tokens,
        }
        if thinking_level is not None:
            kwargs["thinking_level"] = thinking_level
        try:
            return self.llm_client.generate(**kwargs)
        except TypeError:
            kwargs.pop("thinking_level", None)
            try:
                return self.llm_client.generate(**kwargs)
            except TypeError:
                kwargs.pop("max_output_tokens", None)
                return self.llm_client.generate(**kwargs)

    def _finalize_confirmed_tool(
        self,
        user_text: str,
        route: RouteDecision,
        pending: PendingConfirmation,
        exec_result: ToolExecutionResult,
    ) -> BrainTurnResult:
        system_prompt = build_system_prompt(
            self.persona,
            device_type=self.context.device_type,
            room=self.context.room,
            compact=True,
        )
        merged_turn = (
            f"{user_text}\n"
            f"[System: User confirmed pending Tier 2 action '{pending.tool_name}'. "
            f"Verified execution result: {json.dumps(exec_result.output)}]"
        )
        followup_messages = list(self.history) + [
            ConversationMessage(role="user", text=merged_turn)
        ]
        response, active_route, err = self._generate_with_fallback(
            route=route,
            system_instruction=system_prompt,
            messages=followup_messages,
            tool_declarations=None,
        )
        if response is None:
            reply = (
                f"Done, {self.persona.honorific}—I executed '{pending.summary}'. "
                "(Cloud phrasing had a brief hiccup, so I'm confirming directly.)"
            )
            self._append_history(user_text, reply)
            return BrainTurnResult(
                reply_text=reply,
                route=active_route,
                total_latency_ms=0.0,
                usage=TokenUsage(),
                tool_results=[exec_result],
                pending_confirmation=None,
                error=err,
            )

        self.usage_tracker.record_cloud_usage(active_route.tier.value, response.usage)
        reply = response.text or f"Done, {self.persona.honorific}. Completed: {pending.summary}."
        self._append_history(user_text, reply)
        return BrainTurnResult(
            reply_text=reply,
            route=active_route,
            total_latency_ms=response.latency_ms,
            usage=response.usage,
            tool_results=[exec_result],
            pending_confirmation=None,
        )

    def _run_llm_turn(
        self,
        user_text: str,
        route: RouteDecision,
        *,
        discarded_note: str | None = None,
        attachment: MediaAttachment | None = None,
    ) -> BrainTurnResult:
        recalled = self.memory.recall(
            user_text,
            limit=self.settings.roxy_memory_recall_limit,
            min_score=self.settings.roxy_memory_min_score,
        )
        attach_tools = self.router.needs_tools(user_text)
        use_compact_prompt = (
            route.tier == RouteTier.FAST and not attach_tools and len(self.history) <= 6
        )
        system_prompt = build_system_prompt(
            self.persona,
            device_type=self.context.device_type,
            room=self.context.room,
            compact=use_compact_prompt,
        )
        declarations = self.registry.to_gemini_declarations() if attach_tools else None

        prefix_notes: list[str] = []
        if discarded_note:
            prefix_notes.append(discarded_note)
        if self.history_digest:
            digest_text = "\n".join(self.history_digest)
            prefix_notes.append(f"[Earlier conversation digest:\n{digest_text}]")
        personal_ctx = self.personal.select_cloud_context(user_text)
        if personal_ctx:
            prefix_notes.append(personal_ctx)
        if recalled:
            bullets = "; ".join(f"[{m.record.kind}] {m.record.content}" for m in recalled)
            prefix_notes.append(f"[Relevant Persistent Memory: {bullets}]")

        prompt_text = (
            "\n".join(prefix_notes) + f"\n{user_text}" if prefix_notes else user_text
        )
        attachments_tuple = (attachment,) if attachment is not None else ()
        working_messages = list(self.history) + [
            ConversationMessage(
                role="user",
                text=prompt_text,
                attachments=attachments_tuple,
            )
        ]

        active_route = route
        total_latency = 0.0
        total_in = 0
        total_out = 0
        total_tokens = 0
        all_tool_results: list[ToolExecutionResult] = []
        pending_out: PendingConfirmation | None = None
        final_text = ""

        for _ in range(3):
            response, active_route, err = self._generate_with_fallback(
                route=active_route,
                system_instruction=system_prompt,
                messages=working_messages,
                tool_declarations=declarations,
            )
            if response is None:
                if total_tokens > 0:
                    self.usage_tracker.record_cloud_usage(
                        active_route.tier.value,
                        TokenUsage(total_in, total_out, total_tokens),
                    )
                return BrainTurnResult(
                    reply_text=(
                        f"I hit a brief connection snag reaching the cloud, "
                        f"{self.persona.honorific}. Please try again in a moment."
                    ),
                    route=active_route,
                    total_latency_ms=round(total_latency, 1),
                    usage=TokenUsage(
                        input_tokens=total_in,
                        output_tokens=total_out,
                        total_tokens=total_tokens,
                    ),
                    tool_results=all_tool_results,
                    pending_confirmation=None,
                    recalled_memories=recalled,
                    error=err,
                )

            total_latency += response.latency_ms
            total_in += response.usage.input_tokens
            total_out += response.usage.output_tokens
            total_tokens += response.usage.total_tokens

            if not response.tool_calls:
                final_text = response.text
                break

            round_results: list[dict[str, object]] = []
            requested_names: list[str] = []
            for call in response.tool_calls:
                requested_names.append(call.name)
                exec_res = self.registry.invoke(
                    call.name,
                    call.arguments,
                    self.context,
                    confirmed=False,
                    confirmation_id=f"conf-{uuid4().hex[:8]}",
                )
                all_tool_results.append(exec_res)

                if call.name == "update_user_honorific" and exec_res.status == "executed":
                    self.persona.honorific = self.context.honorific
                    self.memory.save_preference(
                        "honorific", self.persona.honorific, category="persona"
                    )
                    system_prompt = build_system_prompt(
                        self.persona,
                        device_type=self.context.device_type,
                        room=self.context.room,
                        compact=use_compact_prompt,
                    )

                if exec_res.status == "pending_confirmation" and exec_res.pending_confirmation:
                    self.pending_confirmation = exec_res.pending_confirmation
                    pending_out = exec_res.pending_confirmation
                    break

                round_results.append(
                    {
                        "tool": exec_res.tool_name,
                        "status": exec_res.status,
                        "output": exec_res.output,
                    }
                )

            if pending_out is not None:
                prefix = ""
                if round_results:
                    completed = ", ".join(str(item["tool"]) for item in round_results)
                    prefix = f"I already handled {completed} for you. "
                final_text = (
                    f"{prefix}Before I proceed, {self.persona.honorific}, please confirm:\n"
                    f"• {pending_out.summary}\n"
                    "Should I go ahead?"
                )
                break

            working_messages.append(
                ConversationMessage(
                    role="model",
                    text=f"[Requested tools: {', '.join(requested_names)}]",
                )
            )
            working_messages.append(
                ConversationMessage(
                    role="user",
                    text=f"[Verified Tool Outputs]: {json.dumps(round_results)}",
                )
            )

        if not final_text and all_tool_results and pending_out is None:
            synth_resp, active_route, _ = self._generate_with_fallback(
                route=active_route,
                system_instruction=system_prompt,
                messages=working_messages,
                tool_declarations=None,
            )
            if synth_resp is not None:
                total_latency += synth_resp.latency_ms
                total_in += synth_resp.usage.input_tokens
                total_out += synth_resp.usage.output_tokens
                total_tokens += synth_resp.usage.total_tokens
                final_text = synth_resp.text

        if not final_text:
            final_text = f"I'm ready whenever you are, {self.persona.honorific}."

        turn_usage = TokenUsage(
            input_tokens=total_in,
            output_tokens=total_out,
            total_tokens=total_tokens,
        )
        self.usage_tracker.record_cloud_usage(active_route.tier.value, turn_usage)

        if (
            self.settings.roxy_enable_response_cache
            and attachment is None
            and not all_tool_results
            and not recalled
            and not personal_ctx
            and pending_out is None
            and discarded_note is None
        ):
            self.cache.put(
                user_text,
                self.persona,
                reply_text=final_text,
                model_name=active_route.model_name,
                used_tools=False,
            )

        history_user_text = f"[Photo attached] {user_text}" if attachment is not None else user_text
        if any(
            r.tool_name == "save_current_chat"
            and isinstance(r.output, dict)
            and r.output.get("saved")
            for r in all_tool_results
        ):
            self.history.clear()
            self.history_digest.clear()
        else:
            self._append_history(history_user_text, final_text)
        return BrainTurnResult(
            reply_text=final_text,
            route=active_route,
            total_latency_ms=round(total_latency, 1),
            usage=turn_usage,
            tool_results=all_tool_results,
            pending_confirmation=pending_out,
            recalled_memories=recalled,
        )

    def _temperature_for(self, tier: RouteTier) -> float:
        if tier == RouteTier.FAST:
            return self.settings.roxy_fast_temperature
        return self.settings.roxy_reasoning_temperature

    def _max_output_tokens_for(self, tier: RouteTier) -> int:
        if tier == RouteTier.REASONING:
            return self.settings.roxy_reasoning_max_output_tokens
        if self.context.device_type in {"rayban-meta", "samsung-watch9", "echo-dot"}:
            return min(
                self.settings.roxy_fast_max_output_tokens,
                self.settings.roxy_voice_max_output_tokens,
            )
        return self.settings.roxy_fast_max_output_tokens

    def _append_history(self, user_text: str, model_text: str) -> None:
        self.history.append(ConversationMessage(role="user", text=user_text))
        self.history.append(ConversationMessage(role="model", text=model_text))
        max_recent = min(
            self.settings.roxy_max_history_turns,
            self.settings.roxy_rolling_recent_turns,
        )
        max_items = max_recent * 2
        while len(self.history) > max_items:
            evicted_user = self.history.pop(0)
            evicted_model = self.history.pop(0) if self.history else None
            u_snip = " ".join(evicted_user.text.split())[:70]
            m_snip = " ".join((evicted_model.text if evicted_model else "").split())[:90]
            self.history_digest.append(f"U: {u_snip} -> ROXY: {m_snip}")
            while (
                len("\n".join(self.history_digest)) > self.settings.roxy_rolling_digest_max_chars
                and len(self.history_digest) > 1
            ):
                self.history_digest.pop(0)

        self.memory.save_turn(
            "user",
            user_text,
            session_id=self.session_id,
            device_id=self.context.device_id,
            device_type=self.context.device_type,
            room=self.context.room,
        )
        self.memory.save_turn(
            "model",
            model_text,
            session_id=self.session_id,
            device_id=self.context.device_id,
            device_type=self.context.device_type,
            room=self.context.room,
        )
