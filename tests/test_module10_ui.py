"""Module 10 & Post-Module 10 Audit tests for the Cross-Device UI, PWA assets, and Read APIs."""

import base64
import io
import struct
import wave
from typing import Any

from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.personal.schema import BoundaryRule, PersonalProfile, PersonContact


class UIFakeLLM:
    def __init__(self) -> None:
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
        return LLMResponse(
            text="Ready when you are, Sir.",
            model_name=model_name,
            latency_ms=5.0,
            usage=TokenUsage(15, 8, 23),
        )


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": ":memory:",
        "roxy_gateway_admin_key": "ui-admin-key",
        "roxy_tts_provider": "mock",
        "roxy_stt_provider": "mock",
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def _make_speech_wav_b64() -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        samples = [4000 if (i % 40) < 20 else -4000 for i in range(4800)]
        wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _pair_device(client: TestClient, device_id: str = "omen16-web") -> dict[str, str]:
    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "ui-admin-key"},
        json={
            "device_id": device_id,
            "device_name": "HP OMEN 16 Web",
            "device_type": "windows-laptop",
            "room": "bedroom",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["bearer_token"]
    return {"Authorization": f"Bearer {token}", "token": token}


def test_pwa_static_assets_and_rate_limit_exemption() -> None:
    s = _settings(roxy_rate_limit_per_minute=2)
    brain = RoxyBrain(settings=s, llm_client=UIFakeLLM())
    client = TestClient(create_app(settings=s, brain=brain))

    root = client.get("/", follow_redirects=False)
    assert root.status_code == 307
    assert root.headers["location"] == "/ui/"

    for asset in ["/ui/", "/ui/styles.css", "/ui/app.js", "/ui/sw.js", "/ui/icon.svg"]:
        r = client.get(asset)
        assert r.status_code == 200, f"Failed fetching {asset}"

    manifest = client.get("/ui/manifest.webmanifest")
    assert manifest.status_code == 200
    assert "application/manifest+json" in manifest.headers["content-type"]
    data = manifest.json()
    assert data["display"] == "standalone"
    assert data["start_url"] == "/ui/"

    brain.memory.store.close()


def test_ui_routes_require_device_auth_and_hydrate_bootstrap() -> None:
    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=UIFakeLLM())
    client = TestClient(create_app(settings=s, brain=brain))

    for method, path in [
        ("GET", "/v1/ui/bootstrap"),
        ("POST", "/v1/ui/persona"),
        ("POST", "/v1/ui/reminders"),
        ("POST", "/v1/ui/deals"),
        ("POST", "/v1/ui/tv"),
        ("GET", "/v1/ui/memories"),
        ("GET", "/v1/ui/profile"),
        ("POST", "/v1/ui/history/clear"),
    ]:
        res = client.request(method, path, json={})
        assert res.status_code == 401, f"{method} {path} should require auth"

    creds = _pair_device(client)
    hdrs = {"Authorization": creds["Authorization"]}

    boot = client.get("/v1/ui/bootstrap", headers=hdrs)
    assert boot.status_code == 200
    body = boot.json()
    assert body["device"]["device_id"] == "omen16-web"
    assert body["persona"]["honorific"] == "Sir"
    assert "active_preset" in body["voice"]
    assert isinstance(body["devices"], list)
    assert "briefing" in body

    brain.memory.store.close()


def test_ui_persona_reminders_deals_tv_and_privacy_filtering() -> None:
    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=UIFakeLLM())
    profile = PersonalProfile(
        people=[
            PersonContact(name="Sheerin", relationship="girlfriend", sensitivity="normal"),
            PersonContact(name="SecretContact", relationship="hidden", sensitivity="local_only"),
        ],
        boundaries=[BoundaryRule(rule="Private boundary", sensitivity="local_only")],
        private_local_notes={"vault_pin": "1234"},
    )
    brain.personal.save_profile(profile)
    brain.memory.remember("Prefers iced coffee before CS 794", kind="preference")

    client = TestClient(create_app(settings=s, brain=brain))
    creds = _pair_device(client, "s26-ultra-web")
    hdrs = {"Authorization": creds["Authorization"]}

    # Privacy isolation: local_only & private_local_notes never leak to /v1/ui/profile
    prof_res = client.get("/v1/ui/profile", headers=hdrs)
    assert prof_res.status_code == 200
    prof_json = prof_res.json()
    names = [p["name"] for p in prof_json["people"]]
    assert "Sheerin" in names
    assert "SecretContact" not in names
    assert "vault_pin" not in str(prof_json)
    assert prof_json["redacted_local_only_count"] == 3

    # Persona update + invalid honorific rejection
    bad_p = client.post("/v1/ui/persona", headers=hdrs, json={"honorific": "   "})
    assert bad_p.status_code == 400
    good_p = client.post(
        "/v1/ui/persona",
        headers=hdrs,
        json={"honorific": "Boss", "flirt_level": "subtle", "response_mode": "concise"},
    )
    assert good_p.status_code == 200
    assert brain.persona.honorific == "Boss"
    assert brain.persona.flirt_level == "subtle"
    assert brain.persona.response_mode == "concise"

    # Reminders create + dismiss + 404
    bad_rem = client.post(
        "/v1/ui/reminders",
        headers=hdrs,
        json={"title": "Test", "kind": "alarm", "trigger_expression": "not a time"},
    )
    assert bad_rem.status_code == 400
    ok_rem = client.post(
        "/v1/ui/reminders",
        headers=hdrs,
        json={"title": "Wake up", "kind": "alarm", "trigger_expression": "in 15 minutes"},
    )
    assert ok_rem.status_code == 200
    rem_id = ok_rem.json()["id"]
    assert client.delete(f"/v1/ui/reminders/{rem_id}", headers=hdrs).status_code == 200
    assert client.delete(f"/v1/ui/reminders/{rem_id}", headers=hdrs).status_code == 404

    # Deals create + remove
    deal = client.post(
        "/v1/ui/deals",
        headers=hdrs,
        json={"item_name": "Sony WH-1000XM5", "max_price": 280.0, "category": "tech"},
    )
    assert deal.status_code == 200
    deal_id = deal.json()["id"]
    assert client.delete(f"/v1/ui/deals/{deal_id}", headers=hdrs).status_code == 200

    # TV allowlist enforcement + queue handoff
    bad_tv = client.post("/v1/ui/tv", headers=hdrs, json={"command": "rm -rf /"})
    assert bad_tv.status_code == 400
    ok_tv = client.post("/v1/ui/tv", headers=hdrs, json={"command": "mute"})
    assert ok_tv.status_code == 200
    queued = client.get("/v1/devices/google-android-tv/actions", headers=hdrs).json()
    assert len(queued) == 1
    assert queued[0]["payload"]["command"] == "mute"

    # Memory list + forget + clear history
    mems = client.get("/v1/ui/memories", headers=hdrs).json()["memories"]
    assert len(mems) == 1
    assert client.delete(f"/v1/ui/memories/{mems[0]['id']}", headers=hdrs).status_code == 200
    assert client.post("/v1/ui/history/clear", headers=hdrs).status_code == 200

    brain.memory.store.close()


def test_websocket_voice_turn_includes_transcript_for_ui() -> None:
    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=UIFakeLLM())
    client = TestClient(create_app(settings=s, brain=brain))
    creds = _pair_device(client, "tab-ultra-web")

    with client.websocket_connect(f"/v1/ws?token={creds['token']}") as ws:
        ws.send_json(
            {
                "type": "voice_turn",
                "audio_base64": _make_speech_wav_b64(),
                "mime_type": "audio/wav",
            }
        )
        turn_resp = ws.receive_json()
        assert turn_resp["type"] == "turn_response"
        assert isinstance(turn_resp.get("transcript"), str) and turn_resp["transcript"]

        # Drain trailing audio events cleanly
        while True:
            evt = ws.receive_json()
            if evt["type"] == "audio_end":
                break

    brain.memory.store.close()


def test_tier0_instant_roxy_identity_and_pure_red_theme() -> None:
    s = _settings()
    fake_llm = UIFakeLLM()
    brain = RoxyBrain(settings=s, llm_client=fake_llm)
    client = TestClient(create_app(settings=s, brain=brain))

    for query in ["Who are you?", "What's your name?", "What can you do?"]:
        res = brain.process_turn(query)
        assert res.route.tier.value == "local"
        assert res.usage.total_tokens == 0
        assert "ROXY" in res.reply_text or "Alarms" in res.reply_text
    assert fake_llm.calls == 0

    # Personal "who am i" must NOT be swallowed by ROXY self-identity handler
    me_res = brain.process_turn("who am i")
    assert me_res.route.tier.value == "local"
    assert "don't have your profile" in me_res.reply_text.lower() or "sir" in me_res.reply_text.lower()

    css = client.get("/ui/styles.css").text
    icon = client.get("/ui/icon.svg").text
    js = client.get("/ui/app.js").text
    assert "rgb(255, 0, 0)" in css
    assert "#ff0000" in icon
    assert "thinking-bubble" in css
    assert "showThinkingIndicator" in js

    brain.memory.store.close()
