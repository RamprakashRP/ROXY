"""Configuration management for ROXY using Pydantic settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class RoxySettings(BaseSettings):
    """Runtime settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    google_ai_studio_api_key: SecretStr = Field(
        ...,
        description="API key for Google AI Studio (Gemini).",
    )
    roxy_env: Literal["development", "production", "test"] = "development"
    roxy_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Hybrid model routing configuration
    roxy_fast_model: str = Field(
        default="gemini-3.5-flash-lite",
        description="Low-latency model for quick commands, routing, and casual chat.",
    )
    roxy_reasoning_model: str = Field(
        default="gemini-3.6-flash",
        description="Higher-capability model for planning, coding, and deep reasoning.",
    )

    # Persona defaults (user-configurable anytime)
    roxy_user_honorific: str = Field(
        default="Sir",
        description="How ROXY addresses the user (e.g., Sir, Boss, or first name).",
    )
    roxy_persona_flirt_level: Literal["off", "subtle", "playful"] = "playful"
    roxy_default_response_mode: Literal["conversational", "concise"] = "conversational"

    # Generation bounds
    roxy_max_history_turns: int = Field(default=20, ge=2, le=100)
    roxy_fast_temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    roxy_reasoning_temperature: float = Field(default=0.4, ge=0.0, le=2.0)
    roxy_fast_max_output_tokens: int = Field(default=384, ge=32, le=4096)
    roxy_voice_max_output_tokens: int = Field(
        default=160,
        ge=64,
        le=1024,
        description="Tighter fast-tier output cap for concise voice-first endpoints (Glasses, Watch9, Echo).",
    )
    roxy_reasoning_max_output_tokens: int = Field(default=2048, ge=128, le=8192)
    roxy_fast_thinking_level: Literal["MINIMAL", "LOW", "MEDIUM", "HIGH", "AUTO"] = "MINIMAL"
    roxy_reasoning_thinking_level: Literal["MINIMAL", "LOW", "MEDIUM", "HIGH", "AUTO"] = "AUTO"
    roxy_rolling_recent_turns: int = Field(default=4, ge=1, le=20)
    roxy_rolling_digest_max_chars: int = Field(default=700, ge=100, le=2500)

    # Cost optimization & budget controls (Module 2 & Module 18)
    roxy_enable_local_tier0: bool = True
    roxy_enable_local_weather: bool = True
    roxy_weather_default_city: str = "Waterloo, Ontario"
    roxy_weather_default_lat: float = 43.4643
    roxy_weather_default_lon: float = -80.5204
    roxy_weather_country_code: str = "CA"
    roxy_enable_response_cache: bool = True
    roxy_response_cache_ttl_seconds: int = Field(default=900, ge=10, le=86400)
    roxy_response_cache_max_entries: int = Field(default=256, ge=16, le=4096)
    roxy_daily_token_budget: int = Field(
        default=100_000,
        ge=0,
        description="Daily cloud token cap (0 disables cap).",
    )

    # Persistent unified memory & ephemeral chat retention (Module 3 & Module 20)
    roxy_memory_db_path: str = Field(
        default="data/roxy_memory.db",
        description="SQLite database path (use ':memory:' for ephemeral tests).",
    )
    roxy_memory_session_id: str = Field(
        default="global",
        description="Default shared cross-device session ID.",
    )
    roxy_chat_scope: Literal["shared", "per_device"] = Field(
        default="shared",
        description="Use 'per_device' to keep active chats separate per device while sharing long-term memory.",
    )
    roxy_chat_retention_hours: float = Field(
        default=24.0,
        ge=0.0,
        le=720.0,
        description="Auto-delete unpinned temporary chat turns older than N hours (0 disables).",
    )
    roxy_chat_sweep_interval_minutes: int = Field(
        default=60,
        ge=0,
        le=1440,
        description="Interval for pre-purge distillation and batch cleanup of expired chats (0 disables).",
    )
    roxy_embedding_provider: Literal["local", "gemini"] = "local"
    roxy_gemini_embedding_model: str = "text-embedding-004"
    roxy_memory_recall_limit: int = Field(default=3, ge=1, le=20)
    roxy_memory_min_score: float = Field(default=0.28, ge=0.0, le=1.0)

    # Device Gateway (Module 5)
    roxy_gateway_host: str = "0.0.0.0"
    roxy_gateway_port: int = Field(default=8000, ge=1, le=65535)
    roxy_gateway_admin_key: SecretStr | None = Field(
        default=None,
        description="Admin key required to register/revoke devices and push proactive alerts.",
    )
    roxy_dedup_window_seconds: float = Field(
        default=2.0,
        ge=0.0,
        le=30.0,
        description="Suppresses duplicate same-room utterances across nearby mics.",
    )

    # Voice Pipeline (Module 6)
    roxy_voice_preset: str = Field(
        default="american_warm",
        description="Default ROXY TTS accent/voice preset (favorites: british_playful / american_warm).",
    )
    roxy_tts_provider: Literal["edge_tts", "mock"] = "edge_tts"
    roxy_stt_provider: Literal["gemini", "groq_whisper", "mock"] = "gemini"
    roxy_stt_api_key: SecretStr | None = None
    roxy_stt_base_url: str = "https://api.groq.com/openai/v1"
    roxy_stt_model: str = "whisper-large-v3-turbo"
    roxy_vad_rms_threshold: float = Field(default=300.0, ge=0.0, le=32768.0)
    roxy_vad_min_speech_ms: int = Field(default=150, ge=20, le=5000)

    # Cloud Hardening, OmniRoute 2.0 & Free-Tier Mesh (Module 9 & Module 16)
    roxy_rate_limit_per_minute: int = Field(
        default=60,
        ge=0,
        le=6000,
        description="Max Gateway requests per minute per device/IP (0 disables rate limit).",
    )
    roxy_allowed_origins: list[str] = Field(default_factory=list)
    roxy_fallback_llm_base_url: str | None = None
    roxy_fallback_llm_api_key: SecretStr | None = None
    roxy_fallback_llm_model: str | None = None
    roxy_prefer_fallback_for_fast: bool = False
    roxy_omniroute_url: str | None = Field(
        default=None,
        description="Internal OmniRoute 2.0 OpenAI-compatible URL (e.g., http://omniroute:20128/v1).",
    )
    roxy_omniroute_api_key: SecretStr | None = None
    roxy_omniroute_model: str = "roxy-free"
    roxy_prefer_omniroute_for_fast: bool = True
    roxy_free_llm_endpoints: list[dict[str, str]] = Field(
        default_factory=list,
        description="Optional zero-sidecar free OpenAI-compatible pool entries: [{name, base_url, api_key, model}].",
    )
    roxy_circuit_breaker_threshold: int = Field(default=3, ge=1, le=20)
    roxy_circuit_breaker_cooldown_seconds: float = Field(default=60.0, ge=5.0, le=3600.0)

    # Live Cloud Domain, Background Scheduler & Google Calendar OAuth (Module 11)
    roxy_public_url: str | None = Field(
        default=None,
        description="Public HTTPS origin (e.g., https://roxy.ramprakashraja.dev).",
    )
    roxy_sqlite_journal_mode: Literal["WAL", "DELETE"] = Field(
        default="WAL",
        description="Use DELETE when hosting SQLite over SMB/Azure Files shares.",
    )
    roxy_scheduler_enabled: bool = True
    roxy_scheduler_interval_seconds: float = Field(default=30.0, ge=0.05, le=3600.0)
    roxy_google_client_id: str | None = None
    roxy_google_client_secret: SecretStr | None = None
    roxy_google_calendar_id: str = "primary"
    roxy_google_redirect_uri: str | None = None

    # Dual Calendar Hub: Microsoft Outlook / Teams + Unified Sync (Module 14)
    roxy_outlook_ics_url: SecretStr | None = None
    roxy_outlook_client_id: str | None = None
    roxy_outlook_client_secret: SecretStr | None = None
    roxy_outlook_tenant_id: str = "common"
    roxy_outlook_redirect_uri: str | None = None
    roxy_calendar_sync_interval_minutes: int = Field(default=30, ge=0, le=1440)

    # Cloud Cost Guard & Inactivity Email Watchdog (Module 12)
    roxy_inactivity_alert_days: float = Field(default=6.0, ge=0.001, le=90.0)
    roxy_inactivity_cooldown_hours: float = Field(default=72.0, ge=0.01, le=720.0)
    roxy_alert_email_to: str | None = None
    roxy_smtp_host: str = "smtp.gmail.com"
    roxy_smtp_port: int = Field(default=465, ge=1, le=65535)
    roxy_smtp_username: str | None = None
    roxy_smtp_password: SecretStr | None = None
    roxy_smtp_from: str | None = None
    roxy_resend_api_key: SecretStr | None = None

    # Native Android Companion (TWA / Digital Asset Links) (Module 13)
    roxy_android_package_name: str = "dev.ramprakashraja.roxy"
    roxy_android_sha256_fingerprints: list[str] = Field(default_factory=list)

    @property
    def effective_allowed_origins(self) -> list[str]:
        origins = [o.strip().rstrip("/") for o in self.roxy_allowed_origins if o.strip()]
        if self.roxy_public_url and self.roxy_public_url.strip():
            pub = self.roxy_public_url.strip().rstrip("/")
            if pub not in origins:
                origins.append(pub)
        return origins

    @property
    def resolved_google_redirect_uri(self) -> str:
        if self.roxy_google_redirect_uri and self.roxy_google_redirect_uri.strip():
            return self.roxy_google_redirect_uri.strip()
        if self.roxy_public_url and self.roxy_public_url.strip():
            return f"{self.roxy_public_url.strip().rstrip('/')}/v1/calendar/oauth/callback"
        return f"http://127.0.0.1:{self.roxy_gateway_port}/v1/calendar/oauth/callback"

    @property
    def resolved_outlook_redirect_uri(self) -> str:
        if self.roxy_outlook_redirect_uri and self.roxy_outlook_redirect_uri.strip():
            return self.roxy_outlook_redirect_uri.strip()
        if self.roxy_public_url and self.roxy_public_url.strip():
            return f"{self.roxy_public_url.strip().rstrip('/')}/v1/calendar/outlook/oauth/callback"
        return f"http://127.0.0.1:{self.roxy_gateway_port}/v1/calendar/outlook/oauth/callback"

    @field_validator("roxy_user_honorific")
    @classmethod
    def _validate_honorific(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("roxy_user_honorific cannot be empty")
        return cleaned

    @field_validator("google_ai_studio_api_key")
    @classmethod
    def _validate_api_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("google_ai_studio_api_key cannot be empty")
        return value


@lru_cache(maxsize=1)
def get_settings() -> RoxySettings:
    """Return cached application settings loaded from `.env` / environment."""
    return RoxySettings()  # type: ignore[call-arg]
