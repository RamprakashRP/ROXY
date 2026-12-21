"""Module 17 & Post-Module 17 Audit tests: Samsung Galaxy Watch9 Wear OS Companion & Wrist Routing."""

import asyncio
from typing import Any

from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.gateway.arbitrator import default_priority_for


class Watch9FakeLLM:
    def __init__(self) -> None:
        self.calls = 0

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
        self.calls += 1
        return LLMResponse(
            text="Right away on your Watch, Sir.",
            model_name=model_name,
            latency_ms=4.0,
            usage=TokenUsage(10, 4, 14),
        )


def _settings() -> RoxySettings:
    return RoxySettings(
        _env_file=None,
        google_ai_studio_api_key="fake-key",
        roxy_fast_model="fast-model",
        roxy_reasoning_model="reasoning-model",
        roxy_memory_db_path=":memory:",
        roxy_gateway_admin_key="watch9-admin",
        roxy_tts_provider="mock",
        roxy_stt_provider="mock",
        roxy_scheduler_enabled=False,
        roxy_public_url="https://roxy.ramprakashraja.dev",
    )


def test_watch9_arbitration_priority_and_cross_device_actions() -> None:
    assert default_priority_for("samsung-watch9") > default_priority_for("samsung-s26-ultra")

    s = _settings()
    llm = Watch9FakeLLM()
    brain = RoxyBrain(settings=s, llm_client=llm)
    client = TestClient(create_app(settings=s, brain=brain))

    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "watch9-admin"},
        json={
            "device_id": "watch9-bridge",
            "device_name": "Samsung Galaxy Watch9",
            "device_type": "samsung-watch9",
            "room": "bedroom",
        },
    )
    assert reg.status_code == 201
    hdrs = {"Authorization": f"Bearer {reg.json()['bearer_token']}"}

    # Voice turn from Watch9 controls bedroom TV at 0 LLM cost
    tv_res = client.post(
        "/v1/bridges/mobile",
        headers=hdrs,
        json={"text": "turn off tv", "include_audio": False},
    )
    assert tv_res.status_code == 200
    assert tv_res.json()["route_tier"] == "local"
    assert llm.calls == 0
    tv_actions = brain.tasks.pop_queued_device_actions("google-android-tv")
    assert len(tv_actions) == 1
    assert tv_actions[0].payload["command"] == "off"

    # Voice/UI Bluetooth routing onto Watch9 at 0 LLM cost
    bt_hosts = client.get("/v1/ui/bluetooth", headers=hdrs).json()["hosts"]
    assert any(h["device_type"] == "samsung-watch9" for h in bt_hosts)

    bt_res = client.post(
        "/v1/ui/bluetooth/route",
        headers=hdrs,
        json={
            "action": "switch",
            "audio_device": "Galaxy Buds4 Pro",
            "host_device": "samsung-watch9",
            "from_device": "samsung-s26-ultra",
        },
    )
    assert bt_res.status_code == 200
    assert len(bt_res.json()["queued_actions"]) == 2

    poll = client.get("/v1/bridges/mobile/poll", headers=hdrs).json()
    assert poll["device_type"] == "samsung-watch9"
    assert poll["has_actions"] is True
    assert poll["queued_phone_actions"][0]["action_type"] == "bt_audio_connect"
    assert poll["queued_phone_actions"][0]["payload"]["audio_device"] == "Galaxy Buds4 Pro"

    # WebSocket live dispatch reaches samsung-watch9
    with client.websocket_connect("/v1/ws", headers=hdrs) as ws_watch:
        brain.tasks.queue_device_action(
            action_type="os_alarm",
            target_device_type="samsung-watch9",
            payload={"hour": 7, "minute": 0, "label": "Watch Wake", "skip_ui": True},
        )
        sent = asyncio.run(client.app.state.dispatch_device_actions_ws("samsung-watch9"))
        assert sent == 1
        frame = ws_watch.receive_json()
        assert frame["type"] == "device_action"
        assert frame["payload"]["action_type"] == "os_alarm"

    brain.memory.store.close()
