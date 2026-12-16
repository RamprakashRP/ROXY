"""Unit tests for ROXY configuration loading and validation."""

import pytest
from pydantic import ValidationError

from roxy.config import RoxySettings


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_AI_STUDIO_API_KEY", "test-key-123")
    settings = RoxySettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.google_ai_studio_api_key.get_secret_value() == "test-key-123"
    assert settings.roxy_user_honorific == "Sir"
    assert settings.roxy_persona_flirt_level == "playful"
    assert settings.roxy_default_response_mode == "conversational"


def test_settings_rejects_blank_honorific(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_AI_STUDIO_API_KEY", "test-key-123")
    with pytest.raises(ValidationError):
        RoxySettings(_env_file=None, roxy_user_honorific="   ")  # type: ignore[call-arg]


def test_settings_rejects_blank_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_AI_STUDIO_API_KEY", "   ")
    with pytest.raises(ValidationError):
        RoxySettings(_env_file=None)  # type: ignore[call-arg]
