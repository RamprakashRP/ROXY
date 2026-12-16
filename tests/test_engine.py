"""Unit tests for RoxyBrain orchestration using an offline fake LLM client."""

from typing import Any

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import (
    ConversationMessage,
    LLMResponse,
    TokenUsage,
    ToolCallSpec,
)
from roxy.brain.router import RouteTier
from roxy.config import RoxySettings


class FakeLLMClient:
    """Deterministic fake client to verify RoxyBrain control flow offline."""

    def __init__(self, scripted_responses: list[LLMResponse]) -> None:
        self._responses = list(scripted_responses)
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list[ConversationMessage],
        temperature: float,
        tool_declarations: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "model_name": model_name,
                "system_instruction": system_instruction,
                "messages": messages,
                "temperature": temperature,
                "tool_declarations": tool_declarations,
            }
        )
        return self._responses.pop(0)


def _test_settings() -> RoxySettings:
    return RoxySettings(
        _env_file=None,  # type: ignore[call-arg]
        google_ai_studio_api_key="fake-key",
        roxy_fast_model="fast-model",
        roxy_reasoning_model="reasoning-model",
        roxy_enable_local_tier0=False,
        roxy_memory_db_path=":memory:",
    )


def test_brain_executes_tier_1_tool_and_updates_honorific() -> None:
    fake = FakeLLMClient(
        [
            LLMResponse(
                text="",
                tool_calls=[
                    ToolCallSpec(name="update_user_honorific", arguments={"honorific": "Chief"})
                ],
                model_name="fast-model",
                latency_ms=12.0,
                usage=TokenUsage(10, 5, 15),
            ),
            LLMResponse(
                text="Of course, Chief. I'll happily call you that from now on.",
                model_name="fast-model",
                latency_ms=14.0,
                usage=TokenUsage(20, 12, 32),
            ),
        ]
    )
    brain = RoxyBrain(settings=_test_settings(), llm_client=fake)
    result = brain.process_turn("Call me Chief")

    assert result.route.tier == RouteTier.FAST
    assert brain.persona.honorific == "Chief"
    assert "Chief" in result.reply_text
    assert result.usage.total_tokens == 47
    assert len(result.tool_results) == 1
    assert result.tool_results[0].status == "executed"


def test_brain_gates_tier_2_tool_until_user_confirms() -> None:
    fake = FakeLLMClient(
        [
            LLMResponse(
                text="",
                tool_calls=[
                    ToolCallSpec(
                        name="send_external_message",
                        arguments={"recipient": "Sam", "message": "Running 5 mins late", "channel": "sms"},
                    )
                ],
                model_name="fast-model",
            ),
            LLMResponse(
                text="All sent, Sir. Sam got your message.",
                model_name="fast-model",
            ),
        ]
    )
    brain = RoxyBrain(settings=_test_settings(), llm_client=fake)

    first = brain.process_turn("Text Sam that I'm running 5 mins late")
    assert first.pending_confirmation is not None
    assert "confirm" in first.reply_text.lower()
    assert len(brain.context.sent_messages) == 0

    second = brain.process_turn("Yes")
    assert second.pending_confirmation is None
    assert len(brain.context.sent_messages) == 1
    assert brain.context.sent_messages[0]["recipient"] == "Sam"
    assert "Sam" in second.reply_text


def test_brain_cancels_tier_2_tool_when_user_rejects() -> None:
    fake = FakeLLMClient(
        [
            LLMResponse(
                text="",
                tool_calls=[
                    ToolCallSpec(
                        name="send_external_message",
                        arguments={"recipient": "Sam", "message": "Hello", "channel": "sms"},
                    )
                ],
                model_name="fast-model",
            )
        ]
    )
    brain = RoxyBrain(settings=_test_settings(), llm_client=fake)

    first = brain.process_turn("Send hello to Sam")
    assert first.pending_confirmation is not None

    cancelled = brain.process_turn("No, cancel")
    assert cancelled.pending_confirmation is None
    assert cancelled.tool_results[0].status == "rejected"
    assert len(brain.context.sent_messages) == 0
