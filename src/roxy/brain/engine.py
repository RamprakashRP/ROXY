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


@dataclass(frozen=True)
class BrainTurnResult:
    """Complete structured output from a single ROXY brain turn."""

    reply_text: str
    route: RouteDecision
    total_latency_ms: float
    usage: TokenUsage
    tool_results: list[ToolExecutionResult] = field(default_factory=list)
    pending_confirmation: PendingConfirmation | None = None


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
        if not cleaned:
            raise ValueError("User message cannot be empty")

        route = self.router.route(
            cleaned,
            force_tier=force_tier,
            has_pending_confirmation=self.pending_confirmation is not None,
        )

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

            # User moved to a different topic; safely discard unconfirmed action
            self.pending_confirmation = None

        return self._run_llm_turn(cleaned, route)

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
        temperature = self._temperature_for(route.tier)
        followup_messages = list(self.history) + [
            ConversationMessage(role="user", text=user_text),
            ConversationMessage(
                role="user",
                text=(
                    f"[System: User confirmed pending Tier 2 action '{pending.tool_name}'. "
                    f"Verified execution result: {json.dumps(exec_result.output)}]"
                ),
            ),
        ]
        response = self.llm_client.generate(
            model_name=route.model_name,
            system_instruction=system_prompt,
            messages=followup_messages,
            temperature=temperature,
            tool_declarations=None,
        )
        reply = response.text or f"Done, {self.persona.honorific}. Completed: {pending.summary}."
        self._append_history(user_text, reply)
        return BrainTurnResult(
            reply_text=reply,
            route=route,
            total_latency_ms=response.latency_ms,
            usage=response.usage,
            tool_results=[exec_result],
            pending_confirmation=None,
        )

    def _run_llm_turn(self, user_text: str, route: RouteDecision) -> BrainTurnResult:
        system_prompt = build_system_prompt(
            self.persona,
            device_type=self.context.device_type,
            room=self.context.room,
        )
        temperature = self._temperature_for(route.tier)
        declarations = self.registry.to_gemini_declarations()

        working_messages = list(self.history) + [
            ConversationMessage(role="user", text=user_text)
        ]

        total_latency = 0.0
        total_in = 0
        total_out = 0
        total_tokens = 0
        all_tool_results: list[ToolExecutionResult] = []
        pending_out: PendingConfirmation | None = None
        final_text = ""

        for _ in range(3):
            response = self.llm_client.generate(
                model_name=route.model_name,
                system_instruction=system_prompt,
                messages=working_messages,
                temperature=temperature,
                tool_declarations=declarations,
            )
            total_latency += response.latency_ms
            total_in += response.usage.input_tokens
            total_out += response.usage.output_tokens
            total_tokens += response.usage.total_tokens

            if not response.tool_calls:
                final_text = response.text
                break

            round_results: list[dict[str, object]] = []
            for call in response.tool_calls:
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
                final_text = (
                    f"Before I do that, {self.persona.honorific}, please confirm:\n"
                    f"• {pending_out.summary}\n"
                    "Should I go ahead?"
                )
                break

            working_messages.append(
                ConversationMessage(
                    role="user",
                    text=f"[Verified Tool Outputs]: {json.dumps(round_results)}",
                )
            )

        if not final_text:
            final_text = f"I'm ready whenever you are, {self.persona.honorific}."

        self._append_history(user_text, final_text)
        return BrainTurnResult(
            reply_text=final_text,
            route=route,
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
