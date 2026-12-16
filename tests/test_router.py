"""Unit tests for the HybridRouter."""

from roxy.brain.router import HybridRouter, RouteTier


def _router() -> HybridRouter:
    return HybridRouter(
        fast_model="gemini-fast-test",
        reasoning_model="gemini-reason-test",
    )


def test_routes_quick_greeting_and_commands_to_fast() -> None:
    router = _router()
    for prompt in ["Hey Roxy", "What time is it?", "Pause the TV", "Status"]:
        decision = router.route(prompt)
        assert decision.tier == RouteTier.FAST
        assert decision.model_name == "gemini-fast-test"


def test_routes_planning_and_code_to_reasoning() -> None:
    router = _router()
    for prompt in [
        "Design the architecture for our device gateway",
        "Debug this function:\n```python\ndef f(): pass\n```",
        "Compare tradeoffs between SQLite and Postgres for cloud hosting",
    ]:
        decision = router.route(prompt)
        assert decision.tier == RouteTier.REASONING
        assert decision.model_name == "gemini-reason-test"


def test_routes_long_multipart_prompt_to_reasoning() -> None:
    router = _router()
    long_prompt = " ".join(["word"] * 40)
    decision = router.route(long_prompt)
    assert decision.tier == RouteTier.REASONING


def test_force_tier_overrides_heuristics() -> None:
    router = _router()
    decision = router.route("Design a full microservices architecture", force_tier=RouteTier.FAST)
    assert decision.tier == RouteTier.FAST
    assert decision.forced is True
