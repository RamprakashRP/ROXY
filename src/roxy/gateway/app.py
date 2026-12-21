"""FastAPI REST + WebSocket Gateway for ROXY."""

import asyncio
import base64
import binascii
import hmac
import html
import logging
import secrets
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from typing import Annotated, Any
from uuid import uuid4

import anyio
import uvicorn
from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from roxy import __version__
from roxy.brain.engine import RoxyBrain
from roxy.brain.router import RouteTier
from roxy.config import RoxySettings, get_settings
from roxy.gateway.arbitrator import DeviceContextArbitrator
from roxy.gateway.bridges import (
    EchoDotBridgeRequest,
    RayBanMetaBridgeRequest,
    RayBanMetaBridgeResponse,
    S26UltraBridgeRequest,
    S26UltraBridgeResponse,
    build_alexa_response,
    extract_echo_utterance,
)
from roxy.gateway.connections import ConnectionManager
from roxy.gateway.ratelimit import SlidingWindowRateLimiter
from roxy.gateway.registry import AuthenticatedDevice, DeviceRegistryStore
from roxy.gateway.schemas import (
    DeviceInfo,
    DeviceRegistrationRequest,
    DeviceRegistrationResponse,
    GatewayMessageRequest,
    GatewayMessageResponse,
    ProactiveNotificationRecord,
    ProactiveNotificationRequest,
    ProactivePushResult,
    VoicePresetSelectRequest,
    VoiceSpeakRequest,
    VoiceTranscribeRequest,
    VoiceTranscribeResponse,
)
from roxy.gateway.ui_routes import register_ui_routes
from roxy.tasks.calendar_hub import UnifiedCalendarHub
from roxy.tasks.google_calendar import GoogleCalendarSyncService
from roxy.tasks.outlook_calendar import OutlookCalendarSyncService
from roxy.tasks.scheduler import ProactiveTaskScheduler
from roxy.tasks.watchdog import (
    EmailTransport,
    InactivityWatchdog,
    ResendEmailTransport,
    SmtplibEmailTransport,
)
from roxy.voice.pipeline import VoicePipeline, clean_for_speech
from roxy.voice.stt import (
    GeminiAudioSTT,
    GroqWhisperSTT,
    MockSTTProvider,
    STTProvider,
    VoiceTranscriber,
)
from roxy.voice.tts import (
    FAVORITE_VOICE_PRESETS,
    VOICE_PRESETS,
    EdgeTTSProvider,
    MockTTSProvider,
    TTSProvider,
    negotiate_audio_format,
)
from roxy.voice.vad import VoiceActivityDetector

logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: RoxySettings | None = None,
    brain: RoxyBrain | None = None,
    arbitrator: DeviceContextArbitrator | None = None,
    voice_pipeline: VoicePipeline | None = None,
    transcriber: VoiceTranscriber | None = None,
    calendar_service: GoogleCalendarSyncService | None = None,
    outlook_service: OutlookCalendarSyncService | None = None,
    watchdog_service: InactivityWatchdog | None = None,
) -> FastAPI:
    """Create the FastAPI Gateway application wrapping RoxyBrain."""
    cfg = settings or get_settings()
    roxy_brain = brain or RoxyBrain(settings=cfg, device_type="gateway")
    registry_store = DeviceRegistryStore(
        roxy_brain.memory.store._conn,
        roxy_brain.memory.store._lock,
    )
    ctx_arbitrator = arbitrator or DeviceContextArbitrator(
        dedup_window_seconds=cfg.roxy_dedup_window_seconds
    )
    connections = ConnectionManager()
    brain_lock = asyncio.Lock()

    if voice_pipeline is not None:
        v_pipeline = voice_pipeline
    else:
        tts_provider: TTSProvider = (
            MockTTSProvider() if cfg.roxy_tts_provider == "mock" else EdgeTTSProvider()
        )
        saved_preset = roxy_brain.memory.load_preference("voice_preset")
        preset_id = (
            str(saved_preset)
            if isinstance(saved_preset, str) and saved_preset in VOICE_PRESETS
            else cfg.roxy_voice_preset
        )
        v_pipeline = VoicePipeline(tts_provider, default_preset_id=preset_id)

    if transcriber is not None:
        v_transcriber = transcriber
    else:
        stt_provider: STTProvider
        if cfg.roxy_stt_provider == "mock":
            stt_provider = MockSTTProvider()
        elif cfg.roxy_stt_provider == "groq_whisper" and cfg.roxy_stt_api_key is not None:
            stt_provider = GroqWhisperSTT(
                api_key=cfg.roxy_stt_api_key.get_secret_value(),
                base_url=cfg.roxy_stt_base_url,
                model_name=cfg.roxy_stt_model,
            )
        else:
            stt_provider = GeminiAudioSTT(
                api_key=cfg.google_ai_studio_api_key.get_secret_value(),
                model_name=cfg.roxy_fast_model,
            )
        vad = VoiceActivityDetector(
            rms_threshold=cfg.roxy_vad_rms_threshold,
            min_speech_ms=cfg.roxy_vad_min_speech_ms,
        )
        v_transcriber = VoiceTranscriber(stt_provider, vad=vad)

    if cfg.roxy_gateway_admin_key is not None and cfg.roxy_gateway_admin_key.get_secret_value().strip():
        admin_key = cfg.roxy_gateway_admin_key.get_secret_value().strip()
    elif cfg.roxy_env == "production":
        raise ValueError("ROXY_GATEWAY_ADMIN_KEY must be explicitly set when ROXY_ENV=production")
    else:
        admin_key = secrets.token_urlsafe(24)
        logger.warning(
            "ROXY_GATEWAY_ADMIN_KEY not set; generated ephemeral admin key for this process: %s",
            admin_key,
        )

    rate_limiter = SlidingWindowRateLimiter(
        max_requests_per_minute=cfg.roxy_rate_limit_per_minute
    )

    async def _dispatch_due_reminder(item: Any) -> None:
        targets = (
            [item.target_device_id]
            if item.target_device_id
            else [d.device_id for d in registry_store.list_devices()]
        )
        for target_id in targets:
            rec = registry_store.enqueue_notification(
                target_device_id=target_id,
                title=f"ROXY {item.kind.title()}",
                message=f"{item.title}, {roxy_brain.persona.honorific}.",
                urgency="high" if item.kind == "alarm" else "normal",
            )
            sent_live = await connections.send_json(
                target_id,
                {"type": "proactive_push", "payload": rec.model_dump(mode="json")},
            )
            if sent_live:
                registry_store.mark_notification_delivered(rec.notification_id)

    scheduler = ProactiveTaskScheduler(roxy_brain.tasks, on_trigger=_dispatch_due_reminder)
    calendar_sync = calendar_service or GoogleCalendarSyncService(
        roxy_brain.memory,
        roxy_brain.tasks,
        client_id=cfg.roxy_google_client_id,
        client_secret=(
            cfg.roxy_google_client_secret.get_secret_value()
            if cfg.roxy_google_client_secret is not None
            else None
        ),
        redirect_uri=cfg.resolved_google_redirect_uri,
        calendar_id=cfg.roxy_google_calendar_id,
    )
    outlook_sync = outlook_service or OutlookCalendarSyncService(
        roxy_brain.memory,
        roxy_brain.tasks,
        ics_url=(
            cfg.roxy_outlook_ics_url.get_secret_value()
            if cfg.roxy_outlook_ics_url is not None
            else None
        ),
        client_id=cfg.roxy_outlook_client_id,
        client_secret=(
            cfg.roxy_outlook_client_secret.get_secret_value()
            if cfg.roxy_outlook_client_secret is not None
            else None
        ),
        tenant_id=cfg.roxy_outlook_tenant_id,
        redirect_uri=cfg.resolved_outlook_redirect_uri,
    )
    calendar_hub = UnifiedCalendarHub(roxy_brain.tasks, google=calendar_sync, outlook=outlook_sync)
    roxy_brain.context.calendar_hub = calendar_hub
    if watchdog_service is not None:
        watchdog = watchdog_service
    else:
        email_transport: EmailTransport | None = None
        if cfg.roxy_resend_api_key is not None and cfg.roxy_resend_api_key.get_secret_value().strip():
            email_transport = ResendEmailTransport(
                api_key=cfg.roxy_resend_api_key.get_secret_value().strip(),
            )
        elif (
            cfg.roxy_smtp_username
            and cfg.roxy_smtp_password is not None
            and cfg.roxy_smtp_password.get_secret_value().strip()
        ):
            email_transport = SmtplibEmailTransport(
                host=cfg.roxy_smtp_host,
                port=cfg.roxy_smtp_port,
                username=cfg.roxy_smtp_username,
                password=cfg.roxy_smtp_password.get_secret_value(),
                from_addr=cfg.roxy_smtp_from,
            )
        watchdog = InactivityWatchdog(
            roxy_brain.memory,
            alert_email_to=cfg.roxy_alert_email_to,
            threshold_days=cfg.roxy_inactivity_alert_days,
            cooldown_hours=cfg.roxy_inactivity_cooldown_hours,
            public_url=cfg.roxy_public_url,
            email_transport=email_transport,
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):  # type: ignore[no-untyped-def]
        scheduler_task: asyncio.Task[None] | None = None

        async def _scheduler_loop() -> None:
            last_cal_sync_mono = 0.0
            last_chat_sweep_mono = 0.0
            sync_interval_s = max(0, cfg.roxy_calendar_sync_interval_minutes) * 60.0
            sweep_interval_s = max(0, cfg.roxy_chat_sweep_interval_minutes) * 60.0
            while True:
                await asyncio.sleep(cfg.roxy_scheduler_interval_seconds)
                try:
                    await scheduler.tick()
                except Exception:
                    logger.exception("Background scheduler tick error")
                try:
                    await anyio.to_thread.run_sync(watchdog.evaluate_and_notify)
                except Exception:
                    logger.exception("Inactivity watchdog check error")
                now_mono = asyncio.get_running_loop().time()
                if sync_interval_s > 0 and now_mono - last_cal_sync_mono >= sync_interval_s:
                    last_cal_sync_mono = now_mono
                    try:
                        if calendar_hub.status_dict()["connected"]:
                            await anyio.to_thread.run_sync(calendar_hub.sync_all)
                    except Exception:
                        logger.exception("Background dual-calendar sync error")
                if (
                    sweep_interval_s > 0
                    and cfg.roxy_chat_retention_hours > 0
                    and now_mono - last_chat_sweep_mono >= sweep_interval_s
                ):
                    last_chat_sweep_mono = now_mono
                    try:
                        await anyio.to_thread.run_sync(
                            lambda: roxy_brain.retention.prune_expired_chats(
                                retention_hours=cfg.roxy_chat_retention_hours
                            )
                        )
                    except Exception:
                        logger.exception("Background chat retention sweep error")

        if cfg.roxy_scheduler_enabled:
            scheduler_task = asyncio.create_task(_scheduler_loop())
        try:
            yield
        finally:
            if scheduler_task is not None:
                scheduler_task.cancel()
                with suppress(asyncio.CancelledError):
                    await scheduler_task

    app = FastAPI(
        title="ROXY Central Device Gateway",
        version=__version__,
        description="Device-agnostic REST + WebSocket Hub for ROXY.",
        lifespan=lifespan,
    )
    allowed_origins = cfg.effective_allowed_origins
    if allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Admin-Key"],
        )

    @app.middleware("http")
    async def rate_limit_middleware(request: Request, call_next: Any) -> Any:
        path = request.url.path
        is_exempt = path in {"/", "/health", "/.well-known/assetlinks.json"} or path.startswith("/ui")
        if not is_exempt and cfg.roxy_rate_limit_per_minute > 0:
            auth = request.headers.get("authorization", "")
            client_host = request.client.host if request.client else "unknown"
            key = auth[:32] if auth.lower().startswith("bearer ") else client_host
            allowed, retry_after = rate_limiter.check_allowed(key)
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Slow down."},
                    headers={"Retry-After": str(retry_after)},
                )
        response = await call_next(request)
        if path.startswith("/ui"):
            response.headers["Cache-Control"] = "no-cache"
        if (
            response.status_code < 400
            and path.startswith("/v1/")
            and not path.startswith("/v1/watchdog")
            and path not in {
                "/v1/scheduler/tick",
                "/v1/notifications/pending",
                "/v1/bridges/s26-ultra/poll",
                "/v1/bridges/mobile/poll",
                "/v1/devices/bluetooth/inventory",
            }
            and not path.endswith("/actions")
        ):
            watchdog.record_activity(path)
        return response
    app.state.settings = cfg
    app.state.brain = roxy_brain
    app.state.registry_store = registry_store
    app.state.arbitrator = ctx_arbitrator
    app.state.connections = connections
    app.state.voice_pipeline = v_pipeline
    app.state.transcriber = v_transcriber
    app.state.admin_key = admin_key
    app.state.scheduler = scheduler
    app.state.calendar_sync = calendar_sync
    app.state.outlook_sync = outlook_sync
    app.state.calendar_hub = calendar_hub
    app.state.watchdog = watchdog

    async def dispatch_device_actions_ws(target_device_type: str) -> int:
        """Push queued actions to native (non-web-PWA) WebSocket device bridges if connected."""
        online_ids = connections.online_device_ids()
        if not online_ids:
            return 0
        target_ids = [
            d.device_id
            for d in registry_store.list_devices()
            if d.device_type == target_device_type
            and d.device_id in online_ids
            and not d.device_id.endswith("-web")
        ]
        if not target_ids:
            return 0
        queued = roxy_brain.tasks.peek_queued_device_actions(target_device_type)
        if not queued:
            return 0
        delivered_ids: list[str] = []
        for action in queued:
            msg = {
                "type": "device_action",
                "payload": {
                    "action_id": action.action_id,
                    "action_type": action.action_type,
                    "target_device_type": action.target_device_type,
                    "payload": action.payload,
                    "created_at": action.created_at,
                },
            }
            sent_any = False
            for dev_id in target_ids:
                if await connections.send_json(dev_id, msg):
                    sent_any = True
            if sent_any:
                delivered_ids.append(action.action_id)
        if delivered_ids:
            roxy_brain.tasks.mark_device_actions_dispatched(delivered_ids)
        return len(delivered_ids)

    app.state.dispatch_tv_actions_ws = lambda: dispatch_device_actions_ws("google-android-tv")
    app.state.dispatch_device_actions_ws = dispatch_device_actions_ws
    app.state.tv_installed_apps = []

    def require_admin(
        x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None,
    ) -> None:
        if not x_admin_key or not hmac.compare_digest(x_admin_key, admin_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing X-Admin-Key",
            )

    def require_device(
        authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    ) -> AuthenticatedDevice:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing Bearer device token",
            )
        token = authorization[7:].strip()
        device = registry_store.authenticate_token(token)
        if device is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or revoked device token",
            )
        return device

    def require_admin_or_device(
        x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None,
        authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    ) -> None:
        if x_admin_key and hmac.compare_digest(x_admin_key, admin_key):
            return
        if (
            authorization
            and authorization.lower().startswith("bearer ")
            and registry_store.authenticate_token(authorization[7:].strip()) is not None
        ):
            return
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid X-Admin-Key or Bearer device token required",
        )

    async def _execute_turn(
        device: AuthenticatedDevice,
        payload: GatewayMessageRequest,
    ) -> GatewayMessageResponse:
        request_id = f"req-{uuid4().hex[:8]}"
        effective_device_id = payload.device_id or device.device_id
        effective_type = payload.device_type or device.device_type
        effective_room = payload.room if payload.room is not None else device.room

        # Guard against duplicate utterances picked up by multiple same-room devices
        if not payload.image_base64 and ctx_arbitrator.should_deduplicate(
            text=payload.text,
            device_id=effective_device_id,
            room=effective_room,
            priority=device.priority,
        ):
            return GatewayMessageResponse(
                request_id=request_id,
                reply_text="Already handled by your nearby active device.",
                route_tier="dedup",
                model_name="gateway:deduplicator",
                latency_ms=0.0,
                tokens_used=0,
                source_device_id=effective_device_id,
                target_device_id=effective_device_id,
                room=effective_room,
                deduplicated=True,
            )

        forced_tier = RouteTier(payload.force_tier) if payload.force_tier else None

        async with brain_lock:
            roxy_brain.switch_device(
                effective_type,
                room=effective_room,
                device_id=effective_device_id,
                session_id=payload.session_id,
            )
            try:
                turn_result = await anyio.to_thread.run_sync(
                    lambda: roxy_brain.process_turn(
                        payload.text,
                        force_tier=forced_tier,
                        image_base64=payload.image_base64,
                        image_mime_type=payload.image_mime_type,
                        vision_profile=payload.vision_profile,
                    )
                )
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=str(exc),
                ) from exc

        target_id = ctx_arbitrator.resolve_reply_target(
            source_device_id=effective_device_id,
            explicit_target_device_id=payload.reply_target_device_id,
            online_device_ids=connections.online_device_ids(),
        )
        pending_dict = None
        if turn_result.pending_confirmation is not None:
            p = turn_result.pending_confirmation
            pending_dict = {
                "confirmation_id": p.confirmation_id,
                "tool_name": p.tool_name,
                "arguments": p.arguments,
                "summary": p.summary,
            }

        response = GatewayMessageResponse(
            request_id=request_id,
            reply_text=turn_result.reply_text,
            route_tier=turn_result.route.tier.value,
            model_name=turn_result.route.model_name,
            latency_ms=turn_result.total_latency_ms,
            tokens_used=turn_result.usage.total_tokens,
            source_device_id=effective_device_id,
            target_device_id=target_id,
            room=effective_room,
            pending_confirmation=pending_dict,
            recalled_memories_count=len(turn_result.recalled_memories),
            deduplicated=False,
            error=turn_result.error,
        )

        # Forward response to another live WebSocket device when explicitly targeted
        if target_id != effective_device_id:
            await connections.send_json(
                target_id,
                {"type": "turn_response", "payload": response.model_dump(mode="json")},
            )

        if turn_result.tool_results:
            await dispatch_device_actions_ws("google-android-tv")
            await dispatch_device_actions_ws("samsung-s26-ultra")
            await dispatch_device_actions_ws("samsung-tab-s12")
            await dispatch_device_actions_ws("samsung-watch9")
            await dispatch_device_actions_ws("windows-laptop")

        watchdog.record_activity(f"turn:{effective_device_id}")
        return response

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "connected_devices": sorted(connections.online_device_ids()),
            "registered_devices_count": len(registry_store.list_devices()),
        }

    @app.post(
        "/v1/devices/register",
        response_model=DeviceRegistrationResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_admin)],
    )
    async def register_device(req: DeviceRegistrationRequest) -> DeviceRegistrationResponse:
        info, token = registry_store.register_device(
            device_id=req.device_id,
            device_name=req.device_name,
            device_type=req.device_type,
            room=req.room,
            priority=req.priority,
        )
        return DeviceRegistrationResponse(device=info, bearer_token=token)

    @app.get(
        "/v1/devices",
        response_model=list[DeviceInfo],
        dependencies=[Depends(require_admin_or_device)],
    )
    async def list_devices() -> list[DeviceInfo]:
        return registry_store.list_devices(online_ids=connections.online_device_ids())

    @app.delete(
        "/v1/devices/{device_id}",
        dependencies=[Depends(require_admin)],
    )
    async def revoke_device(device_id: str) -> dict[str, Any]:
        revoked = registry_store.revoke_device(device_id)
        if not revoked:
            raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found")
        await connections.close_device(device_id)
        return {"revoked": True, "device_id": device_id}

    @app.post(
        "/v1/devices/{device_id}/rotate",
        response_model=DeviceRegistrationResponse,
        dependencies=[Depends(require_admin)],
    )
    async def rotate_device_token(device_id: str) -> DeviceRegistrationResponse:
        rotated = registry_store.rotate_device_token(device_id)
        if rotated is None:
            raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found")
        await connections.close_device(device_id)
        info, new_token = rotated
        return DeviceRegistrationResponse(device=info, bearer_token=new_token)

    @app.post("/v1/chat", response_model=GatewayMessageResponse)
    async def chat_turn(
        req: GatewayMessageRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> GatewayMessageResponse:
        return await _execute_turn(device, req)

    @app.get("/v1/usage", dependencies=[Depends(require_admin_or_device)])
    async def usage_summary() -> dict[str, int | str]:
        return roxy_brain.get_usage_summary()

    @app.post(
        "/v1/notifications/push",
        response_model=ProactivePushResult,
        dependencies=[Depends(require_admin)],
    )
    async def push_notification(req: ProactiveNotificationRequest) -> ProactivePushResult:
        if req.target_device_id:
            if registry_store.get_device(req.target_device_id) is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Target device '{req.target_device_id}' is not registered",
                )
            targets = [req.target_device_id]
        else:
            all_devs = registry_store.list_devices()
            targets = [d.device_id for d in all_devs]

        delivered_live: list[str] = []
        queued_offline: list[str] = []
        notif_ids: list[str] = []

        for target_id in targets:
            record = registry_store.enqueue_notification(
                target_device_id=target_id,
                title=req.title,
                message=req.message,
                urgency=req.urgency,
            )
            notif_ids.append(record.notification_id)
            sent_live = await connections.send_json(
                target_id,
                {"type": "proactive_push", "payload": record.model_dump(mode="json")},
            )
            if sent_live:
                registry_store.mark_notification_delivered(record.notification_id)
                delivered_live.append(target_id)
            else:
                queued_offline.append(target_id)

        return ProactivePushResult(
            delivered_live=delivered_live,
            queued_offline=queued_offline,
            notification_ids=notif_ids,
        )

    @app.get(
        "/v1/notifications/pending",
        response_model=list[ProactiveNotificationRecord],
    )
    async def pending_notifications(
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> list[ProactiveNotificationRecord]:
        return registry_store.pop_pending_notifications(device.device_id)

    @app.post("/v1/scheduler/tick", dependencies=[Depends(require_admin)])
    async def scheduler_tick() -> dict[str, Any]:
        due = await scheduler.tick()
        return {
            "triggered_count": len(due),
            "triggered_ids": [item.id for item in due],
        }

    @app.get("/v1/watchdog/status", dependencies=[Depends(require_admin_or_device)])
    async def watchdog_status() -> dict[str, Any]:
        return watchdog.status_dict()

    @app.post("/v1/watchdog/check", dependencies=[Depends(require_admin)])
    async def watchdog_check(force: bool = Query(default=False)) -> dict[str, Any]:
        res = await anyio.to_thread.run_sync(lambda: watchdog.evaluate_and_notify(force=force))
        return asdict(res)

    @app.get("/v1/calendar/status", dependencies=[Depends(require_admin_or_device)])
    async def calendar_status() -> dict[str, Any]:
        return calendar_hub.status_dict()

    @app.get("/v1/calendar/oauth/start", dependencies=[Depends(require_admin_or_device)])
    async def calendar_oauth_start() -> dict[str, str]:
        try:
            auth_url = calendar_sync.build_auth_url()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"auth_url": auth_url, "redirect_uri": calendar_sync.redirect_uri}

    @app.get("/v1/calendar/oauth/callback", response_class=HTMLResponse)
    async def calendar_oauth_callback(
        code: str | None = Query(default=None),
        state: str | None = Query(default=None),
        error: str | None = Query(default=None),
    ) -> HTMLResponse:
        if error:
            safe_err = html.escape(error)
            return HTMLResponse(
                f"<html><body style='background:#000;color:#fff;font-family:sans-serif;padding:24px'>"
                f"<h2 style='color:#ff0000'>Google Calendar Error</h2><p>{safe_err}</p>"
                f"<a href='/ui/' style='color:#ff0000'>Return to ROXY</a></body></html>",
                status_code=400,
            )
        if not code or not state:
            raise HTTPException(status_code=400, detail="Missing OAuth code or state")
        try:
            calendar_sync.exchange_code(code=code, state=state)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return HTMLResponse(
            "<html><body style='background:#000;color:#fff;font-family:sans-serif;padding:24px'>"
            "<h2 style='color:#ff0000'>ROXY Google Calendar Connected</h2>"
            "<p>Your Google Calendar is synced with ROXY.</p>"
            "<a href='/ui/' style='color:#ff0000'>Open ROXY UI</a></body></html>"
        )

    class OutlookIcsConnectRequest(BaseModel):
        ics_url: str = Field(..., min_length=8, max_length=2000)

    @app.post("/v1/calendar/outlook/ics", dependencies=[Depends(require_admin_or_device)])
    async def outlook_ics_connect(req: OutlookIcsConnectRequest) -> dict[str, Any]:
        try:
            outlook_sync.set_ics_url(req.ics_url)
            synced = await anyio.to_thread.run_sync(outlook_sync.sync_upcoming_events)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        status_info = outlook_sync.status_dict()
        return {
            "connected": True,
            "mode": status_info["mode"],
            "ics_url_masked": status_info["ics_url_masked"],
            "synced_count": len(synced),
        }

    @app.delete("/v1/calendar/outlook/ics", dependencies=[Depends(require_admin_or_device)])
    async def outlook_ics_disconnect() -> dict[str, Any]:
        removed = outlook_sync.clear_ics_url()
        return {"disconnected": True, "removed_events": removed}

    @app.get("/v1/calendar/outlook/oauth/start", dependencies=[Depends(require_admin_or_device)])
    async def outlook_oauth_start() -> dict[str, str]:
        try:
            auth_url = outlook_sync.build_auth_url()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"auth_url": auth_url, "redirect_uri": outlook_sync.redirect_uri}

    @app.get("/v1/calendar/outlook/oauth/callback", response_class=HTMLResponse)
    async def outlook_oauth_callback(
        code: str | None = Query(default=None),
        state: str | None = Query(default=None),
        error: str | None = Query(default=None),
    ) -> HTMLResponse:
        if error:
            safe_err = html.escape(error)
            return HTMLResponse(
                f"<html><body style='background:#000;color:#fff;font-family:sans-serif;padding:24px'>"
                f"<h2 style='color:#ff0000'>Outlook Calendar Error</h2><p>{safe_err}</p>"
                f"<a href='/ui/' style='color:#ff0000'>Return to ROXY</a></body></html>",
                status_code=400,
            )
        if not code or not state:
            raise HTTPException(status_code=400, detail="Missing OAuth code or state")
        try:
            outlook_sync.exchange_code(code=code, state=state)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return HTMLResponse(
            "<html><body style='background:#000;color:#fff;font-family:sans-serif;padding:24px'>"
            "<h2 style='color:#ff0000'>ROXY Outlook / Teams Calendar Connected</h2>"
            "<p>Your Outlook / Teams Calendar is now connected to ROXY.</p>"
            "<a href='/ui/' style='color:#ff0000'>Open ROXY UI</a></body></html>"
        )

    @app.post("/v1/calendar/sync", dependencies=[Depends(require_admin_or_device)])
    async def calendar_sync_now() -> dict[str, Any]:
        if not calendar_hub.status_dict()["connected"]:
            raise HTTPException(
                status_code=400,
                detail="No external calendars connected. Connect Google Calendar or Waterloo Outlook (.ics) first.",
            )
        res = await anyio.to_thread.run_sync(calendar_hub.sync_all)
        if res["synced_count"] == 0 and res["errors"]:
            first_err = next(iter(res["errors"].values()))
            raise HTTPException(status_code=400, detail=first_err)
        return res

    @app.get("/v1/calendar/availability", dependencies=[Depends(require_admin_or_device)])
    async def calendar_availability(
        date_or_range: str = Query(default="today"),
        sync_first: bool = Query(default=False),
    ) -> dict[str, Any]:
        try:
            return await anyio.to_thread.run_sync(
                lambda: calendar_hub.check_availability(date_or_range, sync_first=sync_first)
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/v1/devices/{device_type}/actions", dependencies=[Depends(require_admin_or_device)])
    async def pop_device_actions(device_type: str) -> list[dict[str, Any]]:
        actions = roxy_brain.tasks.pop_queued_device_actions(device_type)
        return [
            {
                "action_id": a.action_id,
                "action_type": a.action_type,
                "target_device_type": a.target_device_type,
                "payload": a.payload,
                "created_at": a.created_at,
            }
            for a in actions
        ]

    @app.get("/v1/bridges/contracts", dependencies=[Depends(require_admin_or_device)])
    async def bridge_contracts() -> dict[str, Any]:
        """Machine-readable integration contract for external device projects."""
        return {
            "auth_header": "Authorization: Bearer <device_token>",
            "bridges": {
                "echo_dot": {
                    "endpoint": "POST /v1/bridges/echo-dot",
                    "accepts": ["Alexa Skills Kit JSON", "{'utterance': '...'}"],
                    "returns": "Alexa v1.0 PlainText response envelope",
                },
                "rayban_meta": {
                    "endpoint": "POST /v1/bridges/rayban-meta",
                    "accepts": ["text or audio_base64 (WAV/PCM16)", "include_audio (bool)"],
                    "returns": "reply_text + speakable_text + optional MP3 audio_base64",
                },
                "s26_ultra": {
                    "endpoint": "POST /v1/bridges/s26-ultra",
                    "accepts": ["text or audio_base64", "include_audio (bool)"],
                    "returns": "reply_text + pending_notifications + queued_phone_actions",
                },
                "android_tv": {
                    "endpoint": "GET /v1/devices/google-android-tv/actions",
                    "adapter": "roxy.clients.android_tv.AndroidTVAdapter",
                },
                "windows_laptop": {
                    "sdk": "roxy.clients.windows_laptop.WindowsLaptopClient",
                },
            },
        }

    @app.post("/v1/bridges/echo-dot")
    async def echo_dot_bridge(
        req: EchoDotBridgeRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        kind, utterance = extract_echo_utterance(req)
        if kind == "launch":
            return build_alexa_response(
                f"Roxy is listening, {roxy_brain.persona.honorific}. What do you need?",
                should_end_session=False,
                meta={"route_tier": "local"},
            )
        if kind == "session_end":
            return build_alexa_response(
                f"Anytime, {roxy_brain.persona.honorific}.",
                should_end_session=True,
                meta={"route_tier": "local"},
            )
        if not utterance:
            raise HTTPException(status_code=400, detail="Missing Echo Dot utterance or Alexa slot")

        # Pin to fast tier on Echo Dot to respect Alexa's ~8s response timeout
        gw_req = GatewayMessageRequest(
            text=utterance,
            device_id=device.device_id,
            device_type="echo-dot",
            room=req.room if req.room is not None else device.room,
            modality="voice_transcript",
            force_tier="fast",
        )
        resp = await _execute_turn(device, gw_req)
        spoken = clean_for_speech(resp.reply_text)
        return build_alexa_response(
            spoken,
            should_end_session=False,
            meta={
                "route_tier": resp.route_tier,
                "tokens_used": resp.tokens_used,
                "deduplicated": resp.deduplicated,
            },
        )

    async def _resolve_bridge_text(
        *,
        text: str | None,
        audio_b64: str | None,
        mime_type: str,
        sample_rate: int,
    ) -> tuple[str | None, bool]:
        cleaned = (text or "").strip()
        if cleaned:
            return cleaned, False
        if not audio_b64:
            raise HTTPException(status_code=400, detail="Provide either text or audio_base64")
        try:
            raw_audio = base64.b64decode(audio_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Invalid base64 audio payload") from exc
        trans = await v_transcriber.transcribe_audio(
            raw_audio,
            mime_type=mime_type,
            sample_rate=sample_rate,
        )
        if trans.filtered_as_silence or not trans.text:
            return None, True
        return trans.text, False

    @app.post("/v1/bridges/rayban-meta", response_model=RayBanMetaBridgeResponse)
    async def rayban_meta_bridge(
        req: RayBanMetaBridgeRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> RayBanMetaBridgeResponse:
        utterance, silenced = await _resolve_bridge_text(
            text=req.text,
            audio_b64=req.audio_base64,
            mime_type=req.mime_type,
            sample_rate=req.sample_rate,
        )
        if not utterance and req.image_base64:
            utterance = "Describe what I am looking at concisely."
            silenced = False
        if silenced or utterance is None:
            return RayBanMetaBridgeResponse(
                reply_text="",
                speakable_text="",
                route_tier="vad_filtered",
                tokens_used=0,
                silence_filtered=True,
            )

        gw_req = GatewayMessageRequest(
            text=utterance,
            device_id=device.device_id,
            device_type="rayban-meta",
            room=req.room if req.room is not None else device.room,
            modality="voice_transcript",
            image_base64=req.image_base64,
            image_mime_type=req.image_mime_type,
            vision_profile=req.vision_profile,
        )
        resp = await _execute_turn(device, gw_req)
        spoken = clean_for_speech(resp.reply_text)
        audio_b64_out: str | None = None
        mime_out: str | None = None
        active_preset: str | None = None

        if req.include_audio and not resp.deduplicated and spoken:
            try:
                audio_bytes, _ = await v_pipeline.synthesize_text(
                    spoken,
                    preset_id=req.preset_id,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            audio_b64_out = base64.b64encode(audio_bytes).decode("ascii")
            mime_out = "audio/mpeg"
            active_preset = req.preset_id or v_pipeline.default_preset_id

        return RayBanMetaBridgeResponse(
            reply_text=resp.reply_text,
            speakable_text=spoken,
            route_tier=resp.route_tier,
            tokens_used=resp.tokens_used,
            deduplicated=resp.deduplicated,
            silence_filtered=False,
            audio_base64=audio_b64_out,
            mime_type=mime_out,
            preset_id=active_preset,
        )

    def _pop_s26_pending_payload(device_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        pending_notifs = [
            n.model_dump(mode="json")
            for n in registry_store.pop_pending_notifications(device_id)
        ]
        queued_calls = [
            {
                "action_id": a.action_id,
                "action_type": a.action_type,
                "payload": a.payload,
                "created_at": a.created_at,
            }
            for a in roxy_brain.tasks.pop_queued_device_actions("samsung-s26-ultra")
        ]
        return pending_notifs, queued_calls

    @app.get("/.well-known/assetlinks.json", include_in_schema=False)
    async def android_asset_links() -> list[dict[str, Any]]:
        """Google Digital Asset Links manifest verifying Trusted Web Activity ownership."""
        fps = [fp.strip().upper() for fp in cfg.roxy_android_sha256_fingerprints if fp.strip()]
        if not fps:
            return []
        return [
            {
                "relation": ["delegate_permission/common.handle_all_urls"],
                "target": {
                    "namespace": "android_app",
                    "package_name": cfg.roxy_android_package_name,
                    "sha256_cert_fingerprints": fps,
                },
            }
        ]

    @app.get("/v1/android/companion-config", dependencies=[Depends(require_admin_or_device)])
    async def android_companion_config() -> dict[str, Any]:
        """Return TWA package info and Android Quick Trigger / deep-link endpoints."""
        base = (cfg.roxy_public_url or f"http://127.0.0.1:{cfg.roxy_gateway_port}").rstrip("/")
        return {
            "package_name": cfg.roxy_android_package_name,
            "sha256_configured": bool(cfg.roxy_android_sha256_fingerprints),
            "assetlinks_url": f"{base}/.well-known/assetlinks.json",
            "twa_start_url": f"{base}/ui/",
            "deep_links": {
                "voice_listen": f"{base}/ui/?action=listen",
                "crimson_hud": f"{base}/ui/?action=hud",
                "daily_briefing": f"{base}/ui/?action=briefing",
            },
            "poll_endpoint": f"{base}/v1/bridges/s26-ultra/poll",
            "turn_endpoint": f"{base}/v1/bridges/s26-ultra",
        }

    @app.get("/v1/bridges/s26-ultra/poll")
    async def s26_ultra_poll(
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        """Zero-LLM background poll endpoint for Tasker/MacroDroid/Android Quick Actions."""
        pending_notifs, queued_calls = _pop_s26_pending_payload(device.device_id)
        first_call = queued_calls[0]["payload"] if queued_calls else {}
        first_notif = pending_notifs[0] if pending_notifs else {}
        return {
            "device_id": device.device_id,
            "pending_notifications": pending_notifs,
            "queued_phone_actions": queued_calls,
            "has_call": bool(queued_calls),
            "first_call_contact": first_call.get("contact_name"),
            "first_call_number": first_call.get("phone_number"),
            "has_notifications": bool(pending_notifs),
            "first_notification_title": first_notif.get("title"),
            "first_notification_message": first_notif.get("message"),
        }

    @app.post("/v1/bridges/s26-ultra", response_model=S26UltraBridgeResponse)
    async def s26_ultra_bridge(
        req: S26UltraBridgeRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> S26UltraBridgeResponse:
        return await _run_mobile_bridge_turn(req, device, "samsung-s26-ultra")

    def _pop_mobile_pending_payload(
        device_id: str, target_device_type: str
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        notifs = [
            {
                "notification_id": n.notification_id,
                "title": n.title,
                "message": n.message,
                "urgency": n.urgency,
                "created_at": n.created_at,
            }
            for n in registry_store.pop_pending_notifications(device_id)
        ]
        actions = [
            {
                "action_id": a.action_id,
                "action_type": a.action_type,
                "target_device_type": a.target_device_type,
                "payload": a.payload,
                "created_at": a.created_at,
            }
            for a in roxy_brain.tasks.pop_queued_device_actions(target_device_type)
        ]
        return notifs, actions

    async def _run_mobile_bridge_turn(
        req: S26UltraBridgeRequest,
        device: AuthenticatedDevice,
        target_type: str,
    ) -> S26UltraBridgeResponse:
        utterance, silenced = await _resolve_bridge_text(
            text=req.text,
            audio_b64=req.audio_base64,
            mime_type=req.mime_type,
            sample_rate=req.sample_rate,
        )
        pending_notifs, queued_actions = _pop_mobile_pending_payload(device.device_id, target_type)

        if silenced or utterance is None:
            return S26UltraBridgeResponse(
                reply_text="",
                route_tier="vad_filtered",
                tokens_used=0,
                silence_filtered=True,
                pending_notifications=pending_notifs,
                queued_phone_actions=queued_actions,
            )

        gw_req = GatewayMessageRequest(
            text=utterance,
            device_id=device.device_id,
            device_type=target_type,
            room=req.room if req.room is not None else device.room,
            modality="voice_transcript" if req.audio_base64 else "text",
        )
        resp = await _execute_turn(device, gw_req)

        _, newly_queued = _pop_mobile_pending_payload(device.device_id, target_type)
        queued_actions.extend(newly_queued)

        audio_b64_out: str | None = None
        mime_out: str | None = None
        if req.include_audio and not resp.deduplicated:
            try:
                audio_bytes, _ = await v_pipeline.synthesize_text(
                    resp.reply_text,
                    preset_id=req.preset_id,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            audio_b64_out = base64.b64encode(audio_bytes).decode("ascii")
            mime_out = "audio/mpeg"

        return S26UltraBridgeResponse(
            reply_text=resp.reply_text,
            route_tier=resp.route_tier,
            tokens_used=resp.tokens_used,
            deduplicated=resp.deduplicated,
            silence_filtered=False,
            pending_confirmation=resp.pending_confirmation,
            audio_base64=audio_b64_out,
            mime_type=mime_out,
            pending_notifications=pending_notifs,
            queued_phone_actions=queued_actions,
        )

    @app.get("/v1/bridges/mobile/poll")
    async def mobile_bridge_poll(
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> dict[str, Any]:
        """Zero-LLM background poll for S26 Ultra, Tab S12 Ultra, and Galaxy Watch9 actions."""
        target_type = (
            device.device_type
            if device.device_type in {"samsung-s26-ultra", "samsung-tab-s12", "samsung-watch9"}
            else "samsung-s26-ultra"
        )
        pending_notifs, actions = _pop_mobile_pending_payload(device.device_id, target_type)
        return {
            "device_id": device.device_id,
            "device_type": target_type,
            "pending_notifications": pending_notifs,
            "queued_phone_actions": actions,
            "has_actions": bool(actions),
        }

    @app.post("/v1/bridges/mobile", response_model=S26UltraBridgeResponse)
    async def mobile_bridge_turn(
        req: S26UltraBridgeRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> S26UltraBridgeResponse:
        """Unified single-round-trip voice/text turn for S26 Ultra, Tab S12 Ultra & Galaxy Watch9."""
        target_type = (
            device.device_type
            if device.device_type in {"samsung-s26-ultra", "samsung-tab-s12", "samsung-watch9"}
            else "samsung-s26-ultra"
        )
        return await _run_mobile_bridge_turn(req, device, target_type)

    @app.get("/v1/voice/presets", dependencies=[Depends(require_admin_or_device)])
    async def list_voice_presets() -> dict[str, Any]:
        return {
            "active_preset": v_pipeline.default_preset_id,
            "favorites": list(FAVORITE_VOICE_PRESETS),
            "presets": [
                {
                    "preset_id": p.preset_id,
                    "label": p.label,
                    "accent": p.accent,
                    "voice_name": p.voice_name,
                    "description": p.description,
                    "is_favorite": p.preset_id in FAVORITE_VOICE_PRESETS,
                }
                for p in VOICE_PRESETS.values()
            ],
        }

    @app.post("/v1/voice/presets/toggle", dependencies=[Depends(require_admin_or_device)])
    async def toggle_favorite_voice() -> dict[str, Any]:
        """Toggle directly between favorite voices (Libby <-> Ava)."""
        next_id = (
            FAVORITE_VOICE_PRESETS[1]
            if v_pipeline.default_preset_id == FAVORITE_VOICE_PRESETS[0]
            else FAVORITE_VOICE_PRESETS[0]
        )
        preset = v_pipeline.set_default_preset(next_id)
        roxy_brain.memory.save_preference("voice_preset", preset.preset_id, category="voice")
        return {"active_preset": preset.preset_id, "label": preset.label}

    @app.post("/v1/voice/presets/select", dependencies=[Depends(require_admin_or_device)])
    async def select_voice_preset(req: VoicePresetSelectRequest) -> dict[str, Any]:
        try:
            preset = v_pipeline.set_default_preset(req.preset_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        roxy_brain.memory.save_preference("voice_preset", preset.preset_id, category="voice")
        return {"active_preset": preset.preset_id, "label": preset.label}

    @app.post("/v1/voice/speak")
    async def speak_text(
        req: VoiceSpeakRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> Response:
        try:
            _, mime_type = negotiate_audio_format(req.audio_format)
            audio_bytes, cached = await v_pipeline.synthesize_text(
                req.text,
                preset_id=req.preset_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return Response(
            content=audio_bytes,
            media_type=mime_type,
            headers={
                "X-Roxy-Voice-Preset": req.preset_id or v_pipeline.default_preset_id,
                "X-Roxy-Audio-Cached": str(cached).lower(),
            },
        )

    @app.post("/v1/voice/transcribe", response_model=VoiceTranscribeResponse)
    async def transcribe_audio(
        req: VoiceTranscribeRequest,
        device: Annotated[AuthenticatedDevice, Depends(require_device)],
    ) -> VoiceTranscribeResponse:
        try:
            raw_audio = base64.b64decode(req.audio_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Invalid base64 audio payload") from exc

        res = await v_transcriber.transcribe_audio(
            raw_audio,
            mime_type=req.mime_type,
            sample_rate=req.sample_rate,
        )
        return VoiceTranscribeResponse(
            text=res.text,
            provider=res.provider,
            latency_ms=res.latency_ms,
            filtered_as_silence=res.filtered_as_silence,
        )

    @app.websocket("/v1/ws")
    async def device_websocket(
        websocket: WebSocket,
        token: Annotated[str | None, Query()] = None,
    ) -> None:
        raw_token = token
        if not raw_token:
            auth_header = websocket.headers.get("authorization", "")
            if auth_header.lower().startswith("bearer "):
                raw_token = auth_header[7:].strip()

        device = registry_store.authenticate_token(raw_token or "")
        if device is None:
            await websocket.close(code=4401)
            return

        await connections.connect(device.device_id, websocket)
        active_audio_task: asyncio.Task[None] | None = None

        async def _stream_audio_for_reply(
            reply_text: str,
            turn_id: str,
            preset_id: str | None,
        ) -> None:
            interrupted = False
            try:
                async for event in v_pipeline.stream_sentences(
                    reply_text,
                    device_id=device.device_id,
                    turn_id=turn_id,
                    preset_id=preset_id,
                ):
                    await websocket.send_json(
                        {
                            "type": "audio_chunk",
                            "turn_id": turn_id,
                            "sentence_index": event.sentence_index,
                            "sentence_text": event.sentence_text,
                            "audio_base64": base64.b64encode(event.audio_bytes).decode("ascii"),
                            "mime_type": event.mime_type,
                            "preset_id": event.preset_id,
                            "cached": event.cached,
                        }
                    )
            except asyncio.CancelledError:
                interrupted = True
                raise
            finally:
                interrupted = interrupted or v_pipeline.barge_in.is_cancelled(turn_id)
                with suppress(Exception):
                    await websocket.send_json(
                        {"type": "audio_end", "turn_id": turn_id, "interrupted": interrupted}
                    )

        try:
            # Flush any queued offline proactive notifications immediately on connect
            for pending in registry_store.pop_pending_notifications(device.device_id):
                await websocket.send_json(
                    {"type": "proactive_push", "payload": pending.model_dump(mode="json")}
                )
            if device.device_type in {"google-android-tv", "samsung-s26-ultra", "samsung-tab-s12", "samsung-watch9", "windows-laptop"} and not device.device_id.endswith("-web"):
                await dispatch_device_actions_ws(device.device_type)

            while True:
                data = await websocket.receive_json()
                event_type = str(data.get("type", "turn_request"))

                if event_type == "ping":
                    await websocket.send_json({"type": "pong"})
                    continue

                if event_type == "device_report":
                    raw_apps = data.get("installed_apps")
                    if isinstance(raw_apps, list):
                        cleaned_apps: list[dict[str, str]] = []
                        for item in raw_apps[:100]:
                            if isinstance(item, dict):
                                lbl = str(item.get("label", "")).strip()
                                pkg = str(item.get("package", "")).strip()
                                if lbl and pkg:
                                    cleaned_apps.append({"label": lbl[:60], "package": pkg[:120]})
                        app.state.tv_installed_apps = cleaned_apps
                    await websocket.send_json({"type": "device_report_ack"})
                    continue

                if event_type in {"barge_in", "interrupt"}:
                    cancelled_id = v_pipeline.barge_in.interrupt(device.device_id)
                    if active_audio_task and not active_audio_task.done():
                        active_audio_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await active_audio_task
                    await websocket.send_json(
                        {"type": "barge_in_ack", "cancelled_turn_id": cancelled_id}
                    )
                    continue

                if event_type == "turn_request":
                    try:
                        req = GatewayMessageRequest.model_validate(data)
                        resp = await _execute_turn(device, req)
                        await websocket.send_json(
                            {"type": "turn_response", "payload": resp.model_dump(mode="json")}
                        )
                    except HTTPException as exc:
                        await websocket.send_json(
                            {"type": "error", "status_code": exc.status_code, "detail": exc.detail}
                        )
                    except Exception as exc:  # noqa: BLE001
                        await websocket.send_json(
                            {"type": "error", "status_code": 400, "detail": str(exc)}
                        )
                    continue

                if event_type == "voice_turn":
                    # Interrupt any prior speaking turn before starting a new voice turn
                    v_pipeline.barge_in.interrupt(device.device_id)
                    if active_audio_task and not active_audio_task.done():
                        active_audio_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await active_audio_task

                    utterance = str(data.get("text") or "").strip()
                    if not utterance and data.get("audio_base64"):
                        try:
                            raw_audio = base64.b64decode(
                                str(data["audio_base64"]), validate=True
                            )
                            trans = await v_transcriber.transcribe_audio(
                                raw_audio,
                                mime_type=str(data.get("mime_type", "audio/wav")),
                                sample_rate=int(data.get("sample_rate", 16_000)),
                            )
                        except (binascii.Error, ValueError) as exc:
                            await websocket.send_json(
                                {"type": "error", "status_code": 400, "detail": str(exc)}
                            )
                            continue
                        if trans.filtered_as_silence or not trans.text:
                            await websocket.send_json(
                                {"type": "silence_filtered", "provider": trans.provider}
                            )
                            continue
                        utterance = trans.text

                    if not utterance:
                        await websocket.send_json(
                            {
                                "type": "error",
                                "status_code": 400,
                                "detail": "voice_turn requires text or non-silent audio_base64",
                            }
                        )
                        continue

                    try:
                        req_data = dict(data)
                        req_data["text"] = utterance
                        req_data.setdefault("modality", "voice_transcript")
                        req = GatewayMessageRequest.model_validate(req_data)
                        resp = await _execute_turn(device, req)
                        await websocket.send_json(
                            {
                                "type": "turn_response",
                                "payload": resp.model_dump(mode="json"),
                                "transcript": utterance,
                            }
                        )
                        if not resp.deduplicated:
                            turn_id = f"vturn-{uuid4().hex[:8]}"
                            preset_id = data.get("preset_id")
                            active_audio_task = asyncio.create_task(
                                _stream_audio_for_reply(resp.reply_text, turn_id, preset_id)
                            )
                    except HTTPException as exc:
                        await websocket.send_json(
                            {"type": "error", "status_code": exc.status_code, "detail": exc.detail}
                        )
                    except Exception as exc:  # noqa: BLE001
                        await websocket.send_json(
                            {"type": "error", "status_code": 400, "detail": str(exc)}
                        )
                    continue

                await websocket.send_json(
                    {"type": "error", "status_code": 400, "detail": f"Unknown event '{event_type}'"}
                )
        except WebSocketDisconnect:
            if active_audio_task and not active_audio_task.done():
                active_audio_task.cancel()
            connections.disconnect(device.device_id, websocket)
        except Exception:  # noqa: BLE001
            if active_audio_task and not active_audio_task.done():
                active_audio_task.cancel()
            connections.disconnect(device.device_id, websocket)

    register_ui_routes(
        app,
        roxy_brain=roxy_brain,
        registry_store=registry_store,
        connections=connections,
        v_pipeline=v_pipeline,
        require_device=require_device,
    )

    return app


def run_server() -> None:
    """CLI entrypoint (`roxy-server`) to start the Gateway with Uvicorn."""
    settings = get_settings()
    app = create_app(settings=settings)
    uvicorn.run(
        app,
        host=settings.roxy_gateway_host,
        port=settings.roxy_gateway_port,
        log_level=settings.roxy_log_level.lower(),
    )


if __name__ == "__main__":
    run_server()
