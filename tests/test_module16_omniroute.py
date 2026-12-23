"""Module 16 Audit Tests — OmniRoute 2.0 pool, circuit breaker, ARM64 compose sidecar & multimodal."""

import base64
import json
from pathlib import Path

import httpx
import yaml

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import (
    ConversationMessage,
    FallbackLLMClient,
    MediaAttachment,
    PooledOpenAICompatibleLLMClient,
)
from roxy.config import RoxySettings


def test_pooled_failover_circuit_breaker_and_recovery() -> None:
    now = [100.0]
    calls = {"omni": 0, "nvidia": 0}

    def _omni_handler(request: httpx.Request) -> httpx.Response:
        calls["omni"] += 1
        assert "Authorization" not in request.headers  # internal docker mode omits empty Bearer
        if calls["omni"] <= 3:
            return httpx.Response(503, json={"error": "overloaded"})
        return httpx.Response(
            200,
            json={
                "model": "roxy-free",
                "choices": [{"message": {"content": "Recovered via OmniRoute, Sir."}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18},
            },
        )

    def _nvidia_handler(request: httpx.Request) -> httpx.Response:
        calls["nvidia"] += 1
        assert request.headers["Authorization"] == "Bearer nvapi-test"
        body = json.loads(request.content.decode("utf-8"))
        # Verify multimodal image attachment serialization for OpenAI-compatible nodes
        user_msg = body["messages"][-1]
        assert isinstance(user_msg["content"], list)
        assert user_msg["content"][1]["type"] == "image_url"
        return httpx.Response(
            200,
            json={
                "model": "nvidia/nemotron",
                "choices": [{"message": {"content": "Served by NVIDIA free pool, Sir."}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28},
            },
        )

    pool = PooledOpenAICompatibleLLMClient(
        endpoints=[
            {
                "name": "omniroute",
                "base_url": "http://omniroute:20128/v1",
                "api_key": "",
                "model": "roxy-free",
                "transport": httpx.MockTransport(_omni_handler),
            },
            {
                "name": "nvidia",
                "base_url": "https://integrate.api.nvidia.com/v1",
                "api_key": "nvapi-test",
                "model": "nvidia/nemotron",
                "transport": httpx.MockTransport(_nvidia_handler),
            },
        ],
        failure_threshold=3,
        cooldown_seconds=60.0,
        clock=lambda: now[0],
    )

    fake_img = base64.b64encode(b"FAKEJPEG").decode("ascii")
    msgs = [
        ConversationMessage(
            role="user",
            text="What is this?",
            attachments=(MediaAttachment(data_b64=fake_img, mime_type="image/jpeg"),),
        )
    ]

    # First 3 requests fail on omniroute (incrementing failures -> 3) and seamlessly fail over to nvidia
    for _ in range(3):
        resp = pool.generate(
            model_name="fast-model",
            system_instruction="Be concise.",
            messages=msgs,
            temperature=0.5,
        )
        assert resp.text == "Served by NVIDIA free pool, Sir."

    assert calls["omni"] == 3
    assert calls["nvidia"] == 3
    assert pool.status_dict()["nodes"][0]["state"] == "open"

    # While circuit is OPEN, 4th call skips omniroute cleanly (calls["omni"] stays 3!)
    now[0] += 10.0
    resp4 = pool.generate(
        model_name="fast-model",
        system_instruction="Be concise.",
        messages=msgs,
        temperature=0.5,
    )
    assert resp4.text == "Served by NVIDIA free pool, Sir."
    assert calls["omni"] == 3
    assert calls["nvidia"] == 4

    # Advance past cooldown -> half_open probe succeeds and closes omniroute circuit again
    now[0] += 55.0
    assert pool.status_dict()["nodes"][0]["state"] == "half_open"
    resp5 = pool.generate(
        model_name="fast-model",
        system_instruction="Be concise.",
        messages=msgs,
        temperature=0.5,
    )
    assert resp5.text == "Recovered via OmniRoute, Sir."
    assert calls["omni"] == 4
    assert pool.status_dict()["nodes"][0]["state"] == "closed"


def test_brain_wires_omniroute_and_exposes_mesh_status_in_usage() -> None:
    cfg = RoxySettings(
        _env_file=None,  # type: ignore[call-arg]
        google_ai_studio_api_key="test-key-module16",
        roxy_memory_db_path=":memory:",
        roxy_omniroute_url="http://omniroute:20128/v1",
        roxy_omniroute_model="roxy-free",
        roxy_prefer_omniroute_for_fast=True,
        roxy_free_llm_endpoints=[
            {
                "name": "openrouter-free",
                "base_url": "https://openrouter.ai/api/v1",
                "api_key": "sk-or-test",
                "model": "nvidia/nemotron:free",
            }
        ],
    )
    brain = RoxyBrain(settings=cfg)
    assert isinstance(brain.llm_client, FallbackLLMClient)
    assert isinstance(brain.llm_client.secondary, PooledOpenAICompatibleLLMClient)
    assert cfg.roxy_fast_model in brain.llm_client.prefer_secondary_models
    assert cfg.roxy_reasoning_model not in brain.llm_client.prefer_secondary_models

    summary = brain.get_usage_summary()
    assert "llm_mesh" in summary
    nodes = summary["llm_mesh"]["secondary"]["nodes"]
    assert [n["name"] for n in nodes] == ["omniroute", "openrouter-free"]


def test_docker_compose_omniroute_sidecar_is_internal_and_memory_bounded() -> None:
    compose_path = Path(__file__).resolve().parent.parent / "docker-compose.yml"
    parsed = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    omni = parsed["services"]["omniroute"]
    assert "omniroute" in omni["profiles"]
    assert "ports" not in omni  # Never exposed directly to public internet
    assert omni["mem_limit"] == "256m"
    assert "--max-old-space-size=192" in omni["environment"]["NODE_OPTIONS"]
