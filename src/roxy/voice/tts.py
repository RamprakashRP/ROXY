"""Custom ROXY female TTS engine, accent presets, and bounded audio cache."""

import re
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

import edge_tts

AudioFormat = Literal["mp3"]
SUPPORTED_AUDIO_FORMATS = frozenset({"mp3"})
FAVORITE_VOICE_PRESETS: tuple[str, str] = ("british_playful", "american_warm")


@dataclass(frozen=True)
class VoicePreset:
    """Tunable female accent & delivery preset for ROXY."""

    preset_id: str
    label: str
    accent: str
    voice_name: str
    rate: str
    pitch: str
    description: str


VOICE_PRESETS: dict[str, VoicePreset] = {
    "british_soft": VoicePreset(
        preset_id="british_soft",
        label="Soft British (Sonia)",
        accent="British English",
        voice_name="en-GB-SoniaNeural",
        rate="+0%",
        pitch="+0Hz",
        description="Warm, refined British tone with clean natural prosody.",
    ),
    "british_playful": VoicePreset(
        preset_id="british_playful",
        label="Playful British (Libby)",
        accent="British English",
        voice_name="en-GB-LibbyNeural",
        rate="+0%",
        pitch="+0Hz",
        description="Light, bright, natural British cadence.",
    ),
    "american_warm": VoicePreset(
        preset_id="american_warm",
        label="Natural Warm (Ava Multilingual)",
        accent="American English",
        voice_name="en-US-AvaMultilingualNeural",
        rate="+0%",
        pitch="+0Hz",
        description="Flagship V2 Multilingual Neural voice—ultra-smooth, warm, and human.",
    ),
    "american_expressive": VoicePreset(
        preset_id="american_expressive",
        label="Expressive Natural (Emma Multilingual)",
        accent="American English",
        voice_name="en-US-EmmaMultilingualNeural",
        rate="+0%",
        pitch="+0Hz",
        description="Fast V2 Multilingual Neural voice—lively, expressive, and conversational.",
    ),
    "australian_smooth": VoicePreset(
        preset_id="australian_smooth",
        label="Smooth Australian (Natasha)",
        accent="Australian English",
        voice_name="en-AU-NatashaNeural",
        rate="+0%",
        pitch="+0Hz",
        description="Relaxed, breezy, natural Australian accent.",
    ),
    "indian_warm": VoicePreset(
        preset_id="indian_warm",
        label="Warm Indian-English (Neerja)",
        accent="Indian English",
        voice_name="en-IN-NeerjaNeural",
        rate="+0%",
        pitch="+0Hz",
        description="Warm, natural Indian-English cadence.",
    ),
}


def get_voice_preset(preset_id: str) -> VoicePreset:
    """Resolve a preset ID or raise ValueError with available options."""
    key = preset_id.strip().lower()
    if key not in VOICE_PRESETS:
        valid = ", ".join(sorted(VOICE_PRESETS))
        raise ValueError(f"Unknown voice preset '{preset_id}'. Available: {valid}")
    return VOICE_PRESETS[key]


def negotiate_audio_format(requested: str | None) -> tuple[str, str]:
    """Validate and negotiate audio format -> (format, mime_type)."""
    fmt = (requested or "mp3").strip().lower()
    if fmt not in SUPPORTED_AUDIO_FORMATS:
        supported = ", ".join(sorted(SUPPORTED_AUDIO_FORMATS))
        raise ValueError(f"Unsupported audio format '{fmt}'. Supported: {supported}")
    return fmt, "audio/mpeg"


class TTSAudioCache:
    """Bounded LRU cache for frequently spoken Tier 0 phrases."""

    def __init__(self, *, max_entries: int = 64, max_total_bytes: int = 10 * 1024 * 1024) -> None:
        self.max_entries = max_entries
        self.max_total_bytes = max_total_bytes
        self._entries: OrderedDict[tuple[str, str, str, str], bytes] = OrderedDict()
        self._total_bytes = 0

    @staticmethod
    def _norm(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip())

    def _key(self, text: str, preset: VoicePreset) -> tuple[str, str, str, str]:
        return (self._norm(text), preset.voice_name, preset.rate, preset.pitch)

    def get(self, text: str, preset: VoicePreset) -> bytes | None:
        key = self._key(text, preset)
        data = self._entries.get(key)
        if data is not None:
            self._entries.move_to_end(key)
        return data

    def put(self, text: str, preset: VoicePreset, audio: bytes) -> None:
        if not audio or len(audio) > 512 * 1024:
            return
        key = self._key(text, preset)
        if key in self._entries:
            self._total_bytes -= len(self._entries.pop(key))
        self._entries[key] = audio
        self._total_bytes += len(audio)
        self._entries.move_to_end(key)

        while (len(self._entries) > self.max_entries) or (
            self._total_bytes > self.max_total_bytes
        ):
            _, evicted = self._entries.popitem(last=False)
            self._total_bytes -= len(evicted)

    def __len__(self) -> int:
        return len(self._entries)


class TTSProvider(Protocol):
    """Protocol implemented by streaming/offline TTS providers."""

    provider_name: str

    async def synthesize_stream(self, text: str, preset: VoicePreset) -> AsyncIterator[bytes]:
        ...

    async def synthesize(self, text: str, preset: VoicePreset) -> bytes:
        ...


class EdgeTTSProvider:
    """Free Microsoft Neural TTS provider via `edge-tts` (zero GPU/VRAM cost)."""

    provider_name = "edge-tts"

    async def synthesize_stream(self, text: str, preset: VoicePreset) -> AsyncIterator[bytes]:
        kwargs: dict[str, str] = {"voice": preset.voice_name}
        if preset.rate not in {"+0%", "0%", ""}:
            kwargs["rate"] = preset.rate
        if preset.pitch not in {"+0Hz", "0Hz", ""}:
            kwargs["pitch"] = preset.pitch
        communicate = edge_tts.Communicate(text, **kwargs)
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                yield bytes(chunk["data"])

    async def synthesize(self, text: str, preset: VoicePreset) -> bytes:
        chunks = [chunk async for chunk in self.synthesize_stream(text, preset)]
        return b"".join(chunks)


class MockTTSProvider:
    """Deterministic offline TTS provider for unit tests."""

    provider_name = "mock-tts"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def synthesize_stream(self, text: str, preset: VoicePreset) -> AsyncIterator[bytes]:
        self.calls.append((text, preset.preset_id))
        payload = f"MOCKAUDIO:{preset.preset_id}:{text}".encode()
        mid = max(1, len(payload) // 2)
        yield payload[:mid]
        yield payload[mid:]

    async def synthesize(self, text: str, preset: VoicePreset) -> bytes:
        chunks = [c async for c in self.synthesize_stream(text, preset)]
        return b"".join(chunks)
