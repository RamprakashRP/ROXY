"""Module 15 & Post-Module 15 Audit tests: Mobile System Assistant, Wake-Word Bridge, and OS Actions."""

import base64
import io
import wave
from typing import Any

from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.config import RoxySettings
from roxy.gateway.app import create_app


class Module15FakeLLM:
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
            text="Right away, Sir.",
            model_name=model_name,
            latency_ms=4.0,
            usage=TokenUsage(12, 4, 16),
        )


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": ":memory:",
        "roxy_gateway_admin_key": "mod15-admin",
        "roxy_tts_provider": "mock",
        "roxy_stt_provider": "mock",
        "roxy_scheduler_enabled": False,
        "roxy_public_url": "https://roxy.ramprakashraja.dev",
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def _silent_wav_b64() -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 1600)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_tier0_mobile_os_open_app_and_native_alarm_zero_llm() -> None:
    s = _settings()
    llm = Module15FakeLLM()
    brain = RoxyBrain(settings=s, llm_client=llm)

    turn_app = brain.process_turn("open Spotify on my phone")
    assert turn_app.route.tier.value == "local"
    assert llm.calls == 0
    assert "Samsung S26 Ultra" in turn_app.reply_text
    phone_actions = brain.tasks.pop_queued_device_actions("samsung-s26-ultra")
    assert len(phone_actions) == 1
    assert phone_actions[0].action_type == "os_open_app"
    assert phone_actions[0].payload["app"] == "Spotify"

    turn_tab_alarm = brain.process_turn("set a tablet alarm for 7:30 am called Gym")
    assert turn_tab_alarm.route.tier.value == "local"
    assert llm.calls == 0
    assert "07:30" in turn_tab_alarm.reply_text
    assert "Galaxy Tab S12 Ultra" in turn_tab_alarm.reply_text
    tab_actions = brain.tasks.pop_queued_device_actions("samsung-tab-s12")
    assert len(tab_actions) == 1
    assert tab_actions[0].action_type == "os_alarm"
    assert tab_actions[0].payload == {"hour": 7, "minute": 30, "label": "Gym", "skip_ui": True}

    brain.memory.store.close()


def test_unified_mobile_bridge_endpoints_and_tablet_ws_dispatch() -> None:
    s = _settings()
    llm = Module15FakeLLM()
    brain = RoxyBrain(settings=s, llm_client=llm)
    client = TestClient(create_app(settings=s, brain=brain))

    reg_tab = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "mod15-admin"},
        json={
            "device_id": "tab-s12-ultra-bridge",
            "device_name": "Galaxy Tab S12 Ultra Bridge",
            "device_type": "samsung-tab-s12",
            "room": "bedroom",
        },
    )
    assert reg_tab.status_code == 201
    tab_hdrs = {"Authorization": f"Bearer {reg_tab.json()['bearer_token']}"}

    # Silent WAV audio is VAD-filtered cleanly with zero LLM cost
    vad_res = client.post(
        "/v1/bridges/mobile",
        headers=tab_hdrs,
        json={"audio_base64": _silent_wav_b64(), "include_audio": True},
    )
    assert vad_res.status_code == 200
    assert vad_res.json()["silence_filtered"] is True
    assert llm.calls == 0

    # Text/voice assist turn requesting native OS alarm returns speakable TTS audio + queued OS action
    turn_res = client.post(
        "/v1/bridges/mobile",
        headers=tab_hdrs,
        json={"text": "open YouTube on my tablet", "include_audio": True},
    )
    assert turn_res.status_code == 200
    body = turn_res.json()
    assert body["route_tier"] == "local"
    assert body["audio_base64"]
    assert len(body["queued_phone_actions"]) == 1
    assert body["queued_phone_actions"][0]["action_type"] == "os_open_app"
    assert body["queued_phone_actions"][0]["payload"]["app"] == "YouTube"
    assert llm.calls == 0

    # Background mobile poll does NOT reset inactivity watchdog
    poll_res = client.get("/v1/bridges/mobile/poll", headers=tab_hdrs)
    assert poll_res.status_code == 200
    assert poll_res.json()["device_type"] == "samsung-tab-s12"
    assert poll_res.json()["has_actions"] is False

    # Unpaired tablet WebSocket receives device_action cleanly when connected
    with client.websocket_connect("/v1/ws", headers=tab_hdrs) as ws_tab:
        brain.tasks.queue_device_action(
            action_type="os_alarm",
            target_device_type="samsung-tab-s12",
            payload={"hour": 8, "minute": 15, "label": "Class", "skip_ui": True},
        )
        import asyncio
        sent = asyncio.run(client.app.state.dispatch_device_actions_ws("samsung-tab-s12"))
        assert sent == 1
        frame = ws_tab.receive_json()
        assert frame["type"] == "device_action"
        assert frame["payload"]["action_type"] == "os_alarm"
        assert frame["payload"]["payload"]["label"] == "Class"

    brain.memory.store.close()


def test_mobile_os_action_validation_rejects_invalid_inputs() -> None:
    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=Module15FakeLLM())

    bad_alarm = brain.registry.invoke(
        "mobile_os_action",
        {"action": "set_alarm", "hour": 29, "minute": 0},
        brain.context,
    )
    assert bad_alarm.status == "error"

    bad_app = brain.registry.invoke(
        "mobile_os_action",
        {"action": "open_app", "app": "   "},
        brain.context,
    )
    assert bad_app.status == "error"

    brain.memory.store.close()


def test_tier0_phone_volume_brightness_flashlight_dnd_and_media() -> None:
    s = _settings()
    llm = Module15FakeLLM()
    brain = RoxyBrain(settings=s, llm_client=llm)

    t1 = brain.process_turn("reduce volume")
    assert t1.route.tier.value == "local"
    assert llm.calls == 0

    t2 = brain.process_turn("set volume to 35%")
    assert t2.route.tier.value == "local"

    t3 = brain.process_turn("turn on flashlight")
    assert t3.route.tier.value == "local"

    t4 = brain.process_turn("dim the screen")
    assert t4.route.tier.value == "local"

    t5 = brain.process_turn("turn on do not disturb")
    assert t5.route.tier.value == "local"

    t6 = brain.process_turn("pause music")
    assert t6.route.tier.value == "local"
    assert llm.calls == 0

    actions = brain.tasks.pop_queued_device_actions("samsung-s26-ultra")
    assert [(a.action_type, a.payload["command"]) for a in actions] == [
        ("os_volume", "volume_down"),
        ("os_volume", "volume_set"),
        ("os_hardware", "flashlight_on"),
        ("os_hardware", "brightness_down"),
        ("os_hardware", "dnd_on"),
        ("os_hardware", "media_pause"),
    ]
    assert actions[1].payload["level"] == 35

    # Conversational wake/polite phrasing + cross-device TV control from phone
    t_polite = brain.process_turn("Hey Roxy, could you reduce the volume please?")
    assert t_polite.route.tier.value == "local"
    assert llm.calls == 0

    t_tv = brain.process_turn("Hey Roxy, lower the tv volume")
    assert t_tv.route.tier.value == "local"
    assert llm.calls == 0
    tv_actions = brain.tasks.pop_queued_device_actions("google-android-tv")
    assert len(tv_actions) == 1
    assert tv_actions[0].payload["command"] == "volume_down"

    # HybridRouter must keep tools attached for natural phone/hardware/TV phrasings
    assert brain.router.needs_tools("can you make my screen dimmer and open spotify")
    assert brain.router.needs_tools("please pause what is playing on my tv")
    assert brain.router.needs_tools("switch wake word listening on")

    # Side-button / voice toggles for "Hey ROXY" wake word at 0 LLM cost
    w_on = brain.process_turn("turn on hey roxy")
    assert w_on.route.tier.value == "local"
    assert llm.calls == 0

    w_off = brain.process_turn("Hey Roxy, turn off hey roxy please")
    assert w_off.route.tier.value == "local"
    assert llm.calls == 0

    wake_actions = brain.tasks.pop_queued_device_actions("samsung-s26-ultra")
    assert [(a.action_type, a.payload.get("enabled")) for a in wake_actions[-2:]] == [
        ("os_wake_word", True),
        ("os_wake_word", False),
    ]

    brain.memory.store.close()


def test_bluetooth_audio_routing_tier0_and_manual_ui_api() -> None:
    s = _settings()
    llm = Module15FakeLLM()
    brain = RoxyBrain(settings=s, llm_client=llm)

    # Zero-token voice commands for connect, switch, and disconnect
    c1 = brain.process_turn("connect XM5 to my phone")
    assert c1.route.tier.value == "local"
    assert llm.calls == 0
    assert "Sony WH-1000XM5" in c1.reply_text

    s1 = brain.process_turn("switch pixel buds from laptop to tablet")
    assert s1.route.tier.value == "local"
    assert llm.calls == 0

    d1 = brain.process_turn("disconnect bluetooth on my phone")
    assert d1.route.tier.value == "local"
    assert llm.calls == 0

    phone_q = brain.tasks.pop_queued_device_actions("samsung-s26-ultra")
    tab_q = brain.tasks.pop_queued_device_actions("samsung-tab-s12")
    lap_q = brain.tasks.pop_queued_device_actions("windows-laptop")
    assert [(a.action_type, a.payload["audio_device"]) for a in phone_q] == [
        ("bt_audio_connect", "Sony WH-1000XM5"),
        ("bt_audio_disconnect", None),
    ]
    assert [(a.action_type, a.payload["audio_device"]) for a in tab_q] == [
        ("bt_audio_connect", "Pixel Buds Pro 2"),
    ]
    assert [(a.action_type, a.payload["audio_device"]) for a in lap_q] == [
        ("bt_audio_disconnect", "Pixel Buds Pro 2"),
    ]

    # Gateway manual Bluetooth UI routes + paired inventory storage (0 LLM calls)
    client = TestClient(create_app(settings=s, brain=brain))
    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "mod15-admin"},
        json={
            "device_id": "s26-bt-1",
            "device_name": "S26 Ultra",
            "device_type": "samsung-s26-ultra",
            "room": "bedroom",
        },
    )
    assert reg.status_code == 201
    hdrs = {"Authorization": f"Bearer {reg.json()['bearer_token']}"}

    inv_res = client.post(
        "/v1/devices/bluetooth/inventory",
        headers=hdrs,
        json={"bonded": [{"name": "Galaxy Buds4 Pro", "address": "AA:BB:CC:DD:EE:01", "connected": True}]},
    )
    assert inv_res.status_code == 200

    status_res = client.get("/v1/ui/bluetooth", headers=hdrs)
    assert status_res.status_code == 200
    assert status_res.json()["inventory"]["samsung-s26-ultra"]["bonded"][0]["name"] == "Galaxy Buds4 Pro"

    route_res = client.post(
        "/v1/ui/bluetooth/route",
        headers=hdrs,
        json={
            "action": "switch",
            "audio_device": "Galaxy Buds4 Pro",
            "host_device": "samsung-s26-ultra",
            "from_device": "windows-laptop",
        },
    )
    assert route_res.status_code == 200
    assert route_res.json()["queued"] is True
    assert len(route_res.json()["queued_actions"]) == 2
    assert llm.calls == 0

    brain.memory.store.close()
