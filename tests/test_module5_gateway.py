"""Module 5 & Post-Module 5 Audit tests for FastAPI REST + WebSocket Device Gateway."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.gateway.arbitrator import DeviceContextArbitrator


class GatewayFakeLLM:
    """Fake LLM tracking invocation count for Gateway & deduplication tests."""

    def __init__(self) -> None:
        self.call_count = 0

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
        self.call_count += 1
        return LLMResponse(
            text="Gateway cloud reply, Sir.",
            model_name=model_name,
            latency_ms=12.0,
            usage=TokenUsage(input_tokens=60, output_tokens=15, total_tokens=75),
        )


def _setup_gateway(
    *,
    dedup_window_seconds: float = 2.0,
    clock_now: list[float] | None = None,
) -> tuple[TestClient, str, GatewayFakeLLM]:
    settings = RoxySettings(
        _env_file=None,  # type: ignore[call-arg]
        google_ai_studio_api_key="fake-key",
        roxy_fast_model="fast-model",
        roxy_reasoning_model="reasoning-model",
        roxy_memory_db_path=":memory:",
        roxy_gateway_admin_key="test-admin-secret",
        roxy_dedup_window_seconds=dedup_window_seconds,
    )
    fake_llm = GatewayFakeLLM()
    brain = RoxyBrain(settings=settings, llm_client=fake_llm)
    arbitrator = DeviceContextArbitrator(
        dedup_window_seconds=dedup_window_seconds,
        clock=(lambda: clock_now[0]) if clock_now is not None else None,
    )
    app = create_app(settings=settings, brain=brain, arbitrator=arbitrator)
    return TestClient(app), "test-admin-secret", fake_llm


def test_device_registration_auth_token_hashing_and_revocation() -> None:
    client, admin_key, _ = _setup_gateway()

    # Health is public
    assert client.get("/health").status_code == 200

    # Unauthenticated registration or chat must fail with 401
    assert (
        client.post(
            "/v1/devices/register",
            json={
                "device_id": "s26-ultra",
                "device_name": "Samsung S26 Ultra",
                "device_type": "samsung-s26-ultra",
            },
        ).status_code
        == 401
    )
    assert client.post("/v1/chat", json={"text": "hi"}).status_code == 401

    # Register device with admin key
    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": admin_key},
        json={
            "device_id": "s26-ultra",
            "device_name": "Samsung S26 Ultra",
            "device_type": "samsung-s26-ultra",
            "room": "bedroom",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    token = data["bearer_token"]
    assert token.startswith("roxy_dev_")
    assert data["device"]["priority"] == 90

    # Verify raw token is NOT stored in SQLite
    row = client.app.state.brain.memory.store._conn.execute(  # type: ignore[union-attr]
        "SELECT token_hash FROM registered_devices WHERE device_id = 's26-ultra'"
    ).fetchone()
    assert row is not None and row["token_hash"] != token

    # Authenticated chat works
    chat_res = client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"text": "hi"},
    )
    assert chat_res.status_code == 200
    assert chat_res.json()["route_tier"] == "local"

    # Revoking device immediately invalidates token
    del_res = client.delete(
        "/v1/devices/s26-ultra",
        headers={"X-Admin-Key": admin_key},
    )
    assert del_res.status_code == 200
    assert (
        client.post(
            "/v1/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={"text": "hi"},
        ).status_code
        == 401
    )


def test_same_room_bedroom_collision_deduplication() -> None:
    clock_now = [100.0]
    client, admin_key, fake_llm = _setup_gateway(dedup_window_seconds=2.0, clock_now=clock_now)

    t_glasses = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": admin_key},
        json={
            "device_id": "meta-glasses",
            "device_name": "Ray-Ban Meta",
            "device_type": "rayban-meta",
            "room": "bedroom",
        },
    ).json()["bearer_token"]

    t_echo = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": admin_key},
        json={
            "device_id": "echo-bedroom",
            "device_name": "Echo Dot",
            "device_type": "echo-dot",
            "room": "bedroom",
        },
    ).json()["bearer_token"]

    # Both devices hear the same cloud prompt within 0.5s in the bedroom
    r1 = client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_glasses}"},
        json={"text": "Explain why HTTPS matters"},
    ).json()
    assert r1["deduplicated"] is False
    assert fake_llm.call_count == 1

    clock_now[0] += 0.5
    r2 = client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_echo}"},
        json={"text": "Explain why HTTPS matters!"},
    ).json()
    assert r2["deduplicated"] is True
    assert r2["tokens_used"] == 0
    assert fake_llm.call_count == 1  # No duplicate LLM execution!

    # After the 2.0s window expires, the echo dot can legitimately ask again
    clock_now[0] += 3.0
    r3 = client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_echo}"},
        json={"text": "Tell me something cool about space"},
    ).json()
    assert r3["deduplicated"] is False
    assert fake_llm.call_count == 2


def test_websocket_chat_cross_device_routing_and_proactive_offline_queue() -> None:
    client, admin_key, _ = _setup_gateway()

    t_phone = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": admin_key},
        json={
            "device_id": "s26-1",
            "device_name": "S26 Ultra",
            "device_type": "samsung-s26-ultra",
            "room": "bedroom",
        },
    ).json()["bearer_token"]

    t_tv = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": admin_key},
        json={
            "device_id": "tv-1",
            "device_name": "Android TV",
            "device_type": "google-android-tv",
            "room": "bedroom",
        },
    ).json()["bearer_token"]

    # Push proactive notification while s26-1 is OFFLINE -> queued
    push_off = client.post(
        "/v1/notifications/push",
        headers={"X-Admin-Key": admin_key},
        json={
            "title": "Sleep Reminder",
            "message": "Time to wind down, Sir.",
            "target_device_id": "s26-1",
            "urgency": "normal",
        },
    )
    assert push_off.status_code == 200
    assert push_off.json()["queued_offline"] == ["s26-1"]

    # Connect s26-1 over WebSocket -> immediately flushes queued offline push!
    with client.websocket_connect(f"/v1/ws?token={t_phone}") as ws_phone:
        queued_event = ws_phone.receive_json()
        assert queued_event["type"] == "proactive_push"
        assert queued_event["payload"]["title"] == "Sleep Reminder"

        # Ping/pong heartbeat
        ws_phone.send_json({"type": "ping"})
        assert ws_phone.receive_json() == {"type": "pong"}

        # Connect tv-1 too and route a phone turn response to tv-1
        with client.websocket_connect(f"/v1/ws?token={t_tv}") as ws_tv:
            ws_phone.send_json(
                {
                    "type": "turn_request",
                    "text": "what time is it?",
                    "reply_target_device_id": "tv-1",
                }
            )
            phone_resp = ws_phone.receive_json()
            tv_resp = ws_tv.receive_json()
            assert phone_resp["type"] == "turn_response"
            assert phone_resp["payload"]["target_device_id"] == "tv-1"
            assert tv_resp["type"] == "turn_response"
            assert tv_resp["payload"]["target_device_id"] == "tv-1"

            # Live proactive push to online tv-1
            push_live = client.post(
                "/v1/notifications/push",
                headers={"X-Admin-Key": admin_key},
                json={
                    "title": "Morning Briefing",
                    "message": "Good morning, Sir.",
                    "target_device_id": "tv-1",
                },
            )
            assert push_live.json()["delivered_live"] == ["tv-1"]
            live_event = ws_tv.receive_json()
            assert live_event["type"] == "proactive_push"
            assert live_event["payload"]["title"] == "Morning Briefing"

        # Error resilience: blank message over WS returns error without dropping socket
        ws_phone.send_json({"type": "turn_request", "text": "..."})
        err_event = ws_phone.receive_json()
        assert err_event["type"] == "error"
        assert err_event["status_code"] == 400

        ws_phone.send_json({"type": "ping"})
        assert ws_phone.receive_json() == {"type": "pong"}


def test_websocket_rejects_invalid_token() -> None:
    client, _, _ = _setup_gateway()
    with pytest.raises(WebSocketDisconnect) as exc_info, client.websocket_connect("/v1/ws?token=bad-token"):
        pass
    assert exc_info.value.code == 4401
