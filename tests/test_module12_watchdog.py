"""Module 12 & Post-Module 12 Audit tests for Cloud Cost Guard & Inactivity Email Watchdog."""

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.tasks.watchdog import InactivityWatchdog


class WatchdogFakeLLM:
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
        return LLMResponse(
            text="Still watching your cloud bill, Sir.",
            model_name=model_name,
            latency_ms=4.0,
            usage=TokenUsage(10, 5, 15),
        )


class FakeEmailTransport:
    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def send_email(self, *, to_addr: str, subject: str, body: str) -> None:
        self.sent.append({"to": to_addr, "subject": subject, "body": body})


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": ":memory:",
        "roxy_gateway_admin_key": "wd-admin",
        "roxy_tts_provider": "mock",
        "roxy_stt_provider": "mock",
        "roxy_scheduler_enabled": False,
        "roxy_public_url": "https://roxy.ramprakashraja.dev",
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_watchdog_threshold_cooldown_reset_and_unconfigured_safety() -> None:
    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=WatchdogFakeLLM())

    # Unconfigured transport never crashes
    unconf = InactivityWatchdog(brain.memory, alert_email_to=None, threshold_days=6.0)
    t0 = datetime.now(UTC)
    unconf.record_activity("test", now=t0 - timedelta(days=10))
    res_unconf = unconf.evaluate_and_notify(now=t0)
    assert res_unconf.alert_sent is False
    assert res_unconf.reason == "email_not_configured"

    # Configured watchdog: below threshold -> no email
    mailer = FakeEmailTransport()
    wd = InactivityWatchdog(
        brain.memory,
        alert_email_to="rp@example.com",
        threshold_days=6.0,
        cooldown_hours=72.0,
        public_url="https://roxy.ramprakashraja.dev",
        email_transport=mailer,
    )
    wd.record_activity("chat", now=t0 - timedelta(days=3))
    r1 = wd.evaluate_and_notify(now=t0)
    assert r1.alert_sent is False
    assert r1.reason == "active_within_threshold"

    # Cross 6.5 days idle -> sends exactly 1 email mentioning Azure cleanup
    r2 = wd.evaluate_and_notify(now=t0 + timedelta(days=3, hours=12))
    assert r2.alert_sent is True
    assert r2.alerts_sent_count == 1
    assert len(mailer.sent) == 1
    assert "Personal_AI" in mailer.sent[0]["body"]
    assert "roxy-ip" in mailer.sent[0]["body"]
    assert "roxy.ramprakashraja.dev" in mailer.sent[0]["body"]

    # Immediate re-check inside 72h cooldown does NOT spam extra emails
    r3 = wd.evaluate_and_notify(now=t0 + timedelta(days=4))
    assert r3.alert_sent is False
    assert r3.reason == "cooldown_active"
    assert len(mailer.sent) == 1

    # User returns -> resets alert lock so next idle week can alert again
    later = t0 + timedelta(days=5)
    wd.record_activity("turn", now=later)
    r4 = wd.evaluate_and_notify(now=later + timedelta(days=7))
    assert r4.alert_sent is True
    assert r4.alerts_sent_count == 2
    assert len(mailer.sent) == 2

    brain.memory.store.close()


def test_gateway_activity_tracking_ignores_health_pollers_and_401() -> None:
    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=WatchdogFakeLLM())
    mailer = FakeEmailTransport()
    wd = InactivityWatchdog(
        brain.memory,
        alert_email_to="rp@example.com",
        threshold_days=6.0,
        email_transport=mailer,
    )
    # Seed activity 6.5 days ago
    stale_time = datetime.now(UTC) - timedelta(days=6, hours=12)
    wd.record_activity("old_turn", now=stale_time)

    client = TestClient(create_app(settings=s, brain=brain, watchdog_service=wd))
    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "wd-admin"},
        json={
            "device_id": "s26-wd",
            "device_name": "S26",
            "device_type": "samsung-s26-ultra",
            "room": "bedroom",
        },
    )
    token = reg.json()["bearer_token"]
    dev_hdrs = {"Authorization": f"Bearer {token}"}
    # Restore stale timestamp after registration so we isolate pollers vs real user turns
    wd.record_activity("old_turn", now=stale_time)

    # /health, unauth 401 /v1/chat, pending poll, actions poll, watchdog status must NOT reset timer
    assert client.get("/health").status_code == 200
    assert client.post("/v1/chat", json={"text": "hi"}).status_code == 401
    assert client.get("/v1/notifications/pending", headers=dev_hdrs).status_code == 200
    assert client.get("/v1/devices/google-android-tv/actions", headers=dev_hdrs).status_code == 200
    st = client.get("/v1/watchdog/status", headers=dev_hdrs)
    assert st.status_code == 200
    assert st.json()["idle_days"] >= 6.4

    # Watchdog check rejects missing admin key, works with admin key
    assert client.post("/v1/watchdog/check").status_code == 401
    chk = client.post("/v1/watchdog/check", headers={"X-Admin-Key": "wd-admin"})
    assert chk.status_code == 200
    assert chk.json()["alert_sent"] is True
    assert len(mailer.sent) == 1

    # Force flag sends a test alert regardless of cooldown
    forced = client.post("/v1/watchdog/check?force=true", headers={"X-Admin-Key": "wd-admin"})
    assert forced.status_code == 200
    assert forced.json()["reason"] == "forced_test_alert"
    assert len(mailer.sent) == 2

    # Real authenticated user chat turn resets idle_days back near 0
    chat = client.post("/v1/chat", headers=dev_hdrs, json={"text": "hi"})
    assert chat.status_code == 200
    st_after = client.get("/v1/watchdog/status", headers=dev_hdrs).json()
    assert st_after["idle_days"] < 0.01

    brain.memory.store.close()


def test_lifespan_background_loop_runs_inactivity_watchdog() -> None:
    s = _settings(roxy_scheduler_enabled=True, roxy_scheduler_interval_seconds=0.05)
    brain = RoxyBrain(settings=s, llm_client=WatchdogFakeLLM())
    mailer = FakeEmailTransport()
    wd = InactivityWatchdog(
        brain.memory,
        alert_email_to="rp@example.com",
        threshold_days=6.0,
        email_transport=mailer,
    )
    wd.record_activity("old_turn", now=datetime.now(UTC) - timedelta(days=7))

    app = create_app(settings=s, brain=brain, watchdog_service=wd)
    with TestClient(app):
        time.sleep(0.18)

    assert len(mailer.sent) == 1
    brain.memory.store.close()
