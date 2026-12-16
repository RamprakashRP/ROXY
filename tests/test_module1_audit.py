"""Post-Module 1 audit tests covering edge cases, failures, cost safety, and turn invariants."""

from typing import Any

import pytest

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, ToolCallSpec
from roxy.brain.router import HybridRouter, RouteTier
from roxy.config import RoxySettings


def _settings() -> RoxySettings:
    return RoxySettings(
        _env_file=None,  # type: ignore[call-arg]
        google_ai_studio_api_key="fake-key",
        roxy_fast_model="fast-model",
        roxy_reasoning_model="reasoning-model",
        roxy_max_history_turns=3,
        roxy_memory_db_path=":memory:",
    )


class ScriptedOrFailingLLMClient:
    """Fake LLM client capable of raising errors per model/call for fallback testing."""

    def __init__(self, behaviors: list[LLMResponse | Exception]) -> None:
        self._behaviors = list(behaviors)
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
                "messages": list(messages),
                "tool_declarations": tool_declarations,
            }
        )
        outcome = self._behaviors.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_reasoning_error_falls_back_gracefully_to_fast_tier() -> None:
    client = ScriptedOrFailingLLMClient(
        [
            RuntimeError("504 DEADLINE_EXCEEDED"),
            LLMResponse(text="Recovered using fast model, Sir.", model_name="fast-model"),
        ]
    )
    brain = RoxyBrain(settings=_settings(), llm_client=client)

    result = brain.process_turn("Design the architecture for our cloud gateway")
    assert result.error is None
    assert result.route.tier == RouteTier.FAST
    assert result.route.model_name == "fast-model"
    assert "Recovered" in result.reply_text
    assert [c["model_name"] for c in client.calls] == ["reasoning-model", "fast-model"]


def test_total_cloud_failure_returns_graceful_reply_without_polluting_history() -> None:
    client = ScriptedOrFailingLLMClient([RuntimeError("network down")])
    brain = RoxyBrain(settings=_settings(), llm_client=client)

    result = brain.process_turn("Explain quantum tunneling briefly")
    assert result.error == "network down"
    assert "connection snag" in result.reply_text.lower()
    assert brain.history == []


def test_tool_loop_preserves_alternating_user_model_turns_and_synthesizes() -> None:
    client = ScriptedOrFailingLLMClient(
        [
            LLMResponse(
                text="",
                tool_calls=[ToolCallSpec(name="get_current_time", arguments={})],
                model_name="fast-model",
            ),
            LLMResponse(
                text="",
                tool_calls=[ToolCallSpec(name="get_system_status", arguments={})],
                model_name="fast-model",
            ),
            LLMResponse(
                text="",
                tool_calls=[ToolCallSpec(name="get_current_time", arguments={})],
                model_name="fast-model",
            ),
            LLMResponse(
                text="Everything is online and checked, Sir.",
                model_name="fast-model",
            ),
        ]
    )
    brain = RoxyBrain(settings=_settings(), llm_client=client)
    result = brain.process_turn("Check time and status")

    assert result.reply_text == "Everything is online and checked, Sir."
    # Final synthesis call must have tool_declarations=None and strictly alternating roles
    final_call = client.calls[-1]
    assert final_call["tool_declarations"] is None
    roles = [m.role for m in final_call["messages"]]
    assert all(roles[i] != roles[i + 1] for i in range(len(roles) - 1))


def test_mixed_tier1_and_tier2_tool_batch_reports_completed_and_gates_sensitive() -> None:
    client = ScriptedOrFailingLLMClient(
        [
            LLMResponse(
                text="",
                tool_calls=[
                    ToolCallSpec(name="get_current_time", arguments={}),
                    ToolCallSpec(
                        name="send_external_message",
                        arguments={"recipient": "Alex", "message": "Hi", "channel": "sms"},
                    ),
                ],
                model_name="fast-model",
            )
        ]
    )
    brain = RoxyBrain(settings=_settings(), llm_client=client)
    result = brain.process_turn("Check the time and text Alex Hi")

    assert result.pending_confirmation is not None
    assert "get_current_time" in result.reply_text
    assert len(result.tool_results) == 2
    assert result.tool_results[0].status == "executed"
    assert result.tool_results[1].status == "pending_confirmation"


def test_topic_switch_cancels_stale_pending_confirmation_explicitly() -> None:
    client = ScriptedOrFailingLLMClient(
        [
            LLMResponse(
                text="",
                tool_calls=[
                    ToolCallSpec(
                        name="send_external_message",
                        arguments={"recipient": "Alex", "message": "Hi", "channel": "sms"},
                    )
                ],
                model_name="fast-model",
            ),
            LLMResponse(text="Sure Sir, ignoring the old text. How can I help?", model_name="fast-model"),
        ]
    )
    brain = RoxyBrain(settings=_settings(), llm_client=client)
    first = brain.process_turn("Text Alex Hi")
    assert first.pending_confirmation is not None

    second = brain.process_turn("Actually tell me a joke instead")
    assert second.pending_confirmation is None
    assert len(brain.context.sent_messages) == 0
    sent_prompt = client.calls[1]["messages"][-1].text
    assert "NOT executed" in sent_prompt


def test_casual_plan_or_design_does_not_waste_reasoning_credits() -> None:
    router = HybridRouter(fast_model="fast-model", reasoning_model="reasoning-model")
    for casual in [
        "What's the plan for dinner tonight?",
        "I really like that car design",
    ]:
        decision = router.route(casual)
        assert decision.tier == RouteTier.FAST


def test_punctuation_only_and_blank_inputs_are_rejected_before_api_call() -> None:
    client = ScriptedOrFailingLLMClient([])
    brain = RoxyBrain(settings=_settings(), llm_client=client)

    for bad in ["", "   ", "...", "??!"]:
        with pytest.raises(ValueError):
            brain.process_turn(bad)
    assert len(client.calls) == 0


def test_history_is_bounded_to_max_turns() -> None:
    responses = [LLMResponse(text=f"Reply {i}", model_name="fast-model") for i in range(6)]
    client = ScriptedOrFailingLLMClient(responses)
    brain = RoxyBrain(settings=_settings(), llm_client=client)

    for i in range(6):
        brain.process_turn(f"Turn {i}")

    # roxy_max_history_turns=3 -> max 6 messages (3 user + 3 model)
    assert len(brain.history) == 6
    assert brain.history[0].text == "Turn 3"
