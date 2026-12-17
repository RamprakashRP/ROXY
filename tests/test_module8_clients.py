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
from roxy.clients.android_tv import AndroidTVAdapter, CommandExecutionResult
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


def test_android_tv_bridge_cli_runner_and_target_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    from roxy.clients import android_tv

    assert android_tv.normalize_adb_target("192.168.1.50") == "192.168.1.50:5555"
    assert android_tv.normalize_adb_target("192.168.1.50:5556") == "192.168.1.50:5556"
    with pytest.raises(ValueError):
        android_tv.normalize_adb_target("   ")

    calls: list[dict[str, Any]] = []

    def fake_loop(
        client: RoxyDeviceClient,
        adapter: AndroidTVAdapter,
        *,
        interval_seconds: float = 2.5,
        once: bool = False,
    ) -> list[dict[str, Any]]:
        calls.append(
            {
                "base_url": client.base_url,
                "token": client.bearer_token,
                "device_type": client.device_type,
                "adb_target": adapter.adb_target,
                "dry_run": adapter.dry_run,
                "interval": interval_seconds,
                "once": once,
            }
        )
        return []

    monkeypatch.setattr(android_tv, "run_tv_bridge_loop", fake_loop)
    rc = android_tv.main(
        [
            "--gateway-url",
            "https://roxy.ramprakashraja.dev",
            "--token",
            "tv-secret-token",
            "--tv-ip",
            "192.168.1.77",
            "--once",
            "--dry-run",
        ]
    )
    assert rc == 0
    assert calls == [
        {
            "base_url": "https://roxy.ramprakashraja.dev",
            "token": "tv-secret-token",
            "device_type": "google-android-tv",
            "adb_target": "192.168.1.77:5555",
            "dry_run": True,
            "interval": 2.5,
            "once": True,
        }
    ]

    with pytest.raises(SystemExit):
        android_tv.main(["--once"])
