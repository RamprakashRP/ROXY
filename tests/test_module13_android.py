"""Module 13 & Post-Module 13 Audit tests for Android TWA, Asset Links, Shortcuts, and S26 Poll."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.tasks.watchdog import InactivityWatchdog


class AndroidFakeLLM:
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
            text="Ready on your S26 Ultra, Sir.",
            model_name=model_name,
            latency_ms=4.0,
            usage=TokenUsage(10, 5, 15),
        )


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": ":memory:",
        "roxy_gateway_admin_key": "mod13-admin",
        "roxy_tts_provider": "mock",
        "roxy_stt_provider": "mock",
        "roxy_scheduler_enabled": False,
        "roxy_public_url": "https://roxy.ramprakashraja.dev",
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_digital_asset_links_and_rate_limit_exemption() -> None:
    s_empty = _settings(roxy_rate_limit_per_minute=2, roxy_android_sha256_fingerprints=[])
    brain = RoxyBrain(settings=s_empty, llm_client=AndroidFakeLLM())
    client = TestClient(create_app(settings=s_empty, brain=brain))

    for _ in range(4):
        r = client.get("/.well-known/assetlinks.json")
        assert r.status_code == 200
        assert r.json() == []
    brain.memory.store.close()

    fp = "aa:bb:cc:dd:ee:ff"
    s_fp = _settings(
        roxy_android_package_name="dev.ramprakashraja.roxy",
        roxy_android_sha256_fingerprints=[fp],
    )
    brain2 = RoxyBrain(settings=s_fp, llm_client=AndroidFakeLLM())
    client2 = TestClient(create_app(settings=s_fp, brain=brain2))
    res = client2.get("/.well-known/assetlinks.json")
    assert res.status_code == 200
    payload = res.json()
    assert len(payload) == 1
    assert payload[0]["relation"] == ["delegate_permission/common.handle_all_urls"]
    assert payload[0]["target"]["package_name"] == "dev.ramprakashraja.roxy"
    assert payload[0]["target"]["sha256_cert_fingerprints"] == [fp.upper()]
    brain2.memory.store.close()


def test_companion_config_pwa_shortcuts_and_twa_manifest() -> None:
    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=AndroidFakeLLM())
    client = TestClient(create_app(settings=s, brain=brain))

    assert client.get("/v1/android/companion-config").status_code == 401
    cfg_res = client.get("/v1/android/companion-config", headers={"X-Admin-Key": "mod13-admin"})
    assert cfg_res.status_code == 200
    cfg = cfg_res.json()
    assert cfg["package_name"] == "dev.ramprakashraja.roxy"
    assert cfg["deep_links"]["voice_listen"] == "https://roxy.ramprakashraja.dev/ui/?action=listen"
    assert cfg["deep_links"]["crimson_hud"] == "https://roxy.ramprakashraja.dev/ui/?action=hud"

    manifest = client.get("/ui/manifest.webmanifest").json()
    urls = [sc["url"] for sc in manifest.get("shortcuts", [])]
    assert "/ui/?action=listen" in urls
    assert "/ui/?action=hud" in urls
    assert "/ui/?action=briefing" in urls
    icon_sizes = {ic["sizes"] for ic in manifest.get("icons", [])}
    assert {"192x192", "512x512"}.issubset(icon_sizes)
    assert client.get("/ui/icon-192.png").status_code == 200
    assert client.get("/ui/icon-512.png").status_code == 200

    js = client.get("/ui/app.js").text
    assert "handleLaunchAction" in js

    twa = json.loads(Path("android/twa/twa-manifest.json").read_text(encoding="utf-8"))
    assert twa["packageId"] == "dev.ramprakashraja.roxy"
    assert twa["host"] == "roxy.ramprakashraja.dev"
    assert twa["startUrl"] == "/ui/"

    brain.memory.store.close()


def test_s26_ultra_poll_pops_actions_at_zero_llm_cost_without_resetting_watchdog() -> None:
    s = _settings()
    llm = AndroidFakeLLM()
    brain = RoxyBrain(settings=s, llm_client=llm)
    wd = InactivityWatchdog(brain.memory, alert_email_to="rp@example.com", threshold_days=6.0)
    app = create_app(settings=s, brain=brain, watchdog_service=wd)
    client = TestClient(app)

    assert client.get("/v1/bridges/s26-ultra/poll").status_code == 401

    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "mod13-admin"},
        json={
            "device_id": "s26-ultra",
            "device_name": "Samsung S26 Ultra",
            "device_type": "samsung-s26-ultra",
            "room": "bedroom",
        },
    )
    token = reg.json()["bearer_token"]
    hdrs = {"Authorization": f"Bearer {token}"}

    # Queue notification and confirmed phone call action, then simulate 6.5 days idle
    client.post(
        "/v1/notifications/push",
        headers={"X-Admin-Key": "mod13-admin"},
        json={"target_device_id": "s26-ultra", "title": "Alarm", "message": "Wake up!", "urgency": "high"},
    )
    brain.tasks.queue_device_action(
        action_type="phone_call",
        target_device_type="samsung-s26-ultra",
        payload={"contact_name": "Mom", "relationship": "mother"},
    )
    wd.record_activity("last_chat", now=datetime.now(UTC) - timedelta(days=6, hours=12))

    poll = client.get("/v1/bridges/s26-ultra/poll", headers=hdrs)
    assert poll.status_code == 200
    body = poll.json()
    assert len(body["pending_notifications"]) == 1
    assert len(body["queued_phone_actions"]) == 1
    assert body["queued_phone_actions"][0]["payload"]["contact_name"] == "Mom"
    assert llm.calls == 0

    # Background S26 poll must NOT reset inactivity watchdog
    st = client.get("/v1/watchdog/status", headers=hdrs).json()
    assert st["idle_days"] >= 6.4

    # Polling again returns empty queues cleanly
    poll2 = client.get("/v1/bridges/s26-ultra/poll", headers=hdrs).json()
    assert poll2["pending_notifications"] == []
    assert poll2["queued_phone_actions"] == []

    brain.memory.store.close()
