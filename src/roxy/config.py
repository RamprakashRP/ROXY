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
