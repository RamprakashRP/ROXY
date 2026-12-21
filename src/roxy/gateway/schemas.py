"""Pydantic schemas for ROXY Gateway REST and WebSocket communication."""

from typing import Any, Literal

from pydantic import BaseModel, Field

Modality = Literal["text", "voice_transcript", "audio", "system_event"]


class GatewayMessageRequest(BaseModel):
    """Unified inbound message envelope from any ROXY device client."""

    text: str = Field(..., min_length=1, description="User utterance or command text.")
    device_id: str | None = Field(
        default=None,
        description="Authenticated device ID (defaults to caller token's device_id).",
    )
    device_type: str | None = Field(
        default=None,
        description="Device category (e.g., samsung-s26-ultra, google-android-tv, rayban-meta).",
    )
    room: str | None = Field(default=None, description="Room override for this turn.")
    modality: Modality = "text"
    session_id: str | None = None
    force_tier: Literal["fast", "reasoning"] | None = None
    image_base64: str | None = Field(
        default=None,
        description="Optional base64-encoded image attachment (e.g. Ray-Ban Meta snapshot).",
    )
    image_mime_type: str = Field(default="image/jpeg")
    vision_profile: str | None = Field(default=None)
    reply_target_device_id: str | None = Field(
        default=None,
        description="Optional target device ID to route the response to.",
    )


class GatewayMessageResponse(BaseModel):
    """Unified outbound response envelope from ROXY Gateway."""

    request_id: str
    reply_text: str
    route_tier: str
    model_name: str
    latency_ms: float
    tokens_used: int
    source_device_id: str
    target_device_id: str
    room: str | None = None
    pending_confirmation: dict[str, Any] | None = None
    recalled_memories_count: int = 0
    deduplicated: bool = False
    error: str | None = None


class DeviceRegistrationRequest(BaseModel):
    """Admin request to register a device and mint its Bearer token."""

    device_id: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    device_name: str = Field(..., min_length=1, max_length=100)
    device_type: str = Field(..., min_length=1, max_length=64)
    room: str | None = Field(default="bedroom", max_length=64)
    priority: int | None = Field(default=None, ge=1, le=200)


class DeviceInfo(BaseModel):
    """Public metadata for a registered device (never exposes token hash)."""

    device_id: str
    device_name: str
    device_type: str
    room: str | None = None
    priority: int
    created_at: str
    last_seen_at: str | None = None
    online: bool = False


class DeviceRegistrationResponse(BaseModel):
    """Returned once upon device registration with the raw Bearer token."""

    device: DeviceInfo
    bearer_token: str


class ProactiveNotificationRequest(BaseModel):
    """Admin/system payload to push an alert or briefing to one or all devices."""

    title: str = Field(..., min_length=1, max_length=120)
    message: str = Field(..., min_length=1, max_length=4000)
    target_device_id: str | None = Field(
        default=None,
        description="Specific device_id to target, or None to push to active/all registered devices.",
    )
    urgency: Literal["low", "normal", "high"] = "normal"


class ProactiveNotificationRecord(BaseModel):
    """Delivered or queued proactive notification payload."""

    notification_id: str
    title: str
    message: str
    target_device_id: str
    urgency: Literal["low", "normal", "high"] = "normal"
    created_at: str


class ProactivePushResult(BaseModel):
    """Delivery report for a proactive notification push."""

    delivered_live: list[str] = Field(default_factory=list)
    queued_offline: list[str] = Field(default_factory=list)
    notification_ids: list[str] = Field(default_factory=list)


class VoiceSpeakRequest(BaseModel):
    """Request payload for TTS audio synthesis."""

    text: str = Field(..., min_length=1, max_length=4000)
    preset_id: str | None = None
    audio_format: str = "mp3"


class VoicePresetSelectRequest(BaseModel):
    """Select and persist ROXY's default accent preset."""

    preset_id: str = Field(..., min_length=1, max_length=64)


class VoiceTranscribeRequest(BaseModel):
    """Base64 audio payload for VAD-gated Speech-to-Text."""

    audio_base64: str = Field(..., min_length=1)
    mime_type: str = "audio/wav"
    sample_rate: int = Field(default=16_000, ge=8_000, le=48_000)


class VoiceTranscribeResponse(BaseModel):
    """Result from VAD + STT transcription."""

    text: str
    provider: str
    latency_ms: float
    filtered_as_silence: bool

