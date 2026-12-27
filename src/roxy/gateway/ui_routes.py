"""UI hydration/action API routes and PWA static hosting for ROXY Gateway."""

import mimetypes
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from roxy.brain.builtin_tools import (
    normalize_bluetooth_audio_name,
    queue_remote_keyboard_action,
    resolve_bluetooth_host,
)
from roxy.brain.engine import RoxyBrain
from roxy.brain.persona import FlirtLevel, ResponseMode
from roxy.clients.android_tv import ALLOWED_TV_COMMANDS
from roxy.gateway.connections import ConnectionManager
from roxy.gateway.registry import AuthenticatedDevice, DeviceRegistryStore
from roxy.tasks.calendar_hub import merge_and_dedup_events
from roxy.tasks.scheduler import build_daily_briefing
from roxy.tasks.store import parse_natural_trigger_time
from roxy.voice.pipeline import VoicePipeline
from roxy.voice.tts import FAVORITE_VOICE_PRESETS, VOICE_PRESETS

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")

UI_DIR = Path(__file__).resolve().parent.parent / "ui"


class PersonaUpdateRequest(BaseModel):
    """Update ROXY persona settings from the UI."""

    honorific: str | None = Field(default=None, min_length=1, max_length=40)
    flirt_level: FlirtLevel | None = None
    response_mode: ResponseMode | None = None


class ReminderCreateRequest(BaseModel):
    """Quick-create a reminder, alarm, or timer from the UI."""

    title: str = Field(..., min_length=1, max_length=200)
    kind: Literal["alarm", "reminder", "timer"] = "reminder"
    trigger_expression: str = Field(..., min_length=1, max_length=120)
    repeat_rule: Literal["none", "daily", "weekdays"] = "none"


class DealCreateRequest(BaseModel):
    """Quick-add a deal/budget watch item from the UI."""

    item_name: str = Field(..., min_length=1, max_length=160)
    max_price: float | None = Field(default=None, gt=0)
    currency: str = Field(default="CAD", min_length=3, max_length=6)
    category: str = Field(default="general", min_length=1, max_length=40)
    notes: str | None = Field(default=None, max_length=300)


class TVCommandRequest(BaseModel):
    """Queue a safe allowlisted Google Android TV command from the UI."""

    command: str = Field(..., min_length=1, max_length=32)
    room: str | None = Field(default=None, max_length=64)
    app: str | None = Field(default=None, max_length=120)
    query: str | None = Field(default=None, max_length=200)


class RemoteKeyboardRequest(BaseModel):
    """Type or send remote keys from the laptop keyboard onto a smart device."""

    target_device: str = Field(default="google-android-tv", min_length=1, max_length=64)
    action: Literal["text", "enter", "backspace", "space", "search", "clear"] = "text"
    text: str | None = Field(default=None, max_length=500)
    submit: bool = False
    room: str | None = Field(default=None, max_length=64)


class SavedChatCreateRequest(BaseModel):
    """Bookmark the active conversation session permanently."""

    title: str | None = Field(default=None, max_length=160)
    session_id: str | None = Field(default=None, max_length=120)


class BluetoothRouteRequest(BaseModel):
    """Connect, disconnect, switch, or refresh Bluetooth audio devices manually from the UI."""

    action: Literal["connect", "disconnect", "switch", "refresh"] = "connect"
    audio_device: str | None = Field(default=None, max_length=120)
    host_device: str = Field(default="samsung-s26-ultra", min_length=1, max_length=64)
    from_device: str | None = Field(default=None, max_length=64)


class BluetoothInventoryEntry(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    address: str = Field(default="", max_length=40)
    connected: bool = False


class BluetoothInventoryRequest(BaseModel):
    bonded: list[BluetoothInventoryEntry] = Field(default_factory=list, max_length=40)


def _safe_profile_view(brain: RoxyBrain) -> dict[str, Any]:
    """Build a privacy-safe PersonalProfile summary excluding `local_only` data."""
    prof = brain.personal.get_profile()
    identity = prof.identity.model_dump() if prof.identity.sensitivity == "normal" else {}
    schedule = prof.schedule.model_dump() if prof.schedule.sensitivity == "normal" else {}
    preferences = prof.preferences.model_dump() if prof.preferences.sensitivity == "normal" else {}
    people = [
        {"name": p.name, "relationship": p.relationship, "nickname": p.nickname}
        for p in prof.people
        if p.sensitivity == "normal"
    ]
    goals = [
        {"title": g.title, "category": g.category, "details": g.details}
        for g in prof.goals
        if g.sensitivity == "normal"
    ]
    devices = [
        {"device_name": d.device_name, "device_type": d.device_type, "room": d.room}
        for d in prof.devices
        if d.sensitivity == "normal"
    ]
    redacted_count = (
        len(prof.private_local_notes)
        + sum(1 for p in prof.people if p.sensitivity == "local_only")
        + sum(1 for g in prof.goals if g.sensitivity == "local_only")
        + sum(1 for d in prof.devices if d.sensitivity == "local_only")
        + sum(1 for b in prof.boundaries if b.sensitivity == "local_only")
        + (1 if prof.identity.sensitivity == "local_only" else 0)
        + (1 if prof.schedule.sensitivity == "local_only" else 0)
        + (1 if prof.preferences.sensitivity == "local_only" else 0)
    )
    return {
        "identity": identity,
        "schedule": schedule,
        "preferences": preferences,
        "people": people,
        "goals": goals,
        "devices": devices,
        "redacted_local_only_count": redacted_count,
    }


def register_ui_routes(
    app: FastAPI,
    *,
    roxy_brain: RoxyBrain,
    registry_store: DeviceRegistryStore,
    connections: ConnectionManager,
    v_pipeline: VoicePipeline,
    require_device: Any,
) -> None:
    """Attach UI bootstrap/action REST routes and serve the static PWA shell."""

    @app.get("/v1/ui/bootstrap")
    async def ui_bootstrap(
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
        session_id: str | None = Query(default=None),
    ) -> dict[str, Any]:
        sid = roxy_brain.resolve_session_id(
            device_id=device.device_id,
            explicit_session_id=session_id,
        )
        turns = roxy_brain.memory.load_recent_turns(session_id=sid, limit=30)
        saved_chats = roxy_brain.memory.store.list_saved_chats(limit=30)
        reminders = roxy_brain.tasks.list_reminders(status="pending", limit=30)
        events = roxy_brain.tasks.list_upcoming_events(limit=20)
        deals = roxy_brain.tasks.list_deal_watches(limit=30)
        devices = registry_store.list_devices(online_ids=connections.online_device_ids())
        briefing = build_daily_briefing(
            roxy_brain.tasks,
            roxy_brain.personal,
            honorific=roxy_brain.persona.honorific,
        )
        cal_hub = getattr(app.state, "calendar_hub", None)
        cal_sync = getattr(app.state, "calendar_sync", None)
        merged_events = merge_and_dedup_events(
            events,
            local_tz=datetime.now().astimezone().tzinfo,
        )
        cal_status = (
            cal_hub.status_dict()
            if cal_hub is not None
            else (cal_sync.status_dict() if cal_sync is not None else {"configured": False, "connected": False})
        )
        return {
            "device": {
                "device_id": device.device_id,
                "device_name": device.device_name,
                "device_type": device.device_type,
                "room": device.room,
                "priority": device.priority,
            },
            "persona": {
                "honorific": roxy_brain.persona.honorific,
                "flirt_level": roxy_brain.persona.flirt_level,
                "response_mode": roxy_brain.persona.response_mode,
                "language": roxy_brain.persona.language,
            },
            "voice": {
                "active_preset": v_pipeline.default_preset_id,
                "favorites": list(FAVORITE_VOICE_PRESETS),
                "presets": [
                    {
                        "preset_id": p.preset_id,
                        "label": p.label,
                        "accent": p.accent,
                        "description": p.description,
                        "is_favorite": p.preset_id in FAVORITE_VOICE_PRESETS,
                    }
                    for p in VOICE_PRESETS.values()
                ],
            },
            "usage": roxy_brain.get_usage_summary(),
            "session_id": sid,
            "chat_scope": roxy_brain.settings.roxy_chat_scope,
            "chat_retention_hours": roxy_brain.settings.roxy_chat_retention_hours,
            "history": [asdict(t) for t in turns],
            "saved_chats": [asdict(c) for c in saved_chats],
            "briefing": briefing,
            "reminders": [asdict(r) for r in reminders],
            "events": merged_events,
            "deals": [asdict(d) for d in deals],
            "devices": [d.model_dump(mode="json") for d in devices],
            "tv_installed_apps": list(getattr(app.state, "tv_installed_apps", [])),
            "pending_confirmation": roxy_brain.pending_confirmation,
            "calendar": cal_status,
        }

    @app.post("/v1/ui/persona")
    async def ui_update_persona(
        req: PersonaUpdateRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        _ = device
        if req.honorific is not None:
            try:
                roxy_brain.set_honorific(req.honorific)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if req.flirt_level is not None:
            roxy_brain.set_flirt_level(req.flirt_level)
        if req.response_mode is not None:
            roxy_brain.set_response_mode(req.response_mode)
        return {
            "honorific": roxy_brain.persona.honorific,
            "flirt_level": roxy_brain.persona.flirt_level,
            "response_mode": roxy_brain.persona.response_mode,
        }

    @app.post("/v1/ui/reminders")
    async def ui_create_reminder(
        req: ReminderCreateRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        try:
            trigger_at = parse_natural_trigger_time(req.trigger_expression)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        rec = roxy_brain.tasks.create_reminder(
            kind=req.kind,
            title=req.title.strip(),
            trigger_at=trigger_at,
            repeat_rule=req.repeat_rule,
            target_device_id=device.device_id,
        )
        return asdict(rec)

    @app.delete("/v1/ui/reminders/{reminder_id}")
    async def ui_dismiss_reminder(
        reminder_id: str,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        _ = device
        dismissed = roxy_brain.tasks.dismiss_reminder(reminder_id)
        if not dismissed:
            raise HTTPException(status_code=404, detail=f"Reminder '{reminder_id}' not found")
        return {"dismissed": True, "id": reminder_id}

    @app.post("/v1/ui/deals")
    async def ui_add_deal(
        req: DealCreateRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        _ = device
        rec = roxy_brain.tasks.add_deal_watch(
            item_name=req.item_name,
            max_price=req.max_price,
            currency=req.currency,
            category=req.category,
            notes=req.notes,
        )
        return asdict(rec)

    @app.delete("/v1/ui/deals/{deal_id}")
    async def ui_remove_deal(
        deal_id: str,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        _ = device
        removed = roxy_brain.tasks.remove_deal_watch(deal_id)
        if not removed:
            raise HTTPException(status_code=404, detail=f"Deal '{deal_id}' not found")
        return {"removed": True, "id": deal_id}

    @app.post("/v1/ui/tv")
    async def ui_tv_control(
        req: TVCommandRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        cmd = req.command.strip().lower()
        if cmd not in ALLOWED_TV_COMMANDS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported TV command '{cmd}'. Allowed: {sorted(ALLOWED_TV_COMMANDS)}",
            )
        app_name = req.app.strip() if req.app and req.app.strip() else None
        media_query = req.query.strip() if req.query and req.query.strip() else None
        if cmd == "open_app" and not app_name:
            raise HTTPException(status_code=400, detail="TV 'open_app' command requires non-empty 'app'.")
        if cmd == "play_media" and not media_query:
            raise HTTPException(status_code=400, detail="TV 'play_media' command requires non-empty 'query'.")
        action_type = "tv_power" if cmd in {"on", "off"} else "tv_media"
        payload: dict[str, Any] = {"command": cmd, "room": req.room or device.room or "bedroom"}
        if app_name is not None:
            payload["app"] = app_name
        if media_query is not None:
            payload["query"] = media_query
        rec = roxy_brain.tasks.queue_device_action(
            action_type=action_type,
            target_device_type="google-android-tv",
            payload=payload,
        )
        ws_dispatcher = getattr(app.state, "dispatch_tv_actions_ws", None)
        if ws_dispatcher is not None:
            await ws_dispatcher()
        return {
            "queued": True,
            "action_id": rec.action_id,
            "action_type": rec.action_type,
            "command": cmd,
            "app": app_name,
            "query": media_query,
        }

    @app.post("/v1/ui/remote-keyboard")
    async def ui_remote_keyboard(
        req: RemoteKeyboardRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        try:
            result = queue_remote_keyboard_action(
                roxy_brain.tasks,
                target_device=req.target_device,
                action=req.action,
                text=req.text,
                submit=req.submit,
                room=req.room or device.room or "bedroom",
                source_device=device.device_id,
                default_target="google-android-tv",
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        target = result["target_device"]
        ws_by_type = getattr(app.state, "dispatch_device_actions_ws", None)
        if ws_by_type is not None:
            await ws_by_type(target)
        elif target == "google-android-tv":
            ws_tv = getattr(app.state, "dispatch_tv_actions_ws", None)
            if ws_tv is not None:
                await ws_tv()
        return result

    @app.get("/v1/ui/bluetooth")
    async def ui_bluetooth_status(
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        _ = device
        bt_map: dict[str, Any] = getattr(app.state, "bt_inventory", {})
        return {
            "hosts": [
                {"device_type": "samsung-s26-ultra", "label": "Samsung S26 Ultra"},
                {"device_type": "samsung-tab-s12", "label": "Galaxy Tab S12 Ultra"},
                {"device_type": "samsung-watch9", "label": "Samsung Galaxy Watch9"},
                {"device_type": "windows-laptop", "label": "HP OMEN 16 Laptop"},
                {"device_type": "google-android-tv", "label": "Google TV Streamer 4K"},
            ],
            "presets": [
                "Sony WH-1000XM5",
                "Pixel Buds Pro 2",
                "Galaxy Buds4 Pro",
            ],
            "inventory": bt_map,
        }

    @app.post("/v1/ui/bluetooth/route")
    async def ui_bluetooth_route(
        req: BluetoothRouteRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        host = resolve_bluetooth_host(req.host_device, device.device_type)
        from_host = resolve_bluetooth_host(req.from_device, None) if req.from_device else None
        audio_name = normalize_bluetooth_audio_name(req.audio_device)
        if req.action in {"connect", "switch"} and not audio_name:
            raise HTTPException(status_code=400, detail="audio_device is required for connect/switch.")

        ws_by_type = getattr(app.state, "dispatch_device_actions_ws", None)
        queued: list[dict[str, Any]] = []

        if req.action == "refresh":
            rec = roxy_brain.tasks.queue_device_action(
                action_type="bt_audio_refresh",
                target_device_type=host,
                payload={},
            )
            queued.append({"action_id": rec.action_id, "action_type": rec.action_type, "target": host})
            if ws_by_type is not None:
                await ws_by_type(host)
        else:
            if (req.action == "switch" or from_host) and from_host and from_host != host:
                rec_disc = roxy_brain.tasks.queue_device_action(
                    action_type="bt_audio_disconnect",
                    target_device_type=from_host,
                    payload={"audio_device": audio_name or None},
                )
                queued.append({"action_id": rec_disc.action_id, "action_type": rec_disc.action_type, "target": from_host})
                if ws_by_type is not None:
                    await ws_by_type(from_host)

            act_type = "bt_audio_disconnect" if req.action == "disconnect" else "bt_audio_connect"
            rec = roxy_brain.tasks.queue_device_action(
                action_type=act_type,
                target_device_type=host,
                payload={"audio_device": audio_name or None},
            )
            queued.append({"action_id": rec.action_id, "action_type": rec.action_type, "target": host})
            if ws_by_type is not None:
                await ws_by_type(host)

        return {
            "queued": True,
            "action": req.action,
            "audio_device": audio_name or None,
            "host_device": host,
            "from_device": from_host,
            "queued_actions": queued,
        }

    @app.post("/v1/devices/bluetooth/inventory")
    async def report_bluetooth_inventory(
        req: BluetoothInventoryRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        bt_map: dict[str, Any] = getattr(app.state, "bt_inventory", {})
        bt_map[device.device_type] = {
            "device_id": device.device_id,
            "bonded": [item.model_dump() for item in req.bonded],
        }
        app.state.bt_inventory = bt_map
        return {"stored": True, "device_type": device.device_type, "count": len(req.bonded)}

    @app.get("/v1/ui/memories")
    async def ui_list_memories(
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
        limit: int = Query(default=40, ge=1, le=200),
    ) -> dict[str, Any]:
        _ = device
        records = roxy_brain.memory.list_memories(limit=limit)
        return {
            "memories": [
                {
                    "id": m.id,
                    "kind": m.kind,
                    "content": m.content,
                    "tags": m.tags,
                    "source_device": m.source_device,
                    "importance": m.importance,
                    "created_at": m.created_at,
                }
                for m in records
            ]
        }

    @app.delete("/v1/ui/memories/{memory_id}")
    async def ui_forget_memory(
        memory_id: str,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        _ = device
        ok = roxy_brain.memory.forget_memory(memory_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' not found")
        return {"deleted": True, "id": memory_id}

    @app.get("/v1/ui/saved-chats")
    async def ui_list_saved_chats(
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
        limit: int = Query(default=40, ge=1, le=200),
    ) -> dict[str, Any]:
        _ = device
        return {
            "saved_chats": [
                asdict(c) for c in roxy_brain.memory.store.list_saved_chats(limit=limit)
            ]
        }

    @app.post("/v1/ui/saved-chats")
    async def ui_save_active_chat(
        req: SavedChatCreateRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        sid = roxy_brain.resolve_session_id(
            device_id=device.device_id,
            explicit_session_id=req.session_id,
        )
        rec = roxy_brain.retention.save_conversation(
            sid,
            title=req.title,
            device_id=device.device_id,
            device_type=device.device_type,
        )
        if rec is None:
            raise HTTPException(status_code=400, detail="No turns in active chat to save yet")
        roxy_brain.history.clear()
        roxy_brain.history_digest.clear()
        return {"saved": True, "saved_chat": asdict(rec)}

    @app.delete("/v1/ui/saved-chats/{chat_id}")
    async def ui_delete_saved_chat(
        chat_id: str,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        _ = device
        ok = roxy_brain.memory.store.delete_saved_chat(chat_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Saved chat '{chat_id}' not found")
        return {"deleted": True, "id": chat_id}

    @app.get("/v1/ui/profile")
    async def ui_safe_profile(
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        _ = device
        return _safe_profile_view(roxy_brain)

    @app.post("/v1/ui/history/clear")
    async def ui_clear_history(
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        _ = device
        roxy_brain.clear_history()
        return {"cleared": True}

    if UI_DIR.is_dir():

        @app.get("/", include_in_schema=False)
        async def root_redirect() -> RedirectResponse:
            return RedirectResponse(url="/ui/", status_code=307)

        @app.get("/ui", include_in_schema=False)
        async def ui_redirect() -> RedirectResponse:
            return RedirectResponse(url="/ui/", status_code=307)

        app.mount("/ui", StaticFiles(directory=str(UI_DIR), html=True), name="roxy-ui")
