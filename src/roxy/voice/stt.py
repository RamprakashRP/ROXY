"""Speech-to-Text (STT) providers gated by VAD silence filtering."""

import time
from dataclasses import dataclass
from typing import Protocol

import httpx
from google import genai
from google.genai import types

from roxy.voice.vad import VADResult, VoiceActivityDetector


@dataclass(frozen=True)
class TranscriptionResult:
    """Output from VAD + STT transcription."""

    text: str
    provider: str
    latency_ms: float
    filtered_as_silence: bool = False
    vad: VADResult | None = None


class STTProvider(Protocol):
    """Protocol implemented by cloud, compatible, or mock STT engines."""

    provider_name: str

    async def transcribe(self, audio_bytes: bytes, *, mime_type: str = "audio/wav") -> str:
        ...


class MockSTTProvider:
    """Deterministic offline STT provider for unit tests."""

    provider_name = "mock-stt"

    def __init__(self, scripted_text: str = "Hey Roxy, what time is it?") -> None:
        self.scripted_text = scripted_text
        self.calls: list[dict[str, object]] = []

    async def transcribe(self, audio_bytes: bytes, *, mime_type: str = "audio/wav") -> str:
        self.calls.append({"size": len(audio_bytes), "mime_type": mime_type})
        return self.scripted_text


class GeminiAudioSTT:
    """Uses Google AI Studio Gemini multimodal input for zero-extra-key cloud STT."""

    provider_name = "gemini-stt"

    def __init__(self, api_key: str, model_name: str = "gemini-3.5-flash-lite") -> None:
        self._client = genai.Client(api_key=api_key)
        self.model_name = model_name

    async def transcribe(self, audio_bytes: bytes, *, mime_type: str = "audio/wav") -> str:
        response = await self._client.aio.models.generate_content(
            model=self.model_name,
            contents=[
                types.Part.from_text(
                    text=(
                        "Transcribe the spoken words accurately. "
                        "Return ONLY the exact transcript text, or an empty string if silent."
                    )
                ),
                types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
            ],
            config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=256),
        )
        text_chunks: list[str] = []
        candidates = getattr(response, "candidates", None) or []
        if candidates and getattr(candidates[0], "content", None):
            for part in getattr(candidates[0].content, "parts", None) or []:
                if getattr(part, "text", None):
                    text_chunks.append(part.text)
        return "".join(text_chunks).strip()


class GroqWhisperSTT:
    """OpenAI-compatible Whisper transcription endpoint (e.g., Groq free tier)."""

    provider_name = "groq-whisper"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.groq.com/openai/v1",
        model_name: str = "whisper-large-v3-turbo",
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name

    async def transcribe(self, audio_bytes: bytes, *, mime_type: str = "audio/wav") -> str:
        ext = "wav" if "wav" in mime_type else ("mp3" if "mpeg" in mime_type else "ogg")
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{self.base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                data={"model": self.model_name},
                files={"file": (f"audio.{ext}", audio_bytes, mime_type)},
            )
            resp.raise_for_status()
            payload = resp.json()
        return str(payload.get("text", "")).strip()


class VoiceTranscriber:
    """Runs VAD silence filtering before invoking an STT provider."""

    def __init__(
        self,
        provider: STTProvider,
        *,
        vad: VoiceActivityDetector | None = None,
    ) -> None:
        self.provider = provider
        self.vad = vad if vad is not None else VoiceActivityDetector()

    async def transcribe_audio(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/wav",
        sample_rate: int = 16_000,
    ) -> TranscriptionResult:
        if not audio_bytes:
            return TranscriptionResult(
                text="",
                provider=self.provider.provider_name,
                latency_ms=0.0,
                filtered_as_silence=True,
                vad=VADResult(False, 0.0, 0, 0, "Empty audio"),
            )

        vad_res: VADResult | None = None
        lower_mime = mime_type.lower()
        if "wav" in lower_mime:
            vad_res = self.vad.analyze_wav(audio_bytes)
        elif "pcm" in lower_mime or "l16" in lower_mime:
            vad_res = self.vad.analyze_pcm16(audio_bytes, sample_rate=sample_rate)

        if vad_res is not None and not vad_res.has_speech:
            return TranscriptionResult(
                text="",
                provider=self.provider.provider_name,
                latency_ms=0.0,
                filtered_as_silence=True,
                vad=vad_res,
            )

        t0 = time.perf_counter()
        transcript = await self.provider.transcribe(audio_bytes, mime_type=mime_type)
        latency = round((time.perf_counter() - t0) * 1000.0, 1)
        return TranscriptionResult(
            text=transcript.strip(),
            provider=self.provider.provider_name,
            latency_ms=latency,
            filtered_as_silence=False,
            vad=vad_res,
        )
