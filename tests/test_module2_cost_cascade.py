"""Module 2 & Post-Module 2 Audit tests for cost-optimized inference cascade."""

from typing import Any

from roxy.brain.cache import ResponseCache
from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.brain.local_tier0 import safe_evaluate_math
from roxy.brain.persona import PersonaProfile
from roxy.brain.router import HybridRouter, RouteTier
from roxy.config import RoxySettings


class RecordingFakeLLM:
    """Fake LLM recording exact call parameters to verify prompt/tool diet & cache hits."""

    def __init__(self, responses: list[LLMResponse] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list[ConversationMessage],
        temperature: float,
        tool_declarations: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "model_name": model_name,
                "system_instruction": system_instruction,
                "messages": list(messages),
                "temperature": temperature,
                "tool_declarations": tool_declarations,
                "max_output_tokens": max_output_tokens,
            }
        )
        if self.responses:
            return self.responses.pop(0)
        return LLMResponse(
            text="Default cloud reply, Sir.",
            model_name=model_name,
            latency_ms=15.0,
            usage=TokenUsage(input_tokens=100, output_tokens=20, total_tokens=120),
        )


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_daily_token_budget": 100_000,
        "roxy_memory_db_path": ":memory:",
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_tier0_handles_greetings_time_status_math_and_honorific_with_zero_api_calls() -> None:
    llm = RecordingFakeLLM()
    brain = RoxyBrain(settings=_settings(), llm_client=llm)

    for prompt in [
        "hi",
        "Hey Roxy!",
        "good morning",
        "how are you?",
        "what time is it?",
        "what's the date today?",
        "system status",
        "what is 25 * 14?",
        "call me Boss",
        "thanks!",
    ]:
        result = brain.process_turn(prompt)
        assert result.route.tier == RouteTier.LOCAL
        assert result.usage.total_tokens == 0

    assert len(llm.calls) == 0
    assert brain.persona.honorific == "Boss"
    summary = brain.get_usage_summary()
    assert summary["local_hits"] == 10
    assert summary["zero_cost_pct"] == 100
    assert summary["estimated_tokens_saved"] > 0


def test_compound_requests_starting_with_greeting_do_not_get_intercepted_by_tier0() -> None:
    llm = RecordingFakeLLM(
        [
            LLMResponse(
                text="Here is the architecture plan, Sir.",
                model_name="reasoning-model",
                usage=TokenUsage(120, 40, 160),
            ),
            LLMResponse(
                text="Ready to text Alex when you confirm.",
                model_name="fast-model",
                usage=TokenUsage(100, 20, 120),
            ),
        ]
    )
    brain = RoxyBrain(settings=_settings(), llm_client=llm)

    r1 = brain.process_turn("Hi, please design the architecture for our gateway")
    assert r1.route.tier == RouteTier.REASONING

    r2 = brain.process_turn("Hey Roxy, text Alex that I am on my way")
    assert r2.route.tier == RouteTier.FAST
    assert len(llm.calls) == 2


def test_safe_math_blocks_injection_dos_and_div_by_zero() -> None:
    assert safe_evaluate_math("(12 + 8) * 3 / 2") == "30"
    assert safe_evaluate_math("2^10") == "1024"
    assert safe_evaluate_math("9**9**9**9") is None
    assert safe_evaluate_math("1 / 0") is None
    assert safe_evaluate_math("__import__('os').system('dir')") is None
    assert safe_evaluate_math("True + 1") is None


def test_cache_serves_repeated_queries_at_zero_cost_and_respects_persona_key() -> None:
    clock_now = [100.0]
    cache = ResponseCache(ttl_seconds=60, max_entries=16, clock=lambda: clock_now[0])
    llm = RecordingFakeLLM(
        [
            LLMResponse(
                text="Photosynthesis turns light into chemical energy, Sir.",
                model_name="fast-model",
                usage=TokenUsage(90, 25, 115),
            ),
            LLMResponse(
                text="Photosynthesis turns light into chemical energy, Boss.",
                model_name="fast-model",
                usage=TokenUsage(90, 25, 115),
            ),
            LLMResponse(
                text="Fresh answer after TTL expiry, Boss.",
                model_name="fast-model",
                usage=TokenUsage(90, 25, 115),
            ),
        ]
    )
    brain = RoxyBrain(settings=_settings(), llm_client=llm, cache=cache)

    first = brain.process_turn("What is photosynthesis?")
    assert first.route.tier == RouteTier.FAST
    assert len(llm.calls) == 1

    # Normalized repeat hit -> 0 API calls
    second = brain.process_turn("  what is   photosynthesis?! ")
    assert second.route.tier == RouteTier.CACHE
    assert second.usage.total_tokens == 0
    assert len(llm.calls) == 1

    # Honorific changed -> cache key differs -> calls LLM cleanly
    brain.set_honorific("Boss")
    third = brain.process_turn("What is photosynthesis?")
    assert third.route.tier == RouteTier.FAST
    assert len(llm.calls) == 2

    # Advance clock past TTL -> expires cleanly
    clock_now[0] += 120.0
    fourth = brain.process_turn("What is photosynthesis?")
    assert fourth.route.tier == RouteTier.FAST
    assert len(llm.calls) == 3


def test_cache_skips_time_sensitive_queries() -> None:
    cache = ResponseCache()
    persona = PersonaProfile()
    assert cache.is_cacheable("What is the weather today?") is False
    assert cache.is_cacheable("Who won the latest match?") is False
    assert cache.is_cacheable("Explain how HTTP works") is True
    cache.put("What is the weather today?", persona, reply_text="Sunny", model_name="fast")
    assert len(cache) == 0


def test_token_diet_prunes_tool_schemas_and_uses_compact_prompt_on_pure_qa() -> None:
    llm = RecordingFakeLLM()
    brain = RoxyBrain(settings=_settings(), llm_client=llm)

    brain.process_turn("Explain how DNS resolution works")
    assert len(llm.calls) == 1
    qa_call = llm.calls[0]
    assert qa_call["tool_declarations"] is None
    assert qa_call["max_output_tokens"] == 384
    assert "[Identity & Voice]" not in qa_call["system_instruction"]

    # Tool-intent query keeps declarations
    assert HybridRouter.needs_tools("Text Alex I am outside") is True
    assert HybridRouter.needs_tools("Explain how DNS works") is False


def test_daily_token_budget_blocks_excess_cloud_calls_while_local_still_works() -> None:
    llm = RecordingFakeLLM(
        [
            LLMResponse(
                text="Explained, Sir.",
                model_name="fast-model",
                usage=TokenUsage(80, 40, 120),
            )
        ]
    )
    brain = RoxyBrain(settings=_settings(roxy_daily_token_budget=100), llm_client=llm)

    ok_turn = brain.process_turn("Explain TCP handshake")
    assert ok_turn.error is None
    assert len(llm.calls) == 1

    # Budget (100) is now exceeded (120 >= 100)
    blocked = brain.process_turn("Explain UDP checksums")
    assert blocked.error == "daily_token_budget_exhausted"
    assert len(llm.calls) == 1  # No extra cloud call made!

    # Tier 0 local commands still work even when cloud budget is exhausted!
    local_ok = brain.process_turn("hi")
    assert local_ok.route.tier == RouteTier.LOCAL
    assert local_ok.error is None
