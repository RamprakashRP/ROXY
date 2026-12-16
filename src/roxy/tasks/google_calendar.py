"""Live Google Calendar OAuth2 sync service using lightweight httpx calls."""

import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx

from roxy.memory.manager import MemoryManager
from roxy.tasks.store import CalendarEventRecord, DailyTaskStore

GOOGLE_OAUTH_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"
CALENDAR_PREF_KEY = "google_calendar_oauth_v1"
CALENDAR_SCOPES = "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.readonly"


class CalendarHttpTransport(Protocol):
    """HTTP transport abstraction so Google OAuth/Calendar tests run offline safely."""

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
        ...


class HttpxCalendarTransport:
    """Default httpx-backed synchronous HTTP transport for Google OAuth & Calendar."""

    def __init__(self, *, timeout_seconds: float = 12.0) -> None:
        self.timeout_seconds = timeout_seconds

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
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.request(
                method,
                url,
                headers=headers,
                params=params,
                data=data,
                json=json_body,
            )
            payload = resp.json() if resp.content else {}
            return resp.status_code, payload


def _parse_google_dt(raw_block: dict[str, Any] | None) -> datetime | None:
    """Parse Google Calendar `start` or `end` object (`dateTime` or all-day `date`)."""
    if not raw_block:
        return None
    dt_str = raw_block.get("dateTime")
    if isinstance(dt_str, str) and dt_str.strip():
        dt = datetime.fromisoformat(dt_str.strip())
        return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    date_str = raw_block.get("date")
    if isinstance(date_str, str) and date_str.strip():
        return datetime.fromisoformat(f"{date_str.strip()}T09:00:00+00:00")
    return None


class GoogleCalendarSyncService:
    """Coordinates Google Calendar OAuth2 consent, token refresh, and two-way sync."""

    def __init__(
        self,
        memory: MemoryManager,
        task_store: DailyTaskStore,
        *,
        client_id: str | None,
        client_secret: str | None,
        redirect_uri: str,
        calendar_id: str = "primary",
        transport: CalendarHttpTransport | None = None,
    ) -> None:
        self.memory = memory
        self.task_store = task_store
        self.client_id = client_id.strip() if client_id else None
        self.client_secret = client_secret.strip() if client_secret else None
        self.redirect_uri = redirect_uri.strip()
        self.calendar_id = calendar_id.strip() or "primary"
        self.transport: CalendarHttpTransport = transport or HttpxCalendarTransport()
        self._pending_state: str | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def _load_tokens(self) -> dict[str, Any]:
        raw = self.memory.load_preference(CALENDAR_PREF_KEY)
        return dict(raw) if isinstance(raw, dict) else {}

    def _save_tokens(self, tokens: dict[str, Any]) -> None:
        self.memory.save_preference(CALENDAR_PREF_KEY, tokens, category="calendar")

    @property
    def is_connected(self) -> bool:
        tokens = self._load_tokens()
        return bool(tokens.get("access_token") or tokens.get("refresh_token"))

    def status_dict(self) -> dict[str, Any]:
        tokens = self._load_tokens()
        return {
            "configured": self.is_configured,
            "connected": self.is_connected,
            "calendar_id": self.calendar_id,
            "redirect_uri": self.redirect_uri,
            "last_synced_at": tokens.get("last_synced_at"),
        }

    def build_auth_url(self) -> str:
        """Generate a CSRF-protected Google OAuth2 authorization URL."""
        if not self.is_configured:
            raise ValueError(
                "Google Calendar OAuth is not configured (set ROXY_GOOGLE_CLIENT_ID and ROXY_GOOGLE_CLIENT_SECRET)."
            )
        state = secrets.token_urlsafe(24)
        self._pending_state = state
        params = urlencode(
            {
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "response_type": "code",
                "scope": CALENDAR_SCOPES,
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
            }
        )
        return f"{GOOGLE_OAUTH_AUTH_URL}?{params}"

    def exchange_code(self, *, code: str, state: str) -> dict[str, Any]:
        """Validate OAuth state, exchange authorization code for tokens, and persist."""
        if not self.is_configured:
            raise ValueError("Google Calendar OAuth is not configured")
        if not self._pending_state or not state or not hmac.compare_digest(self._pending_state, state):
            raise ValueError("Invalid or expired OAuth state")
        self._pending_state = None

        status_code, data = self.transport.request(
            "POST",
            GOOGLE_OAUTH_TOKEN_URL,
            data={
                "code": code.strip(),
                "client_id": self.client_id or "",
                "client_secret": self.client_secret or "",
                "redirect_uri": self.redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if status_code >= 400 or "access_token" not in data:
            err = data.get("error_description") or data.get("error") or f"HTTP {status_code}"
            raise RuntimeError(f"Google token exchange failed: {err}")

        expires_in = int(data.get("expires_in", 3600))
        expires_at = (datetime.now(UTC) + timedelta(seconds=max(60, expires_in - 60))).isoformat()
        existing = self._load_tokens()
        token_record = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token") or existing.get("refresh_token"),
            "expires_at": expires_at,
            "last_synced_at": existing.get("last_synced_at"),
        }
        self._save_tokens(token_record)
        return {"connected": True, "has_refresh_token": bool(token_record["refresh_token"])}

    def _ensure_access_token(self) -> str:
        tokens = self._load_tokens()
        access_token = tokens.get("access_token")
        expires_at_raw = tokens.get("expires_at")
        needs_refresh = not access_token
        if isinstance(expires_at_raw, str):
            try:
                exp = datetime.fromisoformat(expires_at_raw)
                if datetime.now(UTC) >= exp:
                    needs_refresh = True
            except ValueError:
                needs_refresh = True

        if not needs_refresh and isinstance(access_token, str):
            return access_token

        refresh_token = tokens.get("refresh_token")
        if not refresh_token or not self.is_configured:
            raise ValueError("Google Calendar session expired; reconnect via /v1/calendar/oauth/start.")

        status_code, data = self.transport.request(
            "POST",
            GOOGLE_OAUTH_TOKEN_URL,
            data={
                "client_id": self.client_id or "",
                "client_secret": self.client_secret or "",
                "refresh_token": str(refresh_token),
                "grant_type": "refresh_token",
            },
        )
        if status_code >= 400 or "access_token" not in data:
            raise RuntimeError(f"Google token refresh failed: HTTP {status_code}")

        expires_in = int(data.get("expires_in", 3600))
        tokens["access_token"] = data["access_token"]
        tokens["expires_at"] = (
            datetime.now(UTC) + timedelta(seconds=max(60, expires_in - 60))
        ).isoformat()
        self._save_tokens(tokens)
        return str(tokens["access_token"])

    def sync_upcoming_events(self, *, max_results: int = 20) -> list[CalendarEventRecord]:
        """Pull upcoming Google Calendar events into local `DailyTaskStore` cleanly."""
        token = self._ensure_access_token()
        now_iso = datetime.now(UTC).isoformat()
        status_code, data = self.transport.request(
            "GET",
            f"{GOOGLE_CALENDAR_API_BASE}/calendars/{self.calendar_id}/events",
            headers={"Authorization": f"Bearer {token}"},
            params={
                "timeMin": now_iso,
                "maxResults": max(1, min(100, max_results)),
                "singleEvents": "true",
                "orderBy": "startTime",
            },
        )
        if status_code >= 400:
            raise RuntimeError(f"Google Calendar fetch failed: HTTP {status_code}")

        synced: list[CalendarEventRecord] = []
        for item in data.get("items", []):
            raw_id = item.get("id")
            if not raw_id:
                continue
            start_dt = _parse_google_dt(item.get("start"))
            if start_dt is None:
                continue
            end_dt = _parse_google_dt(item.get("end"))
            title = str(item.get("summary") or "Untitled Event").strip()
            rec = self.task_store.upsert_calendar_event(
                event_id=f"gcal-{raw_id}",
                title=title,
                start_at=start_dt,
                end_at=end_dt,
                location=item.get("location"),
                notes=item.get("description"),
            )
            synced.append(rec)

        tokens = self._load_tokens()
        tokens["last_synced_at"] = datetime.now(UTC).isoformat()
        self._save_tokens(tokens)
        return synced

    def create_remote_event(
        self,
        *,
        title: str,
        start_at: datetime,
        end_at: datetime | None = None,
        location: str | None = None,
        notes: str | None = None,
    ) -> CalendarEventRecord:
        """Create an event on Google Calendar and mirror it locally."""
        token = self._ensure_access_token()
        end_dt = end_at or (start_at + timedelta(hours=1))
        body: dict[str, Any] = {
            "summary": title,
            "start": {"dateTime": start_at.astimezone(UTC).isoformat()},
            "end": {"dateTime": end_dt.astimezone(UTC).isoformat()},
        }
        if location:
            body["location"] = location
        if notes:
            body["description"] = notes

        status_code, created = self.transport.request(
            "POST",
            f"{GOOGLE_CALENDAR_API_BASE}/calendars/{self.calendar_id}/events",
            headers={"Authorization": f"Bearer {token}"},
            json_body=body,
        )
        if status_code >= 400 or not created.get("id"):
            raise RuntimeError(f"Google Calendar create failed: HTTP {status_code}")

        return self.task_store.upsert_calendar_event(
            event_id=f"gcal-{created['id']}",
            title=title,
            start_at=start_at,
            end_at=end_dt,
            location=location,
            notes=notes,
        )
