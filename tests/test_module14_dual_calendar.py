"""Module 14 & Post-Module 14 Audit tests for Dual-Calendar Hub (Google + Outlook/Teams)."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.tasks.calendar_hub import (
    UnifiedCalendarHub,
    parse_availability_window,
)
from roxy.tasks.google_calendar import GoogleCalendarSyncService
from roxy.tasks.outlook_calendar import (
    OutlookCalendarSyncService,
    mask_ics_url,
    normalize_ics_url,
    parse_ics_events,
)


class DualCalFakeLLM:
    def __init__(self) -> None:
        self.calls: int = 0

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
            text="Checked your calendars, Sir.",
            model_name=model_name,
            latency_ms=5.0,
            usage=TokenUsage(20, 10, 30),
        )


class MockDualGoogleTransport:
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
        if "oauth2.googleapis.com/token" in url:
            return 200, {"access_token": "g-acc", "refresh_token": "g-ref", "expires_in": 3600}
        if "/calendars/" in url and method == "GET":
            tomorrow = (datetime.now().astimezone() + timedelta(days=1)).replace(
                hour=14, minute=0, second=0, microsecond=0
            )
            return 200, {
                "items": [
                    {
                        "id": "g1",
                        "summary": "Dinner with Sheerin",
                        "start": {"dateTime": tomorrow.isoformat()},
                        "end": {"dateTime": (tomorrow + timedelta(hours=1)).isoformat()},
                        "location": "Waterloo Uptown",
                    },
                    {
                        "id": "g2-shared",
                        "summary": "CS 794 Lecture",
                        "start": {"dateTime": (tomorrow - timedelta(hours=4)).isoformat()},
                        "end": {"dateTime": (tomorrow - timedelta(hours=2, minutes=30)).isoformat()},
                    },
                ]
            }
        return 404, {}


class MockOutlookTransport:
    def __init__(self, ics_body: str, *, fail_ics: bool = False) -> None:
        self.ics_body = ics_body
        self.fail_ics = fail_ics
        self.refresh_count = 0

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, str]:
        if url.endswith(".ics"):
            if self.fail_ics:
                return 503, "Service Unavailable"
            return 200, self.ics_body
        if "oauth2/v2.0/token" in url:
            grant = (data or {}).get("grant_type")
            if grant == "refresh_token":
                self.refresh_count += 1
            return 200, json.dumps(
                {"access_token": "ms-acc-2", "refresh_token": "ms-ref", "expires_in": 3600}
            )
        if "/me/calendarView" in url:
            tomorrow = (datetime.now(UTC) + timedelta(days=1)).replace(
                hour=15, minute=0, second=0, microsecond=0
            )
            return 200, json.dumps(
                {
                    "value": [
                        {
                            "id": "ms-evt-1",
                            "subject": "UWaterloo Lab Sync (Teams)",
                            "isCancelled": False,
                            "start": {"dateTime": tomorrow.isoformat(), "timeZone": "UTC"},
                            "end": {"dateTime": (tomorrow + timedelta(hours=1)).isoformat(), "timeZone": "UTC"},
                            "location": {"displayName": "Microsoft Teams"},
                        },
                        {
                            "id": "ms-cancelled",
                            "subject": "Cancelled Event",
                            "isCancelled": True,
                            "start": {"dateTime": tomorrow.isoformat(), "timeZone": "UTC"},
                        },
                    ]
                }
            )
        return 404, "{}"


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": ":memory:",
        "roxy_gateway_admin_key": "mod14-admin",
        "roxy_tts_provider": "mock",
        "roxy_stt_provider": "mock",
        "roxy_public_url": "https://roxy.ramprakashraja.dev",
        "roxy_scheduler_enabled": False,
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_ics_url_validation_masking_and_rrule_parsing() -> None:
    assert normalize_ics_url("webcal://outlook.office365.com/owa/cal/abc/reachcalendar.ics") == (
        "https://outlook.office365.com/owa/cal/abc/reachcalendar.ics"
    )
    masked = mask_ics_url("https://outlook.office365.com/owa/calendar/secret-guid-123/reachcalendar.ics")
    assert masked == "https://outlook.office365.com/.../*.ics"
    assert "secret-guid-123" not in (masked or "")

    for bad in (
        "",
        "http://outlook.office365.com/cal.ics",
        "file:///etc/passwd",
        "https://127.0.0.1/cal.ics",
        "https://192.168.1.50/cal.ics",
    ):
        with pytest.raises(ValueError):
            normalize_ics_url(bad)

    # RFC 5545 folded lines + Windows TZID + WEEKLY RRULE + EXDATE + STATUS:CANCELLED
    sample_ics = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:stat841-mon-wed\r\n"
        "SUMMARY:STAT 841 \r\n"
        " Lecture\r\n"
        "DTSTART;TZID=Eastern Standard Time:20261214T100000\r\n"
        "DTEND;TZID=Eastern Standard Time:20261214T112000\r\n"
        "RRULE:FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4\r\n"
        "EXDATE;TZID=Eastern Standard Time:20261216T100000\r\n"
        "LOCATION:MC 4040\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:cancelled-mtg\r\n"
        "STATUS:CANCELLED\r\n"
        "SUMMARY:Cancelled Teams Call\r\n"
        "DTSTART:20261218T150000Z\r\n"
        "DTEND:20261218T160000Z\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR"
    )
    win_start = datetime(2026, 12, 14, 0, 0, tzinfo=UTC)
    win_end = datetime(2026, 12, 26, 0, 0, tzinfo=UTC)
    parsed = parse_ics_events(sample_ics, window_start=win_start, window_end=win_end)
    # 4 weekly occurrences minus 1 EXDATE = 3 events; cancelled excluded; folded summary unfolded cleanly
    assert len(parsed) == 3
    assert all(ev.title == "STAT 841 Lecture" for ev in parsed)
    assert all(ev.location == "MC 4040" for ev in parsed)


def test_dual_calendar_ics_sync_dedup_tier0_and_partial_error_resilience() -> None:
    tomorrow_local = (datetime.now().astimezone() + timedelta(days=1)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    tomorrow_utc = tomorrow_local.astimezone(UTC)
    outlook_ics = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "BEGIN:VEVENT",
            "UID:uw-cs794-shared",
            "SUMMARY:CS 794 Lecture",
            f"DTSTART:{tomorrow_utc.strftime('%Y%m%dT%H%M%SZ')}",
            f"DTEND:{(tomorrow_utc + timedelta(minutes=90)).strftime('%Y%m%dT%H%M%SZ')}",
            "LOCATION:DC 1351",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "UID:uw-gsa-teams",
            "SUMMARY:Math GSA Teams Meeting",
            f"DTSTART:{(tomorrow_utc + timedelta(hours=7)).strftime('%Y%m%dT%H%M%SZ')}",
            f"DTEND:{(tomorrow_utc + timedelta(hours=8)).strftime('%Y%m%dT%H%M%SZ')}",
            "LOCATION:Microsoft Teams",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )

    s = _settings(roxy_google_client_id="g-id", roxy_google_client_secret="g-sec")
    llm = DualCalFakeLLM()
    brain = RoxyBrain(settings=s, llm_client=llm)
    gcal = GoogleCalendarSyncService(
        brain.memory,
        brain.tasks,
        client_id="g-id",
        client_secret="g-sec",
        redirect_uri=s.resolved_google_redirect_uri,
        transport=MockDualGoogleTransport(),
    )
    # Seed connected Google tokens cleanly
    gcal._save_tokens({"access_token": "g-acc", "refresh_token": "g-ref", "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat()})
    outlook_transport = MockOutlookTransport(outlook_ics)
    outlook = OutlookCalendarSyncService(
        brain.memory,
        brain.tasks,
        transport=outlook_transport,
    )
    app = create_app(settings=s, brain=brain, calendar_service=gcal, outlook_service=outlook)
    client = TestClient(app)
    admin_hdrs = {"X-Admin-Key": "mod14-admin"}

    # Pair phone to test UI / Tier 0 chat
    reg = client.post(
        "/v1/devices/register",
        headers=admin_hdrs,
        json={"device_id": "s26-cal", "device_name": "Samsung S26 Ultra", "device_type": "samsung-s26-ultra", "room": "bedroom"},
    )
    assert reg.status_code == 201
    phone_hdrs = {"Authorization": f"Bearer {reg.json()['bearer_token']}"}

    # Connect Waterloo Outlook .ics via endpoint -> auto-syncs immediately
    ics_res = client.post(
        "/v1/calendar/outlook/ics",
        headers=phone_hdrs,
        json={"ics_url": "webcal://outlook.office365.com/owa/calendar/uwaterloo-secret/reachcalendar.ics"},
    )
    assert ics_res.status_code == 200
    assert ics_res.json()["connected"] is True
    assert ics_res.json()["mode"] == "ics_feed"
    assert ics_res.json()["synced_count"] == 2
    assert "uwaterloo-secret" not in (ics_res.json()["ics_url_masked"] or "")

    # Unified sync pulls Google (2) + Outlook (2)
    sync_all = client.post("/v1/calendar/sync", headers=phone_hdrs)
    assert sync_all.status_code == 200
    assert sync_all.json()["google_synced"] == 2
    assert sync_all.json()["outlook_synced"] == 2

    # Availability endpoint merges mirrored "CS 794 Lecture" -> 3 distinct events tomorrow
    avail = client.get("/v1/calendar/availability?date_or_range=tomorrow", headers=phone_hdrs)
    assert avail.status_code == 200
    body = avail.json()
    assert body["is_free"] is False
    assert body["event_count"] == 3
    sources_map = {ev["title"]: ev["source"] for ev in body["events"]}
    assert sources_map["CS 794 Lecture"] == "Google + Outlook/Teams"
    assert sources_map["Dinner with Sheerin"] == "Google"
    assert sources_map["Math GSA Teams Meeting"] == "Outlook/Teams"

    # Zero-token Tier 0 natural language questions ("Am I free tomorrow?", "Am I free in 2026-12-29?")
    llm_calls_before = llm.calls
    q_busy = client.post(
        "/v1/chat",
        headers=phone_hdrs,
        json={"text": "Am I free tomorrow?", "device_id": "s26-cal", "device_type": "samsung-s26-ultra", "room": "bedroom"},
    )
    assert q_busy.status_code == 200
    assert q_busy.json()["route_tier"] == "local"
    assert "CS 794 Lecture" in q_busy.json()["reply_text"]
    assert "Math GSA Teams Meeting" in q_busy.json()["reply_text"]

    q_free = client.post(
        "/v1/chat",
        headers=phone_hdrs,
        json={"text": "Do I have any work on 2026-12-29?", "device_id": "s26-cal", "device_type": "samsung-s26-ultra", "room": "bedroom"},
    )
    assert q_free.status_code == 200
    assert q_free.json()["route_tier"] == "local"
    assert "free" in q_free.json()["reply_text"].lower()
    assert llm.calls == llm_calls_before

    # UI bootstrap returns unified calendar status + merged events
    boot = client.get("/v1/ui/bootstrap", headers=phone_hdrs).json()
    assert boot["calendar"]["google"]["connected"] is True
    assert boot["calendar"]["outlook"]["connected"] is True
    assert any(ev["source"] == "Outlook/Teams" for ev in boot["events"])

    # Partial failure tolerance: Outlook 503 does not break Google sync or availability
    outlook_transport.fail_ics = True
    hub = UnifiedCalendarHub(brain.tasks, google=gcal, outlook=outlook)
    partial = hub.check_availability("tomorrow", sync_first=True)
    assert partial["sync_errors"].get("outlook")
    assert partial["event_count"] >= 2

    # Disconnect Outlook ICS removes m365-ics-* events cleanly
    disc = client.delete("/v1/calendar/outlook/ics", headers=phone_hdrs)
    assert disc.status_code == 200
    assert disc.json()["disconnected"] is True
    assert disc.json()["removed_events"] == 2
    brain.memory.store.close()


def test_outlook_graph_oauth_flow_and_date_window_parser() -> None:
    s = _settings(
        roxy_outlook_client_id="ms-cid",
        roxy_outlook_client_secret="ms-csec",
        roxy_outlook_tenant_id="common",
    )
    brain = RoxyBrain(settings=s, llm_client=DualCalFakeLLM())
    transport = MockOutlookTransport("")
    outlook = OutlookCalendarSyncService(
        brain.memory,
        brain.tasks,
        client_id="ms-cid",
        client_secret="ms-csec",
        tenant_id="common",
        redirect_uri=s.resolved_outlook_redirect_uri,
        transport=transport,
    )
    app = create_app(settings=s, brain=brain, outlook_service=outlook)
    client = TestClient(app)
    admin_hdrs = {"X-Admin-Key": "mod14-admin"}

    start_res = client.get("/v1/calendar/outlook/oauth/start", headers=admin_hdrs)
    assert start_res.status_code == 200
    auth_url = start_res.json()["auth_url"]
    assert "login.microsoftonline.com/common" in auth_url
    state = auth_url.split("state=")[1].split("&")[0]

    assert client.get("/v1/calendar/outlook/oauth/callback?code=c&state=bad").status_code == 400
    ok_cb = client.get(f"/v1/calendar/outlook/oauth/callback?code=ms-code&state={state}")
    assert ok_cb.status_code == 200
    assert "Outlook / Teams Calendar Connected" in ok_cb.text
    assert outlook.status_dict()["mode"] == "graph_oauth"

    # Force expired token -> auto refreshes via refresh_token
    saved = outlook._load_oauth_pref()
    saved["expires_at"] = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    brain.memory.save_preference("outlook_calendar_oauth_v1", saved, category="calendar")
    sync_res = client.post("/v1/calendar/sync", headers=admin_hdrs)
    assert sync_res.status_code == 200
    assert sync_res.json()["outlook_synced"] == 1
    assert transport.refresh_count == 1

    # Date parser sanity checks (Wednesday -> Friday / next week / Month Day)
    wed = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
    fri_s, fri_e, fri_lbl = parse_availability_window("Friday", now=wed)
    assert fri_s.day == 18 and fri_e.day == 19 and "Friday" in fri_lbl
    nw_s, nw_e, _ = parse_availability_window("next week", now=wed)
    assert (nw_e - nw_s).days == 7 and nw_s.weekday() == 0
    dec_s, dec_e, _ = parse_availability_window("Dec 25", now=wed)
    assert dec_s.month == 12 and dec_s.day == 25 and dec_e.day == 26
    brain.memory.store.close()
