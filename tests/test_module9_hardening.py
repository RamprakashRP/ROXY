"""Module 9 & Post-Module 9 Audit tests for cloud hardening, fallback LLM, and rotation."""

import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import (
    ConversationMessage,
    FallbackLLMClient,
    LLMResponse,
    OpenAICompatibleLLMClient,
    TokenUsage,
)
from roxy.config import RoxySettings
from roxy.gateway.app import create_app


class StaticFakeLLM:
    def __init__(self, text: str = "Primary reply", *, fail: bool = False) -> None:
        self.text = text
        self.fail = fail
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
        if self.fail:
            raise RuntimeError("Primary 503")
        return LLMResponse(
            text=self.text,
            model_name=model_name,
            latency_ms=8.0,
            usage=TokenUsage(20, 10, 30),
        )


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": ":memory:",
        "roxy_gateway_admin_key": "prod-admin-key",
        "roxy_tts_provider": "mock",
        "roxy_stt_provider": "mock",
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_production_mode_rejects_missing_admin_key() -> None:
    prod_settings = _settings(roxy_env="production", roxy_gateway_admin_key=None)
    brain = RoxyBrain(settings=prod_settings, llm_client=StaticFakeLLM())
    with pytest.raises(ValueError, match="ROXY_GATEWAY_ADMIN_KEY"):
        create_app(settings=prod_settings, brain=brain)
    brain.memory.store.close()


def test_rate_limiter_enforces_429_and_token_rotation_revokes_old_token() -> None:
    s = _settings(roxy_rate_limit_per_minute=4)
    brain = RoxyBrain(settings=s, llm_client=StaticFakeLLM())
    app = create_app(settings=s, brain=brain)
    client = TestClient(app)

    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "prod-admin-key"},
        json={"device_id": "s26-1", "device_name": "S26", "device_type": "samsung-s26-ultra"},
    )
    old_token = reg.json()["bearer_token"]

    # Rotate token -> old token immediately fails, new token works
    rot = client.post(
        "/v1/devices/s26-1/rotate",
        headers={"X-Admin-Key": "prod-admin-key"},
    )
    assert rot.status_code == 200
    new_token = rot.json()["bearer_token"]
    assert new_token != old_token

    assert (
        client.post(
            "/v1/chat",
            headers={"Authorization": f"Bearer {old_token}"},
            json={"text": "hi"},
        ).status_code
        == 401
    )

    # Burst up to rate limit (4 allowed with new_token, 5th -> 429 with Retry-After)
    statuses = [
        client.post(
            "/v1/chat",
            headers={"Authorization": f"Bearer {new_token}"},
            json={"text": "hi"},
        ).status_code
        for _ in range(5)
    ]
    assert statuses[:4] == [200, 200, 200, 200]
    assert statuses[4] == 429

    # /health stays exempt from rate limiting
    assert client.get("/health").status_code == 200
    brain.memory.store.close()


def test_openai_compatible_and_fallback_llm_clients() -> None:
    def _mock_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer open-key"
        return httpx.Response(
            200,
            json={
                "model": "llama-3.3-70b",
                "choices": [
                    {
                        "message": {
                            "content": "Free open-weight reply, Sir.",
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "get_current_time",
                                        "arguments": json.dumps({}),
                                    }
                                }
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23},
            },
        )

    open_client = OpenAICompatibleLLMClient(
        base_url="https://api.example.com/v1",
        api_key="open-key",
        default_model="llama-3.3-70b",
        transport=httpx.MockTransport(_mock_handler),
    )

    res = open_client.generate(
        model_name="fast-model",
        system_instruction="Be helpful.",
        messages=[ConversationMessage(role="user", text="What time is it?")],
        temperature=0.5,
        tool_declarations=[{"name": "get_current_time", "description": "Time", "parameters": {"type": "object"}}],
        max_output_tokens=128,
    )
    assert res.text == "Free open-weight reply, Sir."
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "get_current_time"
    assert res.usage.total_tokens == 23

    # Primary fails -> falls back to OpenAICompatibleLLMClient
    failing_primary = StaticFakeLLM(fail=True)
    fb = FallbackLLMClient(failing_primary, open_client)
    fb_res = fb.generate(
        model_name="fast-model",
        system_instruction="Be helpful.",
        messages=[ConversationMessage(role="user", text="Hi")],
        temperature=0.5,
    )
    assert failing_primary.calls == 1
    assert fb_res.text == "Free open-weight reply, Sir."

    # Prefer secondary for fast-model -> uses open_client without calling primary!
    healthy_primary = StaticFakeLLM(text="Gemini primary")
    fb_pref = FallbackLLMClient(
        healthy_primary,
        open_client,
        prefer_secondary_models={"fast-model"},
    )
    pref_res = fb_pref.generate(
        model_name="fast-model",
        system_instruction="Be helpful.",
        messages=[ConversationMessage(role="user", text="Hi")],
        temperature=0.5,
    )
    assert healthy_primary.calls == 0
    assert pref_res.text == "Free open-weight reply, Sir."


def test_tier0_gateway_latency_budget_and_container_files() -> None:
    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=StaticFakeLLM())
    app = create_app(settings=s, brain=brain)
    client = TestClient(app)
    token = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "prod-admin-key"},
        json={"device_id": "d1", "device_name": "Phone", "device_type": "samsung-s26-ultra"},
    ).json()["bearer_token"]

    t0 = time.perf_counter()
    resp = client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"text": "hi"},
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert resp.status_code == 200
    assert resp.json()["tokens_used"] == 0
    assert elapsed_ms < 250.0  # Fast local round-trip through ASGI

    root = Path(__file__).resolve().parent.parent
    dockerignore = (root / ".dockerignore").read_text(encoding="utf-8")
    assert ".env" in dockerignore
    assert "data" in dockerignore
    assert (root / "Dockerfile").exists()
    assert (root / "docker-compose.yml").exists()
    brain.memory.store.close()
