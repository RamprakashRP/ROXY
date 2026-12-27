"""Starter Tier 1 and Tier 2 built-in tools for ROXY Module 1 verification."""

import re
from datetime import datetime
from typing import Any

from roxy.brain.tools import ActionTier, ToolContext, ToolDefinition, ToolRegistry
from roxy.clients.android_tv import ALLOWED_TV_COMMANDS
from roxy.tasks.calendar_hub import UnifiedCalendarHub, infer_calendar_source
from roxy.tasks.scheduler import build_daily_briefing
from roxy.tasks.store import parse_natural_trigger_time
from roxy.tasks.web_deals import compare_unit_prices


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


def _save_current_chat(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.retention is None:
        raise RuntimeError("Chat retention manager is not attached")
    title = str(args.get("title", "")).strip() or None
    record = context.retention.save_conversation(
        context.session_id,
        title=title,
        device_id=context.device_id,
        device_type=context.device_type,
    )
    if record is None:
        return {
            "saved": False,
            "reason": "no_turns",
            "message": "There is no active conversation to save yet.",
        }
    return {
        "saved": True,
        "chat_id": record.id,
        "title": record.title,
        "turn_count": record.turn_count,
        "session_id": record.session_id,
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


def _set_alarm_or_reminder(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    kind = str(args.get("kind", "reminder")).strip().lower()
    if kind not in {"alarm", "reminder", "timer"}:
        kind = "reminder"
    title = str(args.get("title", "")).strip() or f"{kind.title()}"
    when = str(args.get("when", "")).strip()
    repeat_rule = str(args.get("repeat_rule", "none")).strip().lower()
    trigger_dt = parse_natural_trigger_time(when)
    rec = context.tasks.create_reminder(
        kind=kind,
        title=title,
        trigger_at=trigger_dt,
        repeat_rule=repeat_rule,
        target_device_id=context.device_id,
    )
    return {
        "created": True,
        "id": rec.id,
        "kind": rec.kind,
        "title": rec.title,
        "trigger_at": rec.trigger_at,
        "repeat_rule": rec.repeat_rule,
    }


def _list_alarms_and_reminders(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    items = context.tasks.list_reminders(status="pending", limit=20)
    return {
        "count": len(items),
        "items": [
            {
                "id": r.id,
                "kind": r.kind,
                "title": r.title,
                "trigger_at": r.trigger_at,
                "repeat_rule": r.repeat_rule,
            }
            for r in items
        ],
    }


def _add_calendar_event(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    title = str(args.get("title", "")).strip()
    when = str(args.get("start_time", "")).strip()
    if not title or not when:
        raise ValueError("title and start_time are required")
    start_dt = parse_natural_trigger_time(when)
    location = str(args.get("location", "")).strip() or None
    notes = str(args.get("notes", "")).strip() or None
    evt = context.tasks.add_calendar_event(
        title=title,
        start_at=start_dt,
        location=location,
        notes=notes,
    )
    return {"created": True, "id": evt.id, "title": evt.title, "start_at": evt.start_at}


def _list_upcoming_events(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    events = context.tasks.list_upcoming_events(limit=10)
    return {
        "count": len(events),
        "events": [
            {
                "id": e.id,
                "source": infer_calendar_source(e.id),
                "title": e.title,
                "start_at": e.start_at,
                "end_at": e.end_at,
                "location": e.location,
            }
            for e in events
        ],
    }


def _check_schedule_availability(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    hub = context.calendar_hub or UnifiedCalendarHub(context.tasks)
    date_or_range = str(args.get("date_or_range", "") or "").strip() or "today"
    sync_first = bool(args.get("sync_first", False))
    return hub.check_availability(date_or_range, sync_first=sync_first)


def _get_daily_briefing(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    text = build_daily_briefing(context.tasks, context.personal, honorific=context.honorific)
    return {"briefing": text}


def _control_tv(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    action = str(args.get("action", "")).strip().lower()
    if action not in ALLOWED_TV_COMMANDS:
        raise ValueError(f"Unsupported TV action '{action}'. Valid: {sorted(ALLOWED_TV_COMMANDS)}")
    app_name = str(args.get("app", "") or "").strip() or None
    media_query = str(args.get("query", "") or "").strip() or None
    if action == "open_app" and not app_name:
        raise ValueError("TV action 'open_app' requires an 'app' name (e.g., youtube, netflix, spotify).")
    if action == "play_media" and not media_query:
        raise ValueError("TV action 'play_media' requires a 'query' (movie, series, video, or song name).")
    action_type = "tv_power" if action in {"on", "off"} else "tv_media"
    payload: dict[str, Any] = {"command": action, "room": context.room or "bedroom"}
    if app_name is not None:
        payload["app"] = app_name
    if media_query is not None:
        payload["query"] = media_query
    rec = context.tasks.queue_device_action(
        action_type=action_type,
        target_device_type="google-android-tv",
        payload=payload,
    )
    return {
        "queued": True,
        "action_id": rec.action_id,
        "action_type": rec.action_type,
        "command": action,
        "app": app_name,
        "query": media_query,
        "target_device": "google-android-tv",
    }


def _resolve_contact(contact_query: str, context: ToolContext) -> tuple[str, str | None, str | None]:
    raw = contact_query.strip()
    digits = re.sub(r"[^0-9+]", "", raw)
    if len(re.sub(r"\D", "", digits)) >= 7 and re.fullmatch(r"[0-9+\-()\s.]+", raw):
        return raw, None, digits

    if context.personal is None:
        return raw, None, None
    q = raw.lower()
    for person in context.personal.get_profile().people:
        if (
            person.name.lower() == q
            or (person.nickname and person.nickname.lower() == q)
            or person.relationship.lower() == q
            or q in person.name.lower()
        ):
            clean_num = re.sub(r"[^0-9+]", "", person.phone_number) if person.phone_number else None
            return person.name, person.relationship, (clean_num or None)
    return raw, None, None


def _place_phone_call(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    raw_target = str(args.get("contact", "")).strip()
    if not raw_target:
        raise ValueError("contact is required")
    resolved_name, relationship, phone_number = _resolve_contact(raw_target, context)
    rec = context.tasks.queue_device_action(
        action_type="phone_call",
        target_device_type="samsung-s26-ultra",
        payload={
            "contact_name": resolved_name,
            "relationship": relationship,
            "phone_number": phone_number,
        },
    )
    return {
        "queued": True,
        "action_id": rec.action_id,
        "contact_name": resolved_name,
        "relationship": relationship,
        "phone_number": phone_number,
        "target_device": "samsung-s26-ultra",
    }


def _resolve_mobile_target(target_arg: str | None, context: ToolContext) -> str:
    raw = (target_arg or "").strip().lower()
    if raw in {"tablet", "tab", "samsung-tab-s12", "tab-s12", "s12"}:
        return "samsung-tab-s12"
    if raw in {"watch", "watch9", "watch 9", "galaxy watch", "samsung-watch9"}:
        return "samsung-watch9"
    if raw in {"phone", "mobile", "s26", "samsung-s26-ultra"}:
        return "samsung-s26-ultra"
    if context.device_type in {"samsung-tab-s12", "samsung-watch9"}:
        return context.device_type
    return "samsung-s26-ultra"


def _mobile_os_action(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    action = str(args.get("action", "")).strip().lower()
    target_device = _resolve_mobile_target(args.get("target_device"), context)

    if action == "open_app":
        app_name = str(args.get("app", "") or "").strip()
        if not app_name:
            raise ValueError("mobile_os_action 'open_app' requires an 'app' name.")
        rec = context.tasks.queue_device_action(
            action_type="os_open_app",
            target_device_type=target_device,
            payload={"app": app_name},
        )
        return {
            "queued": True,
            "action_id": rec.action_id,
            "action_type": rec.action_type,
            "app": app_name,
            "target_device": target_device,
        }

    if action == "set_alarm":
        hour = int(args["hour"])
        minute = int(args.get("minute", 0))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError("hour must be 0-23 and minute must be 0-59.")
        label = str(args.get("label", "") or "ROXY Alarm").strip() or "ROXY Alarm"
        payload: dict[str, Any] = {
            "hour": hour,
            "minute": minute,
            "label": label,
            "skip_ui": True,
        }
        rec = context.tasks.queue_device_action(
            action_type="os_alarm",
            target_device_type=target_device,
            payload=payload,
        )
        return {
            "queued": True,
            "action_id": rec.action_id,
            "action_type": rec.action_type,
            "hour": hour,
            "minute": minute,
            "label": label,
            "target_device": target_device,
        }

    volume_actions = {"volume_up", "volume_down", "volume_set", "mute", "unmute"}
    media_actions = {"media_pause", "media_play", "media_next", "media_previous"}
    hardware_actions = {
        "flashlight_on",
        "flashlight_off",
        "brightness_up",
        "brightness_down",
        "brightness_set",
        "dnd_on",
        "dnd_off",
    }

    if action in volume_actions:
        stream = str(args.get("stream", "media") or "media").strip().lower()
        payload = {"command": action, "stream": stream}
        if action == "volume_set":
            if "level" not in args:
                raise ValueError("volume_set requires 'level' (0-100).")
            level = int(args["level"])
            if not (0 <= level <= 100):
                raise ValueError("volume level must be 0-100.")
            payload["level"] = level
        else:
            steps = max(1, min(10, int(args.get("steps", 2))))
            payload["steps"] = steps
        rec = context.tasks.queue_device_action(
            action_type="os_volume",
            target_device_type=target_device,
            payload=payload,
        )
        return {
            "queued": True,
            "action_id": rec.action_id,
            "action_type": rec.action_type,
            "target_device": target_device,
            **payload,
        }

    if action in media_actions or action in hardware_actions:
        payload = {"command": action}
        if action == "brightness_set":
            if "level" not in args:
                raise ValueError("brightness_set requires 'level' (0-100).")
            level = int(args["level"])
            if not (0 <= level <= 100):
                raise ValueError("brightness level must be 0-100.")
            payload["level"] = level
        rec = context.tasks.queue_device_action(
            action_type="os_hardware",
            target_device_type=target_device,
            payload=payload,
        )
        return {
            "queued": True,
            "action_id": rec.action_id,
            "action_type": rec.action_type,
            "target_device": target_device,
            **payload,
        }

    if action in {"wake_word_on", "wake_word_off"}:
        enabled = action == "wake_word_on"
        rec = context.tasks.queue_device_action(
            action_type="os_wake_word",
            target_device_type=target_device,
            payload={"enabled": enabled},
        )
        return {
            "queued": True,
            "action_id": rec.action_id,
            "action_type": rec.action_type,
            "enabled": enabled,
            "target_device": target_device,
        }

    raise ValueError(
        "Unsupported mobile_os_action. Valid: open_app, set_alarm, volume_up, volume_down, "
        "volume_set, mute, unmute, media_pause, media_play, media_next, media_previous, "
        "flashlight_on, flashlight_off, brightness_up, brightness_down, brightness_set, "
        "dnd_on, dnd_off, wake_word_on, wake_word_off."
    )


_BT_HOST_ALIASES: dict[str, str] = {
    "phone": "samsung-s26-ultra",
    "mobile": "samsung-s26-ultra",
    "s26": "samsung-s26-ultra",
    "s26 ultra": "samsung-s26-ultra",
    "samsung-s26-ultra": "samsung-s26-ultra",
    "tablet": "samsung-tab-s12",
    "tab": "samsung-tab-s12",
    "tab s12": "samsung-tab-s12",
    "s12": "samsung-tab-s12",
    "samsung-tab-s12": "samsung-tab-s12",
    "tv": "google-android-tv",
    "google tv": "google-android-tv",
    "android tv": "google-android-tv",
    "streamer": "google-android-tv",
    "streamer 4k": "google-android-tv",
    "google-android-tv": "google-android-tv",
    "laptop": "windows-laptop",
    "pc": "windows-laptop",
    "omen": "windows-laptop",
    "omen 16": "windows-laptop",
    "windows": "windows-laptop",
    "windows-laptop": "windows-laptop",
    "watch": "samsung-watch9",
    "watch9": "samsung-watch9",
    "watch 9": "samsung-watch9",
    "galaxy watch": "samsung-watch9",
    "galaxy watch9": "samsung-watch9",
    "samsung-watch9": "samsung-watch9",
}

_BT_AUDIO_ALIASES: dict[str, str] = {
    "xm5": "Sony WH-1000XM5",
    "sony": "Sony WH-1000XM5",
    "sony xm5": "Sony WH-1000XM5",
    "sony headphones": "Sony WH-1000XM5",
    "wh-1000xm5": "Sony WH-1000XM5",
    "pixel buds": "Pixel Buds Pro 2",
    "pixel buds pro": "Pixel Buds Pro 2",
    "pixel buds pro 2": "Pixel Buds Pro 2",
    "galaxy buds": "Galaxy Buds4 Pro",
    "galaxy buds4": "Galaxy Buds4 Pro",
    "galaxy buds 4": "Galaxy Buds4 Pro",
    "galaxy buds4 pro": "Galaxy Buds4 Pro",
    "buds4": "Galaxy Buds4 Pro",
    "buds4 pro": "Galaxy Buds4 Pro",
    "samsung buds": "Galaxy Buds4 Pro",
    "buds": "Galaxy Buds4 Pro",
}


def resolve_bluetooth_host(target_arg: str | None, default_device_type: str | None) -> str:
    raw = re.sub(r"^(?:my|the|this)\s+", "", (target_arg or "").strip().lower()).strip()
    if raw in _BT_HOST_ALIASES:
        return _BT_HOST_ALIASES[raw]
    if default_device_type in {"samsung-s26-ultra", "samsung-tab-s12", "samsung-watch9", "google-android-tv", "windows-laptop"}:
        return default_device_type
    return "samsung-s26-ultra"


def normalize_bluetooth_audio_name(raw_name: str | None) -> str:
    raw = re.sub(r"^(?:my|the)\s+", "", (raw_name or "").strip()).strip()
    if not raw:
        return ""
    return _BT_AUDIO_ALIASES.get(raw.lower(), raw)


def _bluetooth_audio_route(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    action = str(args.get("action", "connect")).strip().lower()
    if action not in {"connect", "disconnect", "switch", "refresh"}:
        raise ValueError("Unsupported Bluetooth action. Valid: connect, disconnect, switch, refresh.")

    host_device = resolve_bluetooth_host(args.get("host_device"), context.device_type)
    from_raw = str(args.get("from_device", "") or "").strip()
    from_device = resolve_bluetooth_host(from_raw, None) if from_raw else None
    audio_device = normalize_bluetooth_audio_name(args.get("audio_device"))

    if action in {"connect", "switch"} and not audio_device:
        raise ValueError("audio_device is required for Bluetooth connect/switch.")

    queued_actions: list[dict[str, Any]] = []
    if action == "refresh":
        rec = context.tasks.queue_device_action(
            action_type="bt_audio_refresh",
            target_device_type=host_device,
            payload={},
        )
        queued_actions.append({"action_id": rec.action_id, "action_type": rec.action_type, "target": host_device})
    else:
        if (action == "switch" or from_device) and from_device and from_device != host_device:
            rec_disc = context.tasks.queue_device_action(
                action_type="bt_audio_disconnect",
                target_device_type=from_device,
                payload={"audio_device": audio_device or None},
            )
            queued_actions.append(
                {"action_id": rec_disc.action_id, "action_type": rec_disc.action_type, "target": from_device}
            )
        if action == "disconnect":
            rec = context.tasks.queue_device_action(
                action_type="bt_audio_disconnect",
                target_device_type=host_device,
                payload={"audio_device": audio_device or None},
            )
            queued_actions.append({"action_id": rec.action_id, "action_type": rec.action_type, "target": host_device})
        else:
            rec = context.tasks.queue_device_action(
                action_type="bt_audio_connect",
                target_device_type=host_device,
                payload={"audio_device": audio_device},
            )
            queued_actions.append({"action_id": rec.action_id, "action_type": rec.action_type, "target": host_device})

    return {
        "queued": True,
        "action": action,
        "audio_device": audio_device or None,
        "host_device": host_device,
        "from_device": from_device,
        "queued_actions": queued_actions,
    }


def queue_remote_keyboard_action(
    tasks: Any,
    *,
    target_device: str | None,
    action: str = "text",
    text: str | None = None,
    submit: bool = False,
    room: str | None = None,
    source_device: str | None = None,
    default_target: str = "google-android-tv",
) -> dict[str, Any]:
    """Normalize and enqueue a remote keyboard action for TV, phone, tablet, or watch."""
    if tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    target = resolve_bluetooth_host(target_device, default_target)
    action_name = (action or "text").strip().lower()
    if action_name not in {"text", "enter", "backspace", "space", "search", "clear"}:
        raise ValueError(
            "Unsupported remote keyboard action. Valid: text, enter, backspace, space, search, clear."
        )
    clean_text = re.sub(r"[\x00-\x1f\x7f]", "", text or "").strip() if text else ""
    if action_name == "text" and not clean_text:
        raise ValueError("Text is required when action is 'text'.")

    if target == "google-android-tv":
        resolved_room = (room or "bedroom").strip() or "bedroom"
        if action_name == "text":
            rec = tasks.queue_device_action(
                action_type="tv_input_text",
                target_device_type="google-android-tv",
                payload={
                    "command": "input_text",
                    "text": clean_text,
                    "submit": bool(submit),
                    "room": resolved_room,
                },
            )
        elif action_name == "clear":
            rec = tasks.queue_device_action(
                action_type="tv_input_text",
                target_device_type="google-android-tv",
                payload={"command": "clear_text", "room": resolved_room},
            )
        else:
            rec = tasks.queue_device_action(
                action_type="tv_media",
                target_device_type="google-android-tv",
                payload={"command": action_name, "room": resolved_room},
            )
    else:
        rec = tasks.queue_device_action(
            action_type="remote_keyboard",
            target_device_type=target,
            payload={
                "action": action_name,
                "text": clean_text,
                "submit": bool(submit),
                "source_device": source_device or "laptop",
            },
        )

    return {
        "queued": True,
        "action_id": rec.action_id,
        "action_type": rec.action_type,
        "target_device": target,
        "action": action_name,
        "submit": bool(submit),
    }


def _remote_keyboard_type(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return queue_remote_keyboard_action(
        context.tasks,
        target_device=args.get("target_device"),
        action=str(args.get("action", "text")),
        text=args.get("text"),
        submit=bool(args.get("submit", True)),
        room=context.room,
        source_device=context.device_id,
        default_target="google-android-tv",
    )


def _web_search(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.web_search is None:
        raise RuntimeError("WebSearchClient is not attached")
    query = str(args.get("query", "")).strip()
    max_results = int(args.get("max_results", 5))
    results = context.web_search.search(query, max_results=max_results)
    return {
        "query": query,
        "count": len(results),
        "results": [{"title": r.title, "url": r.url, "snippet": r.snippet} for r in results],
    }


def _search_deals(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.deal_hunter is None:
        raise RuntimeError("DealHunter is not attached")
    item = str(args.get("query", "")).strip()
    category = str(args.get("category", "general")).strip().lower()
    region = args.get("region")
    built_query, results = context.deal_hunter.search_deals(
        item,
        category=category,
        region=str(region) if region else None,
        max_results=int(args.get("max_results", 5)),
    )
    return {
        "query_used": built_query,
        "category": category,
        "count": len(results),
        "results": [{"title": r.title, "url": r.url, "snippet": r.snippet} for r in results],
    }


def _watch_deal_price(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    item_name = str(args.get("item_name", "")).strip()
    if not item_name:
        raise ValueError("item_name is required")
    max_price = float(args["max_price"]) if args.get("max_price") is not None else None
    category = str(args.get("category", "marketplace")).strip().lower()
    currency = str(args.get("currency", "CAD")).strip().upper()
    rec = context.tasks.add_deal_watch(
        item_name=item_name,
        max_price=max_price,
        currency=currency,
        category=category,
    )
    return {
        "watching": True,
        "id": rec.id,
        "item_name": rec.item_name,
        "max_price": rec.max_price,
        "currency": rec.currency,
        "category": rec.category,
    }


def _list_deal_watches(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if context.tasks is None:
        raise RuntimeError("DailyTaskStore is not attached")
    watches = context.tasks.list_deal_watches()
    return {
        "count": len(watches),
        "watches": [
            {
                "id": w.id,
                "item_name": w.item_name,
                "max_price": w.max_price,
                "currency": w.currency,
                "category": w.category,
            }
            for w in watches
        ],
    }


def _compare_prices(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    options = args.get("options") or []
    if not isinstance(options, list):
        raise TypeError("options must be a list of offer objects")
    return compare_unit_prices(options)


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
            name="save_current_chat",
            description="Permanently archive the current conversation transcript so it is never deleted by time-based cleanup.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Optional short title for the saved chat snapshot.",
                    },
                },
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_save_current_chat,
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

    registry.register(
        ToolDefinition(
            name="set_alarm_or_reminder",
            description="Create a persistent alarm, reminder, or timer (e.g. '7:30 AM', 'in 15 minutes').",
            parameters_schema={
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "description": "alarm, reminder, or timer"},
                    "title": {"type": "string", "description": "What the alarm/reminder is for"},
                    "when": {"type": "string", "description": "Time expression like '7:30 AM' or 'in 20 minutes'"},
                    "repeat_rule": {"type": "string", "description": "none, daily, or weekdays"},
                },
                "required": ["when"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_set_alarm_or_reminder,
        )
    )

    registry.register(
        ToolDefinition(
            name="list_alarms_and_reminders",
            description="List all pending alarms, reminders, and timers.",
            parameters_schema={"type": "object", "properties": {}},
            tier=ActionTier.TIER_1_AUTO,
            handler=_list_alarms_and_reminders,
        )
    )

    registry.register(
        ToolDefinition(
            name="add_calendar_event",
            description="Add an event to ROXY's calendar.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "start_time": {"type": "string", "description": "Time/date expression"},
                    "location": {"type": "string"},
                    "notes": {"type": "string"},
                },
                "required": ["title", "start_time"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_add_calendar_event,
        )
    )

    registry.register(
        ToolDefinition(
            name="list_upcoming_events",
            description="List upcoming calendar events across Google Calendar, Outlook/Teams, and local events.",
            parameters_schema={"type": "object", "properties": {}},
            tier=ActionTier.TIER_1_AUTO,
            handler=_list_upcoming_events,
        )
    )

    registry.register(
        ToolDefinition(
            name="check_schedule_availability",
            description=(
                "Check if the user is free or busy for a day or date range across BOTH Google Calendar "
                "and Microsoft Outlook/Teams Calendar (e.g. 'today', 'tomorrow', 'Friday', 'this week', '2026-12-18')."
            ),
            parameters_schema={
                "type": "object",
                "properties": {
                    "date_or_range": {
                        "type": "string",
                        "description": "Day or date range to check (today, tomorrow, Friday, next week, Dec 18, etc.)",
                    },
                    "sync_first": {
                        "type": "boolean",
                        "description": "Refresh connected Google and Outlook calendars before checking availability",
                    },
                },
                "required": ["date_or_range"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_check_schedule_availability,
        )
    )

    registry.register(
        ToolDefinition(
            name="get_daily_briefing",
            description="Generate the user's personalized daily briefing (calendar, alarms, deals, top goals).",
            parameters_schema={"type": "object", "properties": {}},
            tier=ActionTier.TIER_1_AUTO,
            handler=_get_daily_briefing,
        )
    )

    registry.register(
        ToolDefinition(
            name="control_tv",
            description=(
                "Control the bedroom Google TV Streamer 4K: power, volume, navigation, opening TV apps "
                "(YouTube, Netflix, Spotify, Prime Video, etc.), and playing movies, series, videos, or songs."
            ),
            parameters_schema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": (
                            "One of: on, off, play, pause, play_pause, rewind, fast_forward, "
                            "mute, unmute, mute_toggle, volume_up, volume_down, home, back, "
                            "up, down, left, right, select, settings, open_app, play_media"
                        ),
                    },
                    "app": {
                        "type": "string",
                        "description": "Target TV app name for open_app or play_media (e.g. youtube, netflix, spotify, prime_video, stremio, cloudstream)",
                    },
                    "query": {
                        "type": "string",
                        "description": "Movie, series, video, or song search query for play_media",
                    },
                },
                "required": ["action"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_control_tv,
        )
    )

    registry.register(
        ToolDefinition(
            name="place_phone_call",
            description="Place a phone call via Samsung S26 Ultra. Resolves known contacts/nicknames and requires user confirmation.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "contact": {"type": "string", "description": "Contact name, relationship, nickname, or phone number"}
                },
                "required": ["contact"],
            },
            tier=ActionTier.TIER_2_CONFIRM,
            handler=_place_phone_call,
            confirmation_template="Place a phone call to '{contact}' via Samsung S26 Ultra",
        )
    )

    registry.register(
        ToolDefinition(
            name="mobile_os_action",
            description=(
                "Run native Android OS actions on the user's phone (S26 Ultra) or tablet (Tab S12 Ultra): "
                "open apps, set native Clock alarms, adjust volume/mute, control media playback, "
                "toggle flashlight, adjust screen brightness, or toggle Do Not Disturb."
            ),
            parameters_schema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "open_app",
                            "set_alarm",
                            "volume_up",
                            "volume_down",
                            "volume_set",
                            "mute",
                            "unmute",
                            "media_pause",
                            "media_play",
                            "media_next",
                            "media_previous",
                            "flashlight_on",
                            "flashlight_off",
                            "brightness_up",
                            "brightness_down",
                            "brightness_set",
                            "dnd_on",
                            "dnd_off",
                            "wake_word_on",
                            "wake_word_off",
                        ],
                        "description": "OS action type",
                    },
                    "target_device": {
                        "type": "string",
                        "enum": ["phone", "tablet"],
                        "description": "Which Android device to target",
                    },
                    "app": {"type": "string", "description": "App name to open for open_app"},
                    "hour": {"type": "integer", "description": "24-hour clock hour (0-23) for set_alarm"},
                    "minute": {"type": "integer", "description": "Minute (0-59) for set_alarm"},
                    "label": {"type": "string", "description": "Optional alarm label"},
                    "level": {"type": "integer", "description": "0-100 percentage for volume_set or brightness_set"},
                    "stream": {"type": "string", "enum": ["media", "ring", "alarm", "call"], "description": "Audio stream"},
                    "steps": {"type": "integer", "description": "Step count for volume_up or volume_down"},
                },
                "required": ["action"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_mobile_os_action,
        )
    )

    registry.register(
        ToolDefinition(
            name="bluetooth_audio_route",
            description=(
                "Connect, disconnect, or switch Bluetooth audio devices (Sony WH-1000XM5, Pixel Buds Pro 2, "
                "Galaxy Buds4 Pro, or paired headsets) between the user's phone, tablet, TV, and laptop."
            ),
            parameters_schema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["connect", "disconnect", "switch", "refresh"],
                        "description": "Bluetooth routing action",
                    },
                    "audio_device": {
                        "type": "string",
                        "description": "Target Bluetooth audio device name (e.g. Sony WH-1000XM5, Pixel Buds Pro 2, Galaxy Buds4 Pro)",
                    },
                    "host_device": {
                        "type": "string",
                        "enum": ["phone", "tablet", "tv", "laptop"],
                        "description": "Host device to connect or disconnect the Bluetooth headset on",
                    },
                    "from_device": {
                        "type": "string",
                        "enum": ["phone", "tablet", "tv", "laptop"],
                        "description": "Optional previous host device to disconnect from when switching",
                    },
                },
                "required": ["action"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_bluetooth_audio_route,
        )
    )

    registry.register(
        ToolDefinition(
            name="remote_keyboard_type",
            description=(
                "Type text or send Enter/Search/Backspace/Clear from ROXY onto a smart device "
                "(google-android-tv, samsung-s26-ultra, samsung-tab-s12, samsung-watch9)."
            ),
            parameters_schema={
                "type": "object",
                "properties": {
                    "target_device": {
                        "type": "string",
                        "description": "Target device name: tv, phone, s26 ultra, tab s12, or watch9",
                    },
                    "action": {
                        "type": "string",
                        "enum": ["text", "enter", "backspace", "space", "search", "clear"],
                    },
                    "text": {"type": "string"},
                    "submit": {"type": "boolean"},
                },
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_remote_keyboard_type,
        )
    )

    registry.register(
        ToolDefinition(
            name="web_search",
            description="Search the web for answers, documentation, coding help, or factual lookups.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer"},
                },
                "required": ["query"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_web_search,
        )
    )

    registry.register(
        ToolDefinition(
            name="search_deals",
            description="Search for food deals, promos, marketplace/auction bargains, tech discounts, or legal free streaming/gaming deals.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "category": {
                        "type": "string",
                        "description": "food, marketplace, auction, tech, gaming, streaming, or general",
                    },
                    "region": {"type": "string"},
                    "max_results": {"type": "integer"},
                },
                "required": ["query"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_search_deals,
        )
    )

    registry.register(
        ToolDefinition(
            name="watch_deal_price",
            description="Add an item to the user's persistent price/deal watchlist.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "item_name": {"type": "string"},
                    "max_price": {"type": "number"},
                    "currency": {"type": "string"},
                    "category": {"type": "string"},
                },
                "required": ["item_name"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_watch_deal_price,
        )
    )

    registry.register(
        ToolDefinition(
            name="list_deal_watches",
            description="List items currently on the user's deal watchlist.",
            parameters_schema={"type": "object", "properties": {}},
            tier=ActionTier.TIER_1_AUTO,
            handler=_list_deal_watches,
        )
    )

    registry.register(
        ToolDefinition(
            name="compare_prices",
            description="Compare multiple offers by total cost (price + shipping) and unit cost to find the cheapest deal.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "options": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "price": {"type": "number"},
                                "shipping": {"type": "number"},
                                "quantity": {"type": "number"},
                            },
                            "required": ["name", "price"],
                        },
                    }
                },
                "required": ["options"],
            },
            tier=ActionTier.TIER_1_AUTO,
            handler=_compare_prices,
        )
    )

    return registry
