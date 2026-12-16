"""FastAPI REST + WebSocket Gateway for ROXY."""

import asyncio
import hmac
import logging
import secrets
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
    WebSocket,
    WebSocketDisconnect,
    status,
)

from roxy import __version__
from roxy.brain.engine import RoxyBrain
from roxy.brain.router import RouteTier
from roxy.config import RoxySettings, get_settings
from roxy.gateway.arbitrator import DeviceContextArbitrator
from roxy.gateway.connections import ConnectionManager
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
)

logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: RoxySettings | None = None,
    brain: RoxyBrain | None = None,
    arbitrator: DeviceContextArbitrator | None = None,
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

    if cfg.roxy_gateway_admin_key is not None:
        admin_key = cfg.roxy_gateway_admin_key.get_secret_value().strip()
    else:
        admin_key = secrets.token_urlsafe(24)
        logger.warning(
            "ROXY_GATEWAY_ADMIN_KEY not set; generated ephemeral admin key for this process: %s",
            admin_key,
        )

    app = FastAPI(
        title="ROXY Central Device Gateway",
        version=__version__,
        description="Device-agnostic REST + WebSocket Hub for ROXY.",
    )
    app.state.settings = cfg
    app.state.brain = roxy_brain
    app.state.registry_store = registry_store
    app.state.arbitrator = ctx_arbitrator
    app.state.connections = connections
    app.state.admin_key = admin_key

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
        if ctx_arbitrator.should_deduplicate(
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
            )
            try:
                turn_result = await anyio.to_thread.run_sync(
                    lambda: roxy_brain.process_turn(payload.text, force_tier=forced_tier)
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
        try:
            # Flush any queued offline proactive notifications immediately on connect
            for pending in registry_store.pop_pending_notifications(device.device_id):
                await websocket.send_json(
                    {"type": "proactive_push", "payload": pending.model_dump(mode="json")}
                )

            while True:
                data = await websocket.receive_json()
                event_type = str(data.get("type", "turn_request"))

                if event_type == "ping":
                    await websocket.send_json({"type": "pong"})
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

                await websocket.send_json(
                    {"type": "error", "status_code": 400, "detail": f"Unknown event '{event_type}'"}
                )
        except WebSocketDisconnect:
            connections.disconnect(device.device_id, websocket)
        except Exception:  # noqa: BLE001
            connections.disconnect(device.device_id, websocket)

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
