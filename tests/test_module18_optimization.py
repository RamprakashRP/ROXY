"""Module 18 Audit Tests — thinking caps, rolling history digest, voice caps & 0-token weather."""

import json

import httpx
from google.genai import types

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import LLMResponse, TokenUsage, _build_thinking_config
from roxy.brain.router import RouteTier
from roxy.brain.weather import try_fetch_local_weather
from roxy.config import RoxySettings


class _CaptureClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list,
        temperature: float,
        tool_declarations=None,
        max_output_tokens=None,
        thinking_level=None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "model_name": model_name,
                "messages": list(messages),
                "max_output_tokens": max_output_tokens,
                "thinking_level": thinking_level,
            }
        )
        return LLMResponse(
            text=f"Reply #{len(self.calls)}",
            model_name=model_name,
            usage=TokenUsage(input_tokens=10, output_tokens=5, total_tokens=15),
        )


def _settings(**overrides) -> RoxySettings:
    defaults = {
        "google_ai_studio_api_key": "test-key-module18",
        "roxy_memory_db_path": ":memory:",
        "roxy_enable_local_weather": False,
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_thinking_config_helper_handles_gemini3_and_25_models() -> None:
    cfg_g3 = _build_thinking_config("gemini-3.5-flash-lite", "MINIMAL")
    assert cfg_g3 is not None
    assert cfg_g3.thinking_level == types.ThinkingLevel.MINIMAL

    cfg_25 = _build_thinking_config("gemini-2.5-flash", "MINIMAL")
    assert cfg_25 is not None
    assert cfg_25.thinking_budget == 0

    assert _build_thinking_config("gemini-3.6-flash", "AUTO") is None


def test_fast_tier_uses_minimal_thinking_and_voice_device_caps() -> None:
    client = _CaptureClient()
    brain = RoxyBrain(
        settings=_settings(roxy_voice_max_output_tokens=160),
        llm_client=client,
        device_type="rayban-meta",
        device_id="iris-test",
    )
    brain.process_turn("Tell me a fun space fact")
    assert len(client.calls) == 1
    assert client.calls[0]["thinking_level"] == "MINIMAL"
    assert client.calls[0]["max_output_tokens"] == 160

    brain.process_turn("Compare microservices architecture versus monolith tradeoffs")
    assert len(client.calls) == 2
    assert client.calls[1]["thinking_level"] is None
    assert client.calls[1]["max_output_tokens"] == 2048


def test_rolling_history_keeps_four_recent_turns_and_folds_older_digest() -> None:
    client = _CaptureClient()
    brain = RoxyBrain(
        settings=_settings(
            roxy_max_history_turns=20,
            roxy_rolling_recent_turns=4,
            roxy_rolling_digest_max_chars=700,
        ),
        llm_client=client,
    )

    for idx in range(7):
        brain.process_turn(f"Unique physics topic question {idx}")

    assert len(brain.history) == 8  # 4 user + 4 model verbatim
    assert brain.history[0].text == "Unique physics topic question 3"
    assert len(brain.history_digest) == 3
    last_prompt = client.calls[-1]["messages"][-1].text
    assert "[Earlier conversation digest:" in last_prompt
    assert "Unique physics topic question 0" in last_prompt


def test_open_meteo_local_weather_zero_tokens_and_watch_bt_tier0() -> None:
    def _mock_handler(request: httpx.Request) -> httpx.Response:
        if "geocoding-api.open-meteo.com" in str(request.url):
            return httpx.Response(
                200,
                content=json.dumps(
                    {
                        "results": [
                            {
                                "name": "Toronto",
                                "admin1": "Ontario",
                                "country_code": "CA",
                                "latitude": 43.65,
                                "longitude": -79.38,
                                "population": 2794356,
                            }
                        ]
                    }
                ).encode("utf-8"),
            )
        return httpx.Response(
            200,
            content=json.dumps(
                {
                    "current": {
                        "temperature_2m": -2.4,
                        "apparent_temperature": -6.8,
                        "weather_code": 71,
                        "wind_speed_10m": 18.2,
                    },
                    "daily": {
                        "temperature_2m_max": [-0.5],
                        "temperature_2m_min": [-7.1],
                    },
                }
            ).encode("utf-8"),
        )

    transport = httpx.MockTransport(_mock_handler)
    reply = try_fetch_local_weather("What's the weather in Toronto?", transport=transport)
    assert reply is not None
    assert "-2°C" in reply
    assert "light snow" in reply
    assert "Toronto, Ontario" in reply

    # Complex questions should fall back cleanly to the LLM instead of guessing locally
    assert try_fetch_local_weather("What jacket should I pack for Toronto next week?", transport=transport) is None

    # Watch9 Bluetooth switch resolves at Tier 0 (0 LLM calls)
    client = _CaptureClient()
    brain = RoxyBrain(settings=_settings(), llm_client=client)
    res = brain.process_turn("Connect Galaxy Buds4 Pro to watch")
    assert res.route.tier == RouteTier.LOCAL
    assert res.usage.total_tokens == 0
    assert len(client.calls) == 0
