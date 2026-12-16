"""Module 6 & Post-Module 6 Audit tests for VAD, STT, TTS, streaming, and barge-in."""

import asyncio
import base64
import io
import math
import struct
import wave
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.voice.pipeline import (
    BargeInController,
    VoicePipeline,
    clean_for_speech,
    split_speakable_sentences,
)
from roxy.voice.stt import MockSTTProvider, VoiceTranscriber
from roxy.voice.tts import (
    VOICE_PRESETS,
    MockTTSProvider,
    TTSAudioCache,
    get_voice_preset,
    negotiate_audio_format,
)
from roxy.voice.vad import VoiceActivityDetector


def _make_wav_bytes(*, amplitude: int, duration_ms: int = 300, sample_rate: int = 16_000, channels: int = 1) -> bytes:
    total_samples = int(sample_rate * (duration_ms / 1000.0))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(total_samples):
            sample = int(amplitude * math.sin(2 * math.pi * 440 * i / sample_rate)) if amplitude > 0 else 0
            for _ in range(channels):
                frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class VoiceTestFakeLLM:
    def __init__(self, reply: str = "First sentence for you, Sir. Second sentence right behind it.") -> None:
        self.reply = reply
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
            text=self.reply,
            model_name=model_name,
            latency_ms=10.0,
            usage=TokenUsage(50, 20, 70),
        )


def test_vad_filters_silence_and_invalid_audio_before_stt() -> None:
    vad = VoiceActivityDetector(rms_threshold=300.0, min_speech_ms=120)
    stt = MockSTTProvider("Hello Roxy")
    transcriber = VoiceTranscriber(stt, vad=vad)

    # Empty, silent WAV, low-noise WAV, and corrupt WAV must NOT call STT
    for bad_wav in [
        b"",
        _make_wav_bytes(amplitude=0, duration_ms=300),
        _make_wav_bytes(amplitude=50, duration_ms=300),
        b"not-a-wav-file",
    ]:
        res = asyncio.run(transcriber.transcribe_audio(bad_wav, mime_type="audio/wav"))
        assert res.filtered_as_silence is True
        assert res.text == ""
    assert len(stt.calls) == 0

    # Loud speech-like WAV (including stereo) passes VAD and invokes STT
    stereo_speech = _make_wav_bytes(amplitude=4000, duration_ms=300, channels=2)
    ok_res = asyncio.run(transcriber.transcribe_audio(stereo_speech, mime_type="audio/wav"))
    assert ok_res.filtered_as_silence is False
    assert ok_res.text == "Hello Roxy"
    assert len(stt.calls) == 1


def test_clean_for_speech_and_sentence_chunking() -> None:
    raw = "**Hello**, `Sir`! Look at [this plan](https://example.com).\n```python\nprint(1)\n```\n• Ready when you are?"
    cleaned = clean_for_speech(raw)
    assert "**" not in cleaned
    assert "`" not in cleaned
    assert "https://example.com" not in cleaned
    assert "this plan" in cleaned

    chunks = split_speakable_sentences(
        "I checked that for you, Sir. Everything in your bedroom is ready! Would you like music next?"
    )
    assert len(chunks) == 3


def test_tts_cache_lru_and_format_negotiation() -> None:
    cache = TTSAudioCache(max_entries=2, max_total_bytes=100)
    preset = get_voice_preset("british_soft")
    cache.put("hello", preset, b"a" * 40)
    cache.put("world", preset, b"b" * 40)
    assert len(cache) == 2

    # Adding 3rd entry exceeds 100 bytes -> evicts oldest ("hello")
    cache.put("third", preset, b"c" * 40)
    assert cache.get("hello", preset) is None
    assert cache.get("third", preset) == b"c" * 40

    assert negotiate_audio_format("MP3") == ("mp3", "audio/mpeg")
    with pytest.raises(ValueError):
        negotiate_audio_format("flac")
    with pytest.raises(ValueError):
        get_voice_preset("nonexistent_accent")


def test_barge_in_cancels_remaining_sentence_streaming() -> None:
    tts = MockTTSProvider()
    barge_in = BargeInController()
    pipeline = VoicePipeline(tts, default_preset_id="american_warm", barge_in=barge_in)

    async def _run_and_interrupt() -> list[str]:
        collected: list[str] = []
        async for event in pipeline.stream_sentences(
            "Sentence one is long enough to stream. Sentence two should be interrupted. Sentence three too.",
            device_id="s26-1",
            turn_id="turn-1",
        ):
            collected.append(event.sentence_text)
            barge_in.interrupt("s26-1")
        return collected

    streamed = asyncio.run(_run_and_interrupt())
    assert len(streamed) == 1
    assert len(tts.calls) == 1


def test_gateway_voice_rest_and_websocket_flow(tmp_path: Path) -> None:
    db_file = tmp_path / "voice_gw.db"
    settings = RoxySettings(
        _env_file=None,  # type: ignore[call-arg]
        google_ai_studio_api_key="fake-key",
        roxy_fast_model="fast-model",
        roxy_reasoning_model="reasoning-model",
        roxy_memory_db_path=str(db_file),
        roxy_gateway_admin_key="admin-secret",
        roxy_tts_provider="mock",
        roxy_stt_provider="mock",
    )
    llm = VoiceTestFakeLLM()
    brain = RoxyBrain(settings=settings, llm_client=llm)
    stt = MockSTTProvider("Tell me something interesting about space")
    transcriber = VoiceTranscriber(stt, vad=VoiceActivityDetector(rms_threshold=300.0, min_speech_ms=100))
    tts = MockTTSProvider()
    v_pipeline = VoicePipeline(tts, default_preset_id="british_soft")
    app = create_app(
        settings=settings,
        brain=brain,
        voice_pipeline=v_pipeline,
        transcriber=transcriber,
    )
    client = TestClient(app)

    # Register phone device
    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "admin-secret"},
        json={
            "device_id": "s26-1",
            "device_name": "S26 Ultra",
            "device_type": "samsung-s26-ultra",
            "room": "bedroom",
        },
    )
    token = reg.json()["bearer_token"]

    # List presets & toggle/select favorites (Libby <-> Ava)
    presets_res = client.get("/v1/voice/presets", headers={"Authorization": f"Bearer {token}"})
    assert presets_res.status_code == 200
    assert len(presets_res.json()["presets"]) == len(VOICE_PRESETS)
    assert presets_res.json()["favorites"] == ["british_playful", "american_warm"]

    tog1 = client.post("/v1/voice/presets/toggle", headers={"Authorization": f"Bearer {token}"})
    assert tog1.status_code == 200
    assert tog1.json()["active_preset"] == "british_playful"

    tog2 = client.post("/v1/voice/presets/toggle", headers={"Authorization": f"Bearer {token}"})
    assert tog2.status_code == 200
    assert tog2.json()["active_preset"] == "american_warm"

    sel = client.post(
        "/v1/voice/presets/select",
        headers={"Authorization": f"Bearer {token}"},
        json={"preset_id": "american_warm"},
    )
    assert sel.status_code == 200
    assert sel.json()["active_preset"] == "american_warm"

    # REST speak + cache check
    spk1 = client.post(
        "/v1/voice/speak",
        headers={"Authorization": f"Bearer {token}"},
        json={"text": "Good evening, Sir."},
    )
    assert spk1.status_code == 200
    assert spk1.headers["content-type"] == "audio/mpeg"
    assert spk1.headers["x-roxy-audio-cached"] == "false"

    spk2 = client.post(
        "/v1/voice/speak",
        headers={"Authorization": f"Bearer {token}"},
        json={"text": "Good evening, Sir."},
    )
    assert spk2.headers["x-roxy-audio-cached"] == "true"

    # WebSocket voice_turn: silent WAV is filtered at 0 LLM calls
    silent_b64 = base64.b64encode(_make_wav_bytes(amplitude=0, duration_ms=250)).decode("ascii")
    speech_b64 = base64.b64encode(_make_wav_bytes(amplitude=4000, duration_ms=300)).decode("ascii")

    with client.websocket_connect(f"/v1/ws?token={token}") as ws:
        ws.send_json({"type": "voice_turn", "audio_base64": silent_b64, "mime_type": "audio/wav"})
        sil_evt = ws.receive_json()
        assert sil_evt["type"] == "silence_filtered"
        assert llm.calls == 0

        # Real speech WAV -> STT -> Brain -> sentence audio_chunks -> audio_end
        ws.send_json({"type": "voice_turn", "audio_base64": speech_b64, "mime_type": "audio/wav"})
        turn_resp = ws.receive_json()
        assert turn_resp["type"] == "turn_response"
        assert llm.calls == 1

        events: list[dict[str, Any]] = []
        while True:
            evt = ws.receive_json()
            events.append(evt)
            if evt["type"] == "audio_end":
                break
        chunk_events = [e for e in events if e["type"] == "audio_chunk"]
        assert len(chunk_events) == 2
        assert chunk_events[0]["preset_id"] == "american_warm"

    # Verify preset persisted across app restart
    brain.memory.store.close()
    app2 = create_app(settings=settings)
    try:
        assert app2.state.voice_pipeline.default_preset_id == "american_warm"
    finally:
        app2.state.brain.memory.store.close()
