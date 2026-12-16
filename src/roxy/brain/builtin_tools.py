"""Starter Tier 1 and Tier 2 built-in tools for ROXY Module 1 verification."""

from datetime import datetime
from typing import Any

from roxy.brain.tools import ActionTier, ToolContext, ToolDefinition, ToolRegistry


def _get_current_time(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    now = datetime.now().astimezone()
    return {
        "iso": now.isoformat(),
        "readable": now.strftime("%A, %B %d, %Y at %I:%M %p %Z"),
        "device_type": context.device_type,
    }


def _get_system_status(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return {
        "status": "online",
        "honorific": context.honorific,
        "flirt_level": context.flirt_level,
        "response_mode": context.response_mode,
        "device_type": context.device_type,
        "room": context.room or "unspecified",
        "fast_model": context.fast_model,
        "reasoning_model": context.reasoning_model,
    }


def _update_user_honorific(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    new_honorific = str(args.get("honorific", "")).strip()
    if not new_honorific:
        raise ValueError("honorific must be a non-empty string")
    previous = context.honorific
    context.honorific = new_honorific
    return {
        "previous_honorific": previous,
        "new_honorific": new_honorific,
        "message": f"Updated honorific from '{previous}' to '{new_honorific}'.",
    }


def _send_external_message(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    recipient = str(args.get("recipient", "")).strip()
    message = str(args.get("message", "")).strip()
    channel = str(args.get("channel", "sms")).strip()
    if not recipient or not message:
        raise ValueError("recipient and message are required")
    record = {"recipient": recipient, "message": message, "channel": channel}
    context.sent_messages.append(record)
    return {
        "dispatched": True,
        "simulated_in_module_1": True,
        "record": record,
    }


def create_default_tool_registry() -> ToolRegistry:
    """Create the Module 1 tool registry with Tier 1 and Tier 2 starter tools."""
    registry = ToolRegistry()

    registry.register(
        ToolDefinition(
            name="get_current_time",
            description="Return the current local date and time.",
            parameters_schema={
                "type": "object",
                "properties": {},
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_get_current_time,
        )
    )

    registry.register(
        ToolDefinition(
            name="get_system_status",
            description="Return ROXY's current brain status, active models, and persona configuration.",
            parameters_schema={
                "type": "object",
                "properties": {},
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_get_system_status,
        )
    )

    registry.register(
        ToolDefinition(
            name="update_user_honorific",
            description="Change how ROXY addresses the user (for example, 'Sir', 'Boss', or their name).",
            parameters_schema={
                "type": "object",
                "properties": {
                    "honorific": {
                        "type": "string",
                        "description": "The new name or title ROXY should call the user.",
                    }
                },
                "required": ["honorific"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_update_user_honorific,
        )
    )

    registry.register(
        ToolDefinition(
            name="send_external_message",
            description=(
                "Send an external message (SMS, WhatsApp, or email) to a contact. "
                "Requires explicit user confirmation before executing."
            ),
            parameters_schema={
                "type": "object",
                "properties": {
                    "recipient": {
                        "type": "string",
                        "description": "Contact name, email, or phone number.",
                    },
                    "message": {
                        "type": "string",
                        "description": "Exact message body to send.",
                    },
                    "channel": {
                        "type": "string",
                        "description": "Delivery channel such as sms, whatsapp, or email.",
                    },
                },
                "required": ["recipient", "message"],
            },
            tier=ActionTier.TIER_2_CONFIRM,
            handler=_send_external_message,
            confirmation_template=(
                "Send {channel} message to '{recipient}': \"{message}\""
            ),
        )
    )

    return registry
