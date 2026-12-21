"""Bridge schemas & payload translators for Echo Dot, Ray-Ban Meta, and Samsung S26 Ultra."""

from typing import Any

from pydantic import BaseModel, Field


class EchoDotBridgeRequest(BaseModel):
    """Accepts either an Alexa Skills Kit request envelope or a simple utterance dict."""

    utterance: str | None = None
    room: str | None = "bedroom"
    request: dict[str, Any] | None = None


def extract_echo_utterance(payload: EchoDotBridgeRequest) -> tuple[str, str | None]:
    """Return `(request_kind, utterance_text)` from Echo Dot or Alexa payload.

    `request_kind` is one of: `"launch"`, `"session_end"`, `"utterance"`.
    """
    if payload.utterance and payload.utterance.strip():
        return "utterance", payload.utterance.strip()

    req = payload.request or {}
    req_type = str(req.get("type", "")).strip()
    if req_type == "LaunchRequest":
        return "launch", None
    if req_type == "SessionEndedRequest":
        return "session_end", None

    if req_type == "IntentRequest":
        intent = req.get("intent") or {}
        intent_name = str(intent.get("name", ""))
        if intent_name in {"AMAZON.StopIntent", "AMAZON.CancelIntent"}:
            return "session_end", None
        slots = intent.get("slots") or {}
        for slot_key in ("query", "utterance", "command", "text"):
            slot = slots.get(slot_key)
            if isinstance(slot, dict) and slot.get("value"):
                return "utterance", str(slot["value"]).strip()
        # Fallback: first non-empty slot value
        for slot in slots.values():
            if isinstance(slot, dict) and slot.get("value"):
                return "utterance", str(slot["value"]).strip()

    return "utterance", None


def build_alexa_response(
    speech_text: str,
    *,
    should_end_session: bool = False,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Format a compliant Alexa Skills Kit response envelope."""
    envelope: dict[str, Any] = {
        "version": "1.0",
        "response": {
            "outputSpeech": {
                "type": "PlainText",
                "text": speech_text,
            },
            "shouldEndSession": should_end_session,
        },
    }
    if meta is not None:
        envelope["roxy_meta"] = meta
    return envelope


class RayBanMetaBridgeRequest(BaseModel):
    """Standardized input envelope for the user's Ray-Ban Meta Glasses bridge."""

    text: str | None = None
    audio_base64: str | None = None
    mime_type: str = "audio/wav"
    sample_rate: int = Field(default=16_000, ge=8_000, le=48_000)
    image_base64: str | None = None
    image_mime_type: str = "image/jpeg"
    vision_profile: str | None = None
    room: str | None = "bedroom"
    include_audio: bool = True
    preset_id: str | None = None


class RayBanMetaBridgeResponse(BaseModel):
    """Standardized output envelope returned to the Ray-Ban Meta project."""

    reply_text: str
    speakable_text: str
    route_tier: str
    tokens_used: int
    deduplicated: bool = False
    silence_filtered: bool = False
    audio_base64: str | None = None
    mime_type: str | None = None
    preset_id: str | None = None


class S26UltraBridgeRequest(BaseModel):
    """Single-round-trip companion payload for Samsung Galaxy S26 Ultra."""

    text: str | None = None
    audio_base64: str | None = None
    mime_type: str = "audio/wav"
    sample_rate: int = Field(default=16_000, ge=8_000, le=48_000)
    room: str | None = "bedroom"
    include_audio: bool = False
    preset_id: str | None = None


class S26UltraBridgeResponse(BaseModel):
    """Unified mobile response returning reply, optional audio, pending pushes, and phone calls."""

    reply_text: str
    route_tier: str
    tokens_used: int
    deduplicated: bool = False
    silence_filtered: bool = False
    pending_confirmation: dict[str, Any] | None = None
    audio_base64: str | None = None
    mime_type: str | None = None
    pending_notifications: list[dict[str, Any]] = Field(default_factory=list)
    queued_phone_actions: list[dict[str, Any]] = Field(default_factory=list)
