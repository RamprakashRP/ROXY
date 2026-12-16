"""Module 11 & Post-Module 11 Audit tests for domain config, scheduler worker, and Google Calendar OAuth."""

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.tasks.google_calendar import GoogleCalendarSyncService


class GoLiveFakeLLM:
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
            text="Online at roxy.ramprakashraja.dev, Sir.",
            model_name=model_name,
            latency_ms=4.0,
            usage=TokenUsage(12, 6, 18),
        )


class MockCalendarTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.refresh_count = 0
        self.created_bodies: list[dict[str, Any]] = []

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append((method, url))
        if "oauth2.googleapis.com/token" in url:
            grant = (data or {}).get("grant_type")
            if grant == "authorization_code":
                return 200, {
                    "access_token": "acc-initial-1",
                    "refresh_token": "ref-secret-1",
                    "expires_in": 3600,
                }
            if grant == "refresh_token":
                self.refresh_count += 1
                return 200, {
                    "access_token": f"acc-refreshed-{self.refresh_count}",
                    "expires_in": 3600,
                }
        if method == "GET" and "/events" in url:
            future = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
            future_end = (datetime.now(UTC) + timedelta(hours=4)).isoformat()
            tomorrow_date = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
            return 200, {
                "items": [
                    {
                        "id": "g1",
                        "summary": "CS 794 Lecture",
                        "location": "MC 4041",
                        "start": {"dateTime": future},
                        "end": {"dateTime": future_end},
                    },
                    {
                        "id": "g2",
                        "summary": "Waterloo Co-op Deadline",
                        "start": {"date": tomorrow_date},
                        "end": {"date": tomorrow_date},
                    },
                ]
            }
        if method == "POST" and "/events" in url:
            self.created_bodies.append(json_body or {})
            return 200, {"id": "created-99", **(json_body or {})}
        return 404, {}


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": ":memory:",
        "roxy_gateway_admin_key": "mod11-admin",
        "roxy_tts_provider": "mock",
        "roxy_stt_provider": "mock",
        "roxy_public_url": "https://roxy.ramprakashraja.dev/",
        "roxy_scheduler_enabled": False,
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_public_url_configures_cors_and_google_redirect_uri() -> None:
    s = _settings(roxy_allowed_origins=["http://localhost:3000/"])
    assert s.effective_allowed_origins == [
        "http://localhost:3000",
        "https://roxy.ramprakashraja.dev",
    ]
    assert s.resolved_google_redirect_uri == "https://roxy.ramprakashraja.dev/v1/calendar/oauth/callback"


def test_background_scheduler_lifespan_worker_pushes_due_alarm() -> None:
    s = _settings(roxy_scheduler_enabled=True, roxy_scheduler_interval_seconds=0.05)
    brain = RoxyBrain(settings=s, llm_client=GoLiveFakeLLM())
    app = create_app(settings=s, brain=brain)

    with TestClient(app) as client:
        reg = client.post(
            "/v1/devices/register",
            headers={"X-Admin-Key": "mod11-admin"},
            json={
                "device_id": "s26-live",
                "device_name": "Samsung S26 Ultra",
                "device_type": "samsung-s26-ultra",
                "room": "bedroom",
            },
        )
        assert reg.status_code == 201
        token = reg.json()["bearer_token"]

        # Create a past-due alarm and wait briefly for lifespan worker tick (no manual /tick call)
        brain.tasks.create_reminder(
            kind="alarm",
            title="Auto-tick wake check",
            trigger_at=datetime.now(UTC) - timedelta(seconds=2),
            target_device_id="s26-live",
        )
        time.sleep(0.18)

        pending = client.get(
            "/v1/notifications/pending",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert pending.status_code == 200
        items = pending.json()
        assert len(items) == 1
        assert "Auto-tick wake check" in items[0]["message"]

    brain.memory.store.close()


def test_google_calendar_oauth_csrf_refresh_sync_and_dedup() -> None:
    s = _settings(
        roxy_google_client_id="client-123",
        roxy_google_client_secret="secret-xyz",
    )
    brain = RoxyBrain(settings=s, llm_client=GoLiveFakeLLM())
    transport = MockCalendarTransport()
    cal = GoogleCalendarSyncService(
        brain.memory,
        brain.tasks,
        client_id=s.roxy_google_client_id,
        client_secret="secret-xyz",
        redirect_uri=s.resolved_google_redirect_uri,
        transport=transport,
    )
    app = create_app(settings=s, brain=brain, calendar_service=cal)
    client = TestClient(app)
    admin_hdrs = {"X-Admin-Key": "mod11-admin"}

    # Start OAuth
    start_res = client.get("/v1/calendar/oauth/start", headers=admin_hdrs)
    assert start_res.status_code == 200
    auth_url = start_res.json()["auth_url"]
    assert "roxy.ramprakashraja.dev" in auth_url
    state = auth_url.split("state=")[1].split("&")[0]

    # Reject mismatched CSRF state
    bad_cb = client.get("/v1/calendar/oauth/callback?code=abc&state=wrong-state")
    assert bad_cb.status_code == 400

    # Accept valid callback
    ok_cb = client.get(f"/v1/calendar/oauth/callback?code=auth-code-1&state={state}")
    assert ok_cb.status_code == 200
    assert "Connected" in ok_cb.text
    assert cal.status_dict()["connected"] is True

    # Sync twice -> upserts cleanly with zero duplicates
    sync1 = client.post("/v1/calendar/sync", headers=admin_hdrs)
    assert sync1.status_code == 200
    assert sync1.json()["synced_count"] == 2
    sync2 = client.post("/v1/calendar/sync", headers=admin_hdrs)
    assert sync2.status_code == 200
    assert len(brain.tasks.list_upcoming_events(limit=20)) == 2

    # Force expired access token -> automatically refreshes via refresh_token
    saved = cal._load_tokens()
    saved["expires_at"] = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    cal._save_tokens(saved)
    created = cal.create_remote_event(
        title="Team Sync",
        start_at=datetime.now(UTC) + timedelta(hours=6),
    )
    assert created.id == "gcal-created-99"
    assert transport.refresh_count == 1
    assert len(brain.tasks.list_upcoming_events(limit=20)) == 3

    brain.memory.store.close()


def test_unconfigured_calendar_returns_400_cleanly() -> None:
    s = _settings(roxy_google_client_id=None, roxy_google_client_secret=None)
    brain = RoxyBrain(settings=s, llm_client=GoLiveFakeLLM())
    client = TestClient(create_app(settings=s, brain=brain))
    admin_hdrs = {"X-Admin-Key": "mod11-admin"}

    status_res = client.get("/v1/calendar/status", headers=admin_hdrs)
    assert status_res.status_code == 200
    assert status_res.json()["configured"] is False

    start_res = client.get("/v1/calendar/oauth/start", headers=admin_hdrs)
    assert start_res.status_code == 400
    sync_res = client.post("/v1/calendar/sync", headers=admin_hdrs)
    assert sync_res.status_code == 400

    brain.memory.store.close()


def test_sqlite_delete_journal_mode_for_azure_files(tmp_path: Path) -> None:
    db_file = tmp_path / "roxy_smb.db"
    s = _settings(roxy_memory_db_path=str(db_file), roxy_sqlite_journal_mode="DELETE")
    brain = RoxyBrain(settings=s, llm_client=GoLiveFakeLLM())
    mode_row = brain.memory.store._conn.execute("PRAGMA journal_mode;").fetchone()
    assert mode_row is not None and str(mode_row[0]).lower() == "delete"
    brain.memory.store.close()
