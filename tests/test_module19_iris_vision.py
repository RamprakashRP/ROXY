"""Module 19 Audit Tests — Ray-Ban Meta multimodal vision & IRis cloud bridge contract."""

import base64

from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import LLMResponse, TokenUsage
from roxy.brain.router import HybridRouter, RouteTier
from roxy.config import RoxySettings
from roxy.gateway.app import create_app


class _VisionCaptureLLM:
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
        last = messages[-1]
        has_img = len(getattr(last, "attachments", ())) > 0
        reply = (
            f"I can see your bottle of cold brew ({model_name})."
            if has_img
            else "No photo attached."
        )
        return LLMResponse(
            text=reply,
            model_name=model_name,
            usage=TokenUsage(input_tokens=120, output_tokens=14, total_tokens=134),
        )


def _settings(tmp_path) -> RoxySettings:
    return RoxySettings(
        google_ai_studio_api_key="test-key-module19",
        roxy_memory_db_path=str(tmp_path / "m19.db"),
        roxy_tts_provider="mock",
        roxy_enable_local_weather=False,
        roxy_gateway_admin_key="admin-m19",
    )


def test_router_escalates_dense_ocr_vision_only_when_needed() -> None:
    router = HybridRouter(fast_model="fast-model", reasoning_model="smart-model")
    normal_cam = router.route("What am I looking at?", has_image=True, vision_profile="768px@70%")
    assert normal_cam.tier == RouteTier.FAST

    ocr_cam = router.route("Read this nutrition label", has_image=True, vision_profile="1280px@85%")
    assert ocr_cam.tier == RouteTier.REASONING


def test_rayban_meta_bridge_accepts_multimodal_image_and_bypasses_text_cache(tmp_path) -> None:
    llm = _VisionCaptureLLM()
    cfg = _settings(tmp_path)
    brain = RoxyBrain(settings=cfg, llm_client=llm)
    app = create_app(settings=cfg, brain=brain)
    client = TestClient(app)

    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "admin-m19"},
        json={
            "device_id": "rayban-meta-iris",
            "device_name": "Ray-Ban Meta Gen 2 (IRis)",
            "device_type": "rayban-meta",
            "room": "bedroom",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["bearer_token"]

    fake_jpeg_b64 = base64.b64encode(b"\xff\xd8\xff\xe0FAKEJPEGDATA").decode("ascii")
    resp = client.post(
        "/v1/bridges/rayban-meta",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "text": "What am I looking at?",
            "image_base64": fake_jpeg_b64,
            "image_mime_type": "image/jpeg",
            "vision_profile": "768px@70%",
            "include_audio": True,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "cold brew" in body["reply_text"].lower()
    assert body["route_tier"] == "fast"
    assert body["tokens_used"] == 134
    assert body["audio_base64"] is not None
    assert llm.calls[0]["max_output_tokens"] == 160
    assert llm.calls[0]["messages"][-1].attachments[0].mime_type == "image/jpeg"

    # Dense OCR snapshot escalates cleanly to reasoning tier and ignores text cache
    resp_ocr = client.post(
        "/v1/bridges/rayban-meta",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "text": "Read this nutrition label",
            "image_base64": fake_jpeg_b64,
            "vision_profile": "1280px@85%",
            "include_audio": False,
        },
    )
    assert resp_ocr.status_code == 200
    assert resp_ocr.json()["route_tier"] == "reasoning"
    assert len(llm.calls) == 2
