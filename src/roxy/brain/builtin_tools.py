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


def _remember_memory(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.memory is None:
        raise RuntimeError("Persistent memory manager is not attached")
    content = str(args.get("content", "")).strip()
    kind = str(args.get("kind", "fact")).strip() or "fact"
    raw_tags = args.get("tags") or []
    tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else []
    importance = int(args.get("importance", 3))
    record, created = context.memory.remember(
        content,
        kind=kind,
        tags=tags,
        source_device=context.device_type,
        importance=importance,
    )
    return {
        "saved": True,
        "created_new": created,
        "memory_id": record.id,
        "kind": record.kind,
        "content": record.content,
    }


def _recall_memories(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.memory is None:
        raise RuntimeError("Persistent memory manager is not attached")
    query = str(args.get("query", "")).strip()
    limit = int(args.get("limit", 5))
    if not query:
        records = context.memory.list_memories(limit=limit)
        return {
            "count": len(records),
            "memories": [
                {"id": m.id, "kind": m.kind, "content": m.content, "score": 1.0}
                for m in records
            ],
        }
    matches = context.memory.recall(query, limit=limit)
    return {
        "count": len(matches),
        "memories": [
            {
                "id": m.record.id,
                "kind": m.record.kind,
                "content": m.record.content,
                "score": m.score,
            }
            for m in matches
        ],
    }


def _forget_memory(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.memory is None:
        raise RuntimeError("Persistent memory manager is not attached")
    memory_id = str(args.get("memory_id", "")).strip()
    query = str(args.get("query", "")).strip()
    if memory_id:
        deleted = context.memory.forget_memory(memory_id)
        return {"deleted": deleted, "memory_id": memory_id}
    if query:
        removed = context.memory.forget_matching(query, limit=3)
        return {
            "deleted": len(removed) > 0,
            "removed_ids": [r.id for r in removed],
            "removed_contents": [r.content for r in removed],
        }
    raise ValueError("Provide either memory_id or query to forget a memory")


def _update_personal_profile(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.personal is None:
        raise RuntimeError("PersonalProfileService is not attached")
    action = str(args.get("action", "set_field")).strip().lower()
    if action == "set_field":
        section = str(args.get("section", "")).strip()
        key = str(args.get("key", "")).strip()
        value = str(args.get("value", "")).strip()
        if not section or not key:
            raise ValueError("section and key are required for set_field")
        context.personal.update_field(section, key, value)
        return {"updated": True, "section": section, "key": key, "value": value}
    if action == "add_person":
        name = str(args.get("name", "")).strip()
        rel = str(args.get("relationship", "contact")).strip()
        notes = args.get("notes")
        context.personal.add_person(name, relationship=rel, notes=str(notes) if notes else None)
        return {"updated": True, "added_person": name, "relationship": rel}
    if action == "add_goal":
        title = str(args.get("title", "")).strip()
        cat = str(args.get("category", "personal")).strip()
        details = args.get("details")
        context.personal.add_goal(title, category=cat, details=str(details) if details else None)
        return {"updated": True, "added_goal": title, "category": cat}
    raise ValueError(f"Unsupported profile action '{action}'")


def _get_personal_profile(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.personal is None:
        raise RuntimeError("PersonalProfileService is not attached")
    p = context.personal.get_profile()
    return {
        "identity": p.identity.model_dump(),
        "schedule": p.schedule.model_dump(),
        "people": [person.model_dump() for person in p.people],
        "preferences": p.preferences.model_dump(),
        "goals": [g.model_dump() for g in p.goals],
        "devices": [d.model_dump() for d in p.devices],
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

    registry.register(
        ToolDefinition(
            name="remember_memory",
            description="Save a persistent long-term fact, preference, routine, or note about the user.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "Concise fact, preference, or note to remember permanently.",
                    },
                    "kind": {
                        "type": "string",
                        "description": "Category: fact, preference, routine, episode, or note.",
                    },
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional keywords/tags.",
                    },
                    "importance": {
                        "type": "integer",
                        "description": "Importance from 1 (low) to 5 (critical).",
                    },
                },
                "required": ["content"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_remember_memory,
        )
    )

    registry.register(
        ToolDefinition(
            name="recall_memories",
            description="Search persistent long-term memories relevant to a topic or query.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search topic or question (empty lists top memories).",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of memories to return.",
                    },
                },
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_recall_memories,
        )
    )

    registry.register(
        ToolDefinition(
            name="forget_memory",
            description="Delete a stored long-term memory by ID or matching topic. Requires confirmation.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "memory_id": {
                        "type": "string",
                        "description": "Exact memory ID (e.g., mem-1a2b3c4d).",
                    },
                    "query": {
                        "type": "string",
                        "description": "Topic/phrase to match for deletion if memory_id is unknown.",
                    },
                },
            },
            tier=ActionTier.TIER_2_CONFIRM,
            handler=_forget_memory,
            confirmation_template="Delete stored memory matching id='{memory_id}' query='{query}'",
        )
    )

    registry.register(
        ToolDefinition(
            name="update_personal_profile",
            description="Update the user's structured personal profile (identity, schedule, preferences, people, or goals).",
            parameters_schema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "One of: set_field, add_person, add_goal.",
                    },
                    "section": {"type": "string", "description": "identity, schedule, or preferences"},
                    "key": {"type": "string", "description": "Field name inside the section"},
                    "value": {"type": "string", "description": "Field value (comma-separated for lists)"},
                    "name": {"type": "string", "description": "Person name (for add_person)"},
                    "relationship": {"type": "string", "description": "Person relationship"},
                    "title": {"type": "string", "description": "Goal title (for add_goal)"},
                    "category": {"type": "string", "description": "Goal category"},
                    "details": {"type": "string", "description": "Optional notes/details"},
                    "notes": {"type": "string", "description": "Optional notes"},
                },
                "required": ["action"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_update_personal_profile,
        )
    )

    registry.register(
        ToolDefinition(
            name="get_personal_profile",
            description="Read the user's stored personal profile (identity, schedule, people, preferences, goals, devices).",
            parameters_schema={"type": "object", "properties": {}},
            tier=ActionTier.TIER_1_AUTO,
            handler=_get_personal_profile,
        )
    )

    return registry
