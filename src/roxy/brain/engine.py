"""ROXY Brain Orchestrator — connects router, persona, Gemini client, and tools."""

import json
import re
from dataclasses import dataclass, field
from uuid import uuid4

from roxy.brain.builtin_tools import create_default_tool_registry
from roxy.brain.llm_client import (
    ConversationMessage,
    GeminiLLMClient,
    LLMClientProtocol,
    LLMResponse,
    TokenUsage,
)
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
from roxy.config import RoxySettings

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
    error: str | None = None


class RoxyBrain:
    """Central brain orchestrating hybrid routing, persona, tools, and safety."""

    def __init__(
        self,
        settings: RoxySettings,
        *,
        llm_client: LLMClientProtocol | None = None,
        registry: ToolRegistry | None = None,
        device_type: str = "laptop",
        room: str | None = None,
    ) -> None:
        self.settings = settings
        self.llm_client: LLMClientProtocol = llm_client or GeminiLLMClient(
            api_key=settings.google_ai_studio_api_key.get_secret_value()
        )
        self.registry = registry or create_default_tool_registry()
        self.router = HybridRouter(
            fast_model=settings.roxy_fast_model,
            reasoning_model=settings.roxy_reasoning_model,
        )
        self.persona = PersonaProfile(
            honorific=settings.roxy_user_honorific,
            flirt_level=settings.roxy_persona_flirt_level,
            response_mode=settings.roxy_default_response_mode,
        )
        self.context = ToolContext(
            honorific=settings.roxy_user_honorific,
            device_type=device_type,
            room=room,
            fast_model=settings.roxy_fast_model,
            reasoning_model=settings.roxy_reasoning_model,
            flirt_level=settings.roxy_persona_flirt_level,
            response_mode=settings.roxy_default_response_mode,
        )
        self.history: list[ConversationMessage] = []
        self.pending_confirmation: PendingConfirmation | None = None

    def set_honorific(self, honorific: str) -> None:
        cleaned = honorific.strip()
        if not cleaned:
            raise ValueError("Honorific cannot be empty")
        self.persona.honorific = cleaned
        self.context.honorific = cleaned

    def set_response_mode(self, mode: ResponseMode) -> None:
        self.persona.response_mode = mode
        self.context.response_mode = mode

    def set_flirt_level(self, level: FlirtLevel) -> None:
        self.persona.flirt_level = level
        self.context.flirt_level = level

    def clear_history(self) -> None:
        self.history.clear()
        self.pending_confirmation = None

    def process_turn(
        self,
        user_text: str,
        *,
        force_tier: RouteTier | None = None,
    ) -> BrainTurnResult:
        """Process one user turn through routing, LLM generation, and tool safety."""
        cleaned = user_text.strip()
        if not cleaned or not _HAS_CONTENT_RE.search(cleaned):
            raise ValueError("User message must contain meaningful text")

        route = self.router.route(
            cleaned,
            force_tier=force_tier,
            has_pending_confirmation=self.pending_confirmation is not None,
        )

        discarded_note: str | None = None

        # Handle pending Tier 2 confirmation first before treating input as a new request
        if self.pending_confirmation is not None:
            pending = self.pending_confirmation
            if _APPROVE_RE.match(cleaned):
                self.pending_confirmation = None
                exec_result = self.registry.invoke(
                    pending.tool_name,
                    pending.arguments,
                    self.context,
                    confirmed=True,
                    confirmation_id=pending.confirmation_id,
                )
                return self._finalize_confirmed_tool(cleaned, route, pending, exec_result)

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
                return BrainTurnResult(
                    reply_text=reply,
                    route=route,
                    total_latency_ms=0.0,
                    usage=TokenUsage(),
                    tool_results=[rejected],
                    pending_confirmation=None,
                )

            # User moved on or revised their request; cancel the stale unconfirmed action explicitly
            self.pending_confirmation = None
            discarded_note = (
                f"[System Note: Previous unconfirmed Tier 2 action "
                f"({pending.summary}) was NOT executed.]"
            )

        return self._run_llm_turn(cleaned, route, discarded_note=discarded_note)

    def _generate_with_fallback(
        self,
        *,
        route: RouteDecision,
        system_instruction: str,
        messages: list[ConversationMessage],
        tool_declarations: list[dict[str, object]] | None,
    ) -> tuple[LLMResponse | None, RouteDecision, str | None]:
        """Call LLM client with automatic reasoning->fast fallback and graceful error handling."""
        try:
            response = self.llm_client.generate(
                model_name=route.model_name,
                system_instruction=system_instruction,
                messages=messages,
                temperature=self._temperature_for(route.tier),
                tool_declarations=tool_declarations,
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
                    response = self.llm_client.generate(
                        model_name=fallback_route.model_name,
                        system_instruction=system_instruction,
                        messages=messages,
                        temperature=self._temperature_for(RouteTier.FAST),
                        tool_declarations=tool_declarations,
                    )
                    return response, fallback_route, None
                except Exception as fallback_exc:  # noqa: BLE001
                    return None, fallback_route, str(fallback_exc)
            return None, route, str(primary_exc)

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
                f"(Cloud phrasing had a brief hiccup, so I'm confirming directly.)"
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
    ) -> BrainTurnResult:
        system_prompt = build_system_prompt(
            self.persona,
            device_type=self.context.device_type,
            room=self.context.room,
        )
        declarations = self.registry.to_gemini_declarations()

        prompt_text = f"{discarded_note}\n{user_text}" if discarded_note else user_text
        working_messages = list(self.history) + [
            ConversationMessage(role="user", text=prompt_text)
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
                    system_prompt = build_system_prompt(
                        self.persona,
                        device_type=self.context.device_type,
                        room=self.context.room,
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

            # Preserve strict alternating model/user turn structure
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

        # If max tool rounds exhausted without final text, synthesize without tools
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

        self._append_history(user_text, final_text)
        return BrainTurnResult(
            reply_text=final_text,
            route=active_route,
            total_latency_ms=round(total_latency, 1),
            usage=TokenUsage(
                input_tokens=total_in,
                output_tokens=total_out,
                total_tokens=total_tokens,
            ),
            tool_results=all_tool_results,
            pending_confirmation=pending_out,
        )

    def _temperature_for(self, tier: RouteTier) -> float:
        if tier == RouteTier.FAST:
            return self.settings.roxy_fast_temperature
        return self.settings.roxy_reasoning_temperature

    def _append_history(self, user_text: str, model_text: str) -> None:
        self.history.append(ConversationMessage(role="user", text=user_text))
        self.history.append(ConversationMessage(role="model", text=model_text))
        max_items = self.settings.roxy_max_history_turns * 2
        if len(self.history) > max_items:
            self.history = self.history[-max_items:]
