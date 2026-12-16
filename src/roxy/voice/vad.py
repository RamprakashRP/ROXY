"""Pure-Python energy-based Voice Activity Detection (VAD) for silence filtering."""

import io
import math
import wave
from array import array
from dataclasses import dataclass


@dataclass(frozen=True)
class VADResult:
    """Result of scanning an audio buffer for real speech energy."""

    has_speech: bool
    rms: float
    speech_ms: int
    total_ms: int
    reason: str


class VoiceActivityDetector:
    """Filters silent or ambient-noise buffers before incurring STT cost."""

    def __init__(
        self,
        *,
        rms_threshold: float = 300.0,
        min_speech_ms: int = 150,
        frame_ms: int = 20,
    ) -> None:
        self.rms_threshold = max(0.0, rms_threshold)
        self.min_speech_ms = max(20, min_speech_ms)
        self.frame_ms = max(10, frame_ms)

    def analyze_pcm16(self, pcm_bytes: bytes, *, sample_rate: int = 16_000) -> VADResult:
        """Analyze raw 16-bit signed little-endian mono PCM audio."""
        if not pcm_bytes:
            return VADResult(False, 0.0, 0, 0, "Empty audio buffer")

        # Trim trailing odd byte if unaligned
        usable_len = len(pcm_bytes) - (len(pcm_bytes) % 2)
        if usable_len < 2:
            return VADResult(False, 0.0, 0, 0, "Audio buffer too short")

        samples = array("h")
        samples.frombytes(pcm_bytes[:usable_len])
        total_samples = len(samples)
        total_ms = int((total_samples / sample_rate) * 1000)

        samples_per_frame = max(1, int(sample_rate * (self.frame_ms / 1000.0)))
        speech_frames = 0
        total_sq = 0.0

        for start in range(0, total_samples, samples_per_frame):
            frame = samples[start : start + samples_per_frame]
            if not frame:
                continue
            frame_sq = sum(s * s for s in frame)
            total_sq += frame_sq
            frame_rms = math.sqrt(frame_sq / len(frame))
            if frame_rms >= self.rms_threshold:
                speech_frames += 1

        overall_rms = round(math.sqrt(total_sq / total_samples), 2)
        speech_ms = speech_frames * self.frame_ms
        has_speech = speech_ms >= self.min_speech_ms
        reason = (
            "Speech detected"
            if has_speech
            else f"Silence/noise filtered (speech_ms={speech_ms} < {self.min_speech_ms})"
        )
        return VADResult(
            has_speech=has_speech,
            rms=overall_rms,
            speech_ms=speech_ms,
            total_ms=total_ms,
            reason=reason,
        )

    def analyze_wav(self, wav_bytes: bytes) -> VADResult:
        """Unpack a WAV container and run PCM16 VAD (downmixing if multi-channel)."""
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                rate = wf.getframerate()
                frames = wf.readframes(wf.getnframes())
        except wave.Error as exc:
            return VADResult(False, 0.0, 0, 0, f"Invalid WAV container: {exc}")

        if sampwidth != 2:
            return VADResult(False, 0.0, 0, 0, f"Unsupported WAV sample width: {sampwidth * 8}-bit")

        if channels > 1:
            raw = array("h")
            usable = len(frames) - (len(frames) % (2 * channels))
            raw.frombytes(frames[:usable])
            mono = array("h", raw[0::channels])
            frames = mono.tobytes()

        return self.analyze_pcm16(frames, sample_rate=rate)
