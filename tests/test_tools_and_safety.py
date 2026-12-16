"""Unit tests for ToolRegistry and Tier 1 / Tier 2 safety gates."""

from roxy.brain.builtin_tools import create_default_tool_registry
from roxy.brain.tools import ActionTier, ToolContext


def test_tier_1_tool_executes_automatically() -> None:
    registry = create_default_tool_registry()
    ctx = ToolContext(honorific="Sir", device_type="windows-laptop")

    result = registry.invoke("update_user_honorific", {"honorific": "Boss"}, ctx)
    assert result.status == "executed"
    assert ctx.honorific == "Boss"


def test_tier_2_tool_requires_confirmation_before_execution() -> None:
    registry = create_default_tool_registry()
    ctx = ToolContext()

    gated = registry.invoke(
        "send_external_message",
        {"recipient": "Alex", "message": "On my way", "channel": "whatsapp"},
        ctx,
        confirmed=False,
    )
    assert gated.status == "pending_confirmation"
    assert gated.pending_confirmation is not None
    assert len(ctx.sent_messages) == 0

    executed = registry.invoke(
        "send_external_message",
        {"recipient": "Alex", "message": "On my way", "channel": "whatsapp"},
        ctx,
        confirmed=True,
    )
    assert executed.status == "executed"
    assert len(ctx.sent_messages) == 1
    assert ctx.sent_messages[0]["recipient"] == "Alex"


def test_registry_exports_gemini_declarations_with_tiers() -> None:
    registry = create_default_tool_registry()
    decls = registry.to_gemini_declarations()
    names = {d["name"] for d in decls}
    assert {"get_current_time", "get_system_status", "update_user_honorific", "send_external_message"} <= names
    msg_decl = next(d for d in decls if d["name"] == "send_external_message")
    assert ActionTier.TIER_2_CONFIRM.value in msg_decl["description"]
