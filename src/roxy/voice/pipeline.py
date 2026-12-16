"""Sentence-chunked TTS streaming pipeline and barge-in cancellation."""

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass

from roxy.voice.tts import TTSAudioCache, TTSProvider, VoicePreset, get_voice_preset

_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_CODE_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def clean_for_speech(text: str) -> str:
    """Strip markdown symbols and formatting so TTS sounds natural aloud."""
    cleaned = _CODE_FENCE_RE.sub(" (code snippet omitted) ", text)
    cleaned = _MARKDOWN_LINK_RE.sub(r"\1", cleaned)
    cleaned = cleaned.replace("•", ". ")
    cleaned = re.sub(r"[*_`#>]+", "", cleaned)
    cleaned = re.sub(r"^\s*[-+]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def split_speakable_sentences(text: str, *, min_chunk_chars: int = 24) -> list[str]:
    """Split speakable text into crisp chunks for low-latency first-byte playback."""
    speakable = clean_for_speech(text)
    if not speakable:
        return []

    raw_parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(speakable) if p.strip()]
    if not raw_parts:
        return [speakable]

    merged: list[str] = []
    buffer = ""
    for part in raw_parts:
        candidate = f"{buffer} {part}".strip() if buffer else part
        if len(candidate) < min_chunk_chars:
            buffer = candidate
        else:
            merged.append(candidate)
            buffer = ""
    if buffer:
        if merged:
            merged[-1] = f"{merged[-1]} {buffer}".strip()
        else:
            merged.append(buffer)
    return merged


@dataclass(frozen=True)
class AudioChunkEvent:
    """Single streamed audio packet for a spoken sentence."""

    sentence_index: int
    sentence_text: str
    audio_bytes: bytes
    mime_type: str
    preset_id: str
    cached: bool = False


class BargeInController:
    """Tracks active spoken turns per device so user barge-in aborts playback immediately."""

    def __init__(self) -> None:
        self._active_turns: dict[str, str] = {}
        self._cancelled_turns: set[str] = set()

    def start_turn(self, device_id: str, turn_id: str) -> None:
        prev = self._active_turns.get(device_id)
        if prev and prev != turn_id:
            self._cancelled_turns.add(prev)
        self._active_turns[device_id] = turn_id

    def interrupt(self, device_id: str) -> str | None:
        """Cancel the currently active spoken turn for `device_id`."""
        turn_id = self._active_turns.pop(device_id, None)
        if turn_id:
            self._cancelled_turns.add(turn_id)
        return turn_id

    def is_cancelled(self, turn_id: str) -> bool:
        return turn_id in self._cancelled_turns

    def finish_turn(self, device_id: str, turn_id: str) -> None:
        if self._active_turns.get(device_id) == turn_id:
            self._active_turns.pop(device_id, None)
        self._cancelled_turns.discard(turn_id)


class VoicePipeline:
    """Coordinates TTS synthesis, audio caching, sentence streaming, and barge-in."""

    def __init__(
        self,
        tts_provider: TTSProvider,
        *,
        default_preset_id: str = "british_soft",
        audio_cache: TTSAudioCache | None = None,
        barge_in: BargeInController | None = None,
    ) -> None:
        self.tts_provider = tts_provider
        self.default_preset_id = get_voice_preset(default_preset_id).preset_id
        self.audio_cache = audio_cache if audio_cache is not None else TTSAudioCache()
        self.barge_in = barge_in if barge_in is not None else BargeInController()

    def get_active_preset(self, preset_id: str | None = None) -> VoicePreset:
        return get_voice_preset(preset_id or self.default_preset_id)

    def set_default_preset(self, preset_id: str) -> VoicePreset:
        preset = get_voice_preset(preset_id)
        self.default_preset_id = preset.preset_id
        return preset

    async def synthesize_text(self, text: str, *, preset_id: str | None = None) -> tuple[bytes, bool]:
        """Synthesize a phrase using cache when available."""
        preset = self.get_active_preset(preset_id)
        speakable = clean_for_speech(text)
        if not speakable:
            return b"", False

        cached = self.audio_cache.get(speakable, preset)
        if cached is not None:
            return cached, True

        audio = await self.tts_provider.synthesize(speakable, preset)
        self.audio_cache.put(speakable, preset, audio)
        return audio, False

    async def stream_sentences(
        self,
        text: str,
        *,
        device_id: str,
        turn_id: str,
        preset_id: str | None = None,
    ) -> AsyncIterator[AudioChunkEvent]:
        """Stream synthesized audio sentence-by-sentence, aborting on barge-in."""
        preset = self.get_active_preset(preset_id)
        sentences = split_speakable_sentences(text)
        if not sentences:
            return

        self.barge_in.start_turn(device_id, turn_id)
        try:
            for idx, sentence in enumerate(sentences):
                if self.barge_in.is_cancelled(turn_id):
                    break

                cached = self.audio_cache.get(sentence, preset)
                if cached is not None:
                    yield AudioChunkEvent(
                        sentence_index=idx,
                        sentence_text=sentence,
                        audio_bytes=cached,
                        mime_type="audio/mpeg",
                        preset_id=preset.preset_id,
                        cached=True,
                    )
                    continue

                buf = bytearray()
                async for chunk in self.tts_provider.synthesize_stream(sentence, preset):
                    if self.barge_in.is_cancelled(turn_id):
                        return
                    buf.extend(chunk)

                audio_bytes = bytes(buf)
                self.audio_cache.put(sentence, preset, audio_bytes)
                yield AudioChunkEvent(
                    sentence_index=idx,
                    sentence_text=sentence,
                    audio_bytes=audio_bytes,
                    mime_type="audio/mpeg",
                    preset_id=preset.preset_id,
                    cached=False,
                )
        finally:
            self.barge_in.finish_turn(device_id, turn_id)
