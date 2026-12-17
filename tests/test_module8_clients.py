"""Module 8 & Post-Module 8 Audit tests for Device Clients, Android TV, and Bridges."""

import base64
import io
import math
import struct
import wave
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage, ToolCallSpec
from roxy.clients import android_tv as android_tv_mod
from roxy.clients.android_tv import (
    AndroidTVAdapter,
    CommandExecutionResult,
    build_wol_magic_packet,
    normalize_adb_target,
)
from roxy.clients.sdk import RoxyDeviceClient
from roxy.clients.windows_laptop import WindowsLaptopClient, safe_open_url
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.voice.pipeline import VoicePipeline
from roxy.voice.stt import MockSTTProvider, VoiceTranscriber
from roxy.voice.tts import MockTTSProvider
from roxy.voice.vad import VoiceActivityDetector


def _wav_bytes(amplitude: int = 4000, duration_ms: int = 250) -> bytes:
    buf = io.BytesIO()
    rate = 16_000
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = bytearray()
        for i in range(int(rate * duration_ms / 1000)):
            sample = int(amplitude * math.sin(2 * math.pi * 440 * i / rate)) if amplitude > 0 else 0
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class FakeBridgeLLM:
    def __init__(self, responses: list[LLMResponse] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[dict[str, Any]] = []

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
        self.calls.append({"model_name": model_name, "messages": list(messages)})
        if self.responses:
            return self.responses.pop(0)
        return LLMResponse(
            text="Right away, **Sir**.",
            model_name=model_name,
            latency_ms=10.0,
            usage=TokenUsage(50, 15, 65),
        )


def _setup_app(llm: FakeBridgeLLM | None = None) -> tuple[TestClient, RoxyBrain, str]:
    settings = RoxySettings(
        _env_file=None,  # type: ignore[call-arg]
        google_ai_studio_api_key="fake-key",
        roxy_fast_model="fast-model",
        roxy_reasoning_model="reasoning-model",
        roxy_memory_db_path=":memory:",
        roxy_gateway_admin_key="admin-secret",
        roxy_tts_provider="mock",
        roxy_stt_provider="mock",
    )
    brain = RoxyBrain(settings=settings, llm_client=llm or FakeBridgeLLM())
    transcriber = VoiceTranscriber(
        MockSTTProvider("Explain why water is wet"),
        vad=VoiceActivityDetector(rms_threshold=300.0, min_speech_ms=100),
    )
    v_pipe = VoicePipeline(MockTTSProvider(), default_preset_id="british_playful")
    app = create_app(settings=settings, brain=brain, voice_pipeline=v_pipe, transcriber=transcriber)
    return TestClient(app), brain, "admin-secret"


def _reg(client: TestClient, admin: str, dev_id: str, dev_type: str) -> str:
    res = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": admin},
        json={"device_id": dev_id, "device_name": dev_id, "device_type": dev_type, "room": "bedroom"},
    )
    assert res.status_code == 201
    return str(res.json()["bearer_token"])


def test_bridges_require_auth_and_echo_dot_alexa_contract() -> None:
    client, brain, admin = _setup_app()
    assert client.post("/v1/bridges/echo-dot", json={"utterance": "hi"}).status_code == 401
    assert client.post("/v1/bridges/rayban-meta", json={"text": "hi"}).status_code == 401
    assert client.post("/v1/bridges/s26-ultra", json={"text": "hi"}).status_code == 401

    t_echo = _reg(client, admin, "echo-1", "echo-dot")

    # Alexa LaunchRequest -> 0 LLM tokens, shouldEndSession False
    launch = client.post(
        "/v1/bridges/echo-dot",
        headers={"Authorization": f"Bearer {t_echo}"},
        json={"request": {"type": "LaunchRequest"}},
    )
    assert launch.status_code == 200
    assert launch.json()["version"] == "1.0"
    assert launch.json()["response"]["shouldEndSession"] is False

    # Alexa IntentRequest -> strips markdown, returns PlainText
    intent = client.post(
        "/v1/bridges/echo-dot",
        headers={"Authorization": f"Bearer {t_echo}"},
        json={
            "request": {
                "type": "IntentRequest",
                "intent": {"name": "RoxyIntent", "slots": {"query": {"value": "Tell me a fact"}}},
            }
        },
    )
    assert intent.status_code == 200
    speech_out = intent.json()["response"]["outputSpeech"]["text"]
    assert "**" not in speech_out
    assert intent.json()["roxy_meta"]["route_tier"] == "fast"

    # Alexa StopIntent -> ends session cleanly
    stop = client.post(
        "/v1/bridges/echo-dot",
        headers={"Authorization": f"Bearer {t_echo}"},
        json={"request": {"type": "IntentRequest", "intent": {"name": "AMAZON.StopIntent"}}},
    )
    assert stop.json()["response"]["shouldEndSession"] is True
    brain.memory.store.close()


def test_rayban_meta_bridge_audio_vad_and_bedroom_dedup() -> None:
    client, brain, admin = _setup_app()
    t_meta = _reg(client, admin, "meta-1", "rayban-meta")
    t_echo = _reg(client, admin, "echo-1", "echo-dot")

    # Silent audio -> filtered before STT/LLM
    silent_b64 = base64.b64encode(_wav_bytes(amplitude=0)).decode("ascii")
    sil = client.post(
        "/v1/bridges/rayban-meta",
        headers={"Authorization": f"Bearer {t_meta}"},
        json={"audio_base64": silent_b64, "include_audio": True},
    )
    assert sil.status_code == 200
    assert sil.json()["silence_filtered"] is True
    assert sil.json()["audio_base64"] is None

    # Spoken audio -> STT -> Brain -> returns MP3 audio_base64 in favorite voice
    speech_b64 = base64.b64encode(_wav_bytes(amplitude=4000)).decode("ascii")
    ok = client.post(
        "/v1/bridges/rayban-meta",
        headers={"Authorization": f"Bearer {t_meta}"},
        json={"audio_base64": speech_b64, "include_audio": True},
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["silence_filtered"] is False
    assert data["preset_id"] == "british_playful"
    assert data["audio_base64"] is not None
    decoded_audio = base64.b64decode(data["audio_base64"])
    assert b"MOCKAUDIO:british_playful" in decoded_audio

    # Same utterance heard by Echo Dot in bedroom right after -> deduplicated!
    echo_dup = client.post(
        "/v1/bridges/echo-dot",
        headers={"Authorization": f"Bearer {t_echo}"},
        json={"utterance": "Explain why water is wet"},
    )
    assert echo_dup.status_code == 200
    assert echo_dup.json()["roxy_meta"]["deduplicated"] is True
    brain.memory.store.close()


def test_s26_ultra_bridge_returns_notifications_and_confirmed_phone_calls() -> None:
    llm = FakeBridgeLLM(
        [
            LLMResponse(
                text="",
                tool_calls=[ToolCallSpec(name="place_phone_call", arguments={"contact": "Papa"})],
                model_name="fast-model",
            ),
            LLMResponse(text="Dialing Sheerin Suresh Babu now, Sir.", model_name="fast-model"),
        ]
    )
    client, brain, admin = _setup_app(llm=llm)
    brain.personal.add_person("Sheerin Suresh Babu", relationship="girlfriend", nickname="Papa")
    t_s26 = _reg(client, admin, "s26-1", "samsung-s26-ultra")

    # Queue offline notification
    client.post(
        "/v1/notifications/push",
        headers={"X-Admin-Key": admin},
        json={"title": "Reminder", "message": "Drink water", "target_device_id": "s26-1"},
    )

    # Turn 1: Ask to call Papa -> Tier 2 pending confirmation + flushes notification
    r1 = client.post(
        "/v1/bridges/s26-ultra",
        headers={"Authorization": f"Bearer {t_s26}"},
        json={"text": "Call Papa"},
    ).json()
    assert r1["pending_confirmation"] is not None
    assert len(r1["pending_notifications"]) == 1
    assert r1["queued_phone_actions"] == []

    # Turn 2: Confirm -> queued_phone_actions returned immediately to phone!
    r2 = client.post(
        "/v1/bridges/s26-ultra",
        headers={"Authorization": f"Bearer {t_s26}"},
        json={"text": "Yes"},
    ).json()
    assert r2["pending_confirmation"] is None
    assert len(r2["queued_phone_actions"]) == 1
    assert r2["queued_phone_actions"][0]["payload"]["contact_name"] == "Sheerin Suresh Babu"
    brain.memory.store.close()


def test_android_tv_adapter_adb_allowlist_and_windows_laptop_sdk() -> None:
    class MockRunner:
        def __init__(self) -> None:
            self.ran: list[list[str]] = []

        def run(self, args: list[str]) -> CommandExecutionResult:
            self.ran.append(args)
            return CommandExecutionResult(command=args, returncode=0, stdout="ok", stderr="")

    client, brain, admin = _setup_app()
    t_tv = _reg(client, admin, "tv-1", "google-android-tv")
    t_laptop = _reg(client, admin, "laptop-1", "windows-laptop")

    # Bridge TestClient with httpx.ASGITransport for RoxyDeviceClient SDK test
    transport = httpx.ASGITransport(app=client.app)  # type: ignore[arg-type]

    class _SyncBridgeTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            resp = client.request(
                request.method,
                str(request.url.raw_path.decode()),
                headers=dict(request.headers),
                content=request.content,
            )
            return httpx.Response(resp.status_code, headers=resp.headers, content=resp.content)

    del transport  # unused async transport placeholder
    sync_transport = _SyncBridgeTransport()

    laptop_sdk = RoxyDeviceClient(
        base_url="http://roxy.local",
        bearer_token=t_laptop,
        device_id="laptop-1",
        device_type="windows-laptop",
        transport=sync_transport,
    )
    laptop = WindowsLaptopClient(laptop_sdk)
    assert laptop.get_machine_status().hostname

    # Laptop asks ROXY to turn off TV (Tier 0 -> queues google-android-tv action)
    res = laptop.ask("turn off the tv", speak_reply=True)
    assert res["route_tier"] == "local"
    assert res["audio_bytes_len"] > 0

    # Android TV adapter polls Gateway via SDK and runs allowlisted ADB keyevent
    tv_sdk = RoxyDeviceClient(
        base_url="http://roxy.local",
        bearer_token=t_tv,
        device_id="tv-1",
        device_type="google-android-tv",
        transport=sync_transport,
    )
    runner = MockRunner()
    tv = AndroidTVAdapter(adb_target="192.168.1.99:5555", runner=runner)
    executed = tv.poll_and_execute(tv_sdk)
    assert len(executed) == 1
    assert executed[0]["ok"] is True
    assert runner.ran[0] == [
        "adb", "-s", "192.168.1.99:5555", "shell", "input", "keyevent", "223"
    ]

    # Reject invalid TV command and unsafe URLs
    with pytest.raises(ValueError):
        tv.build_adb_command("rm -rf /")
    with pytest.raises(ValueError):
        safe_open_url("file:///C:/Windows/System32/calc.exe")
    brain.memory.store.close()


def test_android_tv_auto_reconnect_wol_and_tier0_navigation(monkeypatch: pytest.MonkeyPatch) -> None:
    # Target normalization and Wake-on-LAN validation
    assert normalize_adb_target("192.168.1.50") == "192.168.1.50:5555"
    assert normalize_adb_target("192.168.1.50:5556") == "192.168.1.50:5556"
    with pytest.raises(ValueError):
        normalize_adb_target("   ")

    wol_packet = build_wol_magic_packet("AA:BB:CC:DD:EE:FF")
    assert len(wol_packet) == 102
    assert wol_packet[:6] == b"\xff" * 6
    assert wol_packet[6:12] == bytes.fromhex("aabbccddeeff")
    with pytest.raises(ValueError):
        build_wol_magic_packet("not-a-mac")

    # Auto-reconnect on initial ADB failure + Wake-on-LAN on "on"
    wol_calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        android_tv_mod,
        "send_wol_packet",
        lambda mac, broadcast_ip="255.255.255.255", port=9: (wol_calls.append((mac, broadcast_ip)) or True),
    )

    class ReconnectRunner:
        def __init__(self) -> None:
            self.ran: list[list[str]] = []

        def run(self, args: list[str]) -> CommandExecutionResult:
            self.ran.append(args)
            if args[:2] == ["adb", "connect"]:
                return CommandExecutionResult(command=args, returncode=0, stdout="connected", stderr="")
            if len(self.ran) == 1:
                return CommandExecutionResult(command=args, returncode=1, stdout="", stderr="device not found")
            return CommandExecutionResult(command=args, returncode=0, stdout="ok", stderr="")

    runner = ReconnectRunner()
    tv = AndroidTVAdapter(
        adb_target="192.168.1.77",
        runner=runner,
        tv_mac="AA:BB:CC:DD:EE:FF",
    )
    res = tv.execute_tv_command("on")
    assert res.returncode == 0
    assert wol_calls == [("AA:BB:CC:DD:EE:FF", "255.255.255.255")]
    assert runner.ran == [
        ["adb", "-s", "192.168.1.77:5555", "shell", "input", "keyevent", "224"],
        ["adb", "connect", "192.168.1.77:5555"],
        ["adb", "-s", "192.168.1.77:5555", "shell", "input", "keyevent", "224"],
    ]

    # Tier 0 home / back / play_pause support matches UI buttons
    client, brain, admin = _setup_app()
    t_tv = _reg(client, admin, "tv-nav", "google-android-tv")
    t_phone = _reg(client, admin, "s26-nav", "samsung-s26-ultra")

    for phrase in ("go home on tv", "tv back", "play pause the tv"):
        chat_res = client.post(
            "/v1/chat",
            headers={"Authorization": f"Bearer {t_phone}"},
            json={"text": phrase, "device_id": "s26-nav", "device_type": "samsung-s26-ultra", "room": "bedroom"},
        )
        assert chat_res.status_code == 200
        assert chat_res.json()["route_tier"] == "local"

    popped = client.get(
        "/v1/devices/google-android-tv/actions",
        headers={"Authorization": f"Bearer {t_tv}"},
    )
    assert popped.status_code == 200
    assert [a["payload"]["command"] for a in popped.json()] == ["home", "back", "play_pause"]

    # CLI entrypoint smoke test (--dry-run --once)
    class FakeCliClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        def pop_device_actions(self, target_device_type: str | None = None) -> list[dict[str, Any]]:
            assert target_device_type == "google-android-tv"
            return [{"action_id": "a1", "payload": {"command": "mute"}}]

    monkeypatch.setattr(android_tv_mod, "RoxyDeviceClient", FakeCliClient)
    exit_code = android_tv_mod.main(
        ["--url", "https://roxy.ramprakashraja.dev", "--token", "tok", "--tv-ip", "192.168.1.77", "--connect-now", "--once", "--dry-run"]
    )
    assert exit_code == 0
    brain.memory.store.close()


def test_websocket_tv_action_instant_dispatch_and_reconnect_flush() -> None:
    client, brain, admin = _setup_app()
    t_tv = _reg(client, admin, "streamer-4k", "google-android-tv")
    t_phone = _reg(client, admin, "s26-ws", "samsung-s26-ultra")

    # 1. Queue an action while TV is offline -> delivered immediately when TV opens WebSocket
    pre_res = client.post(
        "/v1/ui/tv",
        headers={"Authorization": f"Bearer {t_phone}"},
        json={"command": "mute", "room": "bedroom"},
    )
    assert pre_res.status_code == 200

    with client.websocket_connect(f"/v1/ws?token={t_tv}") as tv_ws:
        offline_msg = tv_ws.receive_json()
        assert offline_msg["type"] == "device_action"
        assert offline_msg["payload"]["payload"]["command"] == "mute"

        # 2. Live UI button press pushes over WebSocket instantaneously
        live_ui = client.post(
            "/v1/ui/tv",
            headers={"Authorization": f"Bearer {t_phone}"},
            json={"command": "volume_up", "room": "bedroom"},
        )
        assert live_ui.status_code == 200
        live_msg = tv_ws.receive_json()
        assert live_msg["type"] == "device_action"
        assert live_msg["payload"]["payload"]["command"] == "volume_up"

        # 3. Voice/chat TV command ("pause the tv") pushes over WebSocket instantaneously
        chat_tv = client.post(
            "/v1/chat",
            headers={"Authorization": f"Bearer {t_phone}"},
            json={"text": "pause the tv", "device_id": "s26-ws", "device_type": "samsung-s26-ultra", "room": "bedroom"},
        )
        assert chat_tv.status_code == 200
        chat_msg = tv_ws.receive_json()
        assert chat_msg["type"] == "device_action"
        assert chat_msg["payload"]["payload"]["command"] == "pause"

        # Queue is already marked dispatched so HTTP poll returns empty (no duplicate execution!)
        rem = client.get(
            "/v1/devices/google-android-tv/actions",
            headers={"Authorization": f"Bearer {t_tv}"},
        )
        assert rem.status_code == 200
        assert rem.json() == []

    brain.memory.store.close()


def test_tv_remote_navigation_settings_open_app_and_play_media() -> None:
    client, brain, admin = _setup_app()
    t_tv = _reg(client, admin, "streamer-4k", "google-android-tv")
    t_phone = _reg(client, admin, "s26-remote", "samsung-s26-ultra")

    # 1. UI endpoints: mute_toggle, settings, D-pad, open_app, play_media + validation checks
    assert client.post(
        "/v1/ui/tv",
        headers={"Authorization": f"Bearer {t_phone}"},
        json={"command": "open_app"},
    ).status_code == 400
    assert client.post(
        "/v1/ui/tv",
        headers={"Authorization": f"Bearer {t_phone}"},
        json={"command": "play_media"},
    ).status_code == 400

    for body in (
        {"command": "mute_toggle"},
        {"command": "settings"},
        {"command": "up"},
        {"command": "select"},
        {"command": "open_app", "app": "YouTube"},
        {"command": "play_media", "app": "Spotify", "query": "Blinding Lights"},
    ):
        res = client.post(
            "/v1/ui/tv",
            headers={"Authorization": f"Bearer {t_phone}"},
            json=body,
        )
        assert res.status_code == 200

    # 2. Tier 0 natural language commands: open app, open settings, play media
    for phrase in (
        "open netflix on tv",
        "open tv settings",
        "play Stranger Things on netflix on tv",
        "press ok on tv",
    ):
        chat_res = client.post(
            "/v1/chat",
            headers={"Authorization": f"Bearer {t_phone}"},
            json={"text": phrase, "device_id": "s26-remote", "device_type": "samsung-s26-ultra", "room": "bedroom"},
        )
        assert chat_res.status_code == 200
        assert chat_res.json()["route_tier"] == "local"

    actions = client.get(
        "/v1/devices/google-android-tv/actions",
        headers={"Authorization": f"Bearer {t_tv}"},
    ).json()
    assert [a["payload"]["command"] for a in actions] == [
        "mute_toggle",
        "settings",
        "up",
        "select",
        "open_app",
        "play_media",
        "open_app",
        "settings",
        "play_media",
        "select",
    ]
    assert actions[4]["payload"]["app"] == "YouTube"
    assert actions[5]["payload"]["app"] == "Spotify"
    assert actions[5]["payload"]["query"] == "Blinding Lights"
    assert actions[6]["payload"]["app"] == "netflix"
    assert actions[8]["payload"]["app"] == "netflix"
    assert actions[8]["payload"]["query"] == "Stranger Things"

    # 3. TV device_report syncs installed apps into UI bootstrap + /ui/ sets no-cache
    ui_res = client.get("/ui/")
    assert ui_res.status_code == 200
    assert ui_res.headers.get("cache-control") == "no-cache"

    with client.websocket_connect(f"/v1/ws?token={t_tv}") as tv_ws:
        tv_ws.send_json(
            {
                "type": "device_report",
                "installed_apps": [
                    {"label": "YouTube", "package": "com.google.android.youtube.tv"},
                    {"label": "Cloudstream", "package": "com.lagradost.cloudstream3"},
                ],
            }
        )
        ack = tv_ws.receive_json()
        assert ack["type"] == "device_report_ack"

    boot = client.get("/v1/ui/bootstrap", headers={"Authorization": f"Bearer {t_phone}"})
    assert boot.status_code == 200
    assert len(boot.json()["tv_installed_apps"]) == 2
    assert boot.json()["tv_installed_apps"][1]["label"] == "Cloudstream"

    brain.memory.store.close()
