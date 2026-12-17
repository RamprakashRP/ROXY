"""Microsoft Outlook / Teams Calendar connector (ICS feed + Microsoft Graph OAuth2)."""

import hmac
import ipaddress
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo

import httpx

from roxy.memory.manager import MemoryManager
from roxy.tasks.store import CalendarEventRecord, DailyTaskStore

MS_GRAPH_BASE = "https://graph.microsoft.com/v1.0"
MS_CALENDAR_SCOPES = "offline_access User.Read Calendars.ReadWrite"
OUTLOOK_OAUTH_PREF_KEY = "outlook_calendar_oauth_v1"
OUTLOOK_ICS_PREF_KEY = "outlook_calendar_ics_v1"

# Microsoft Outlook .ics files frequently emit Windows timezone names in TZID.
WINDOWS_TZ_TO_IANA: dict[str, str] = {
    "Eastern Standard Time": "America/Toronto",
    "US Eastern Standard Time": "America/Indiana/Indianapolis",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "Pacific Standard Time": "America/Los_Angeles",
    "UTC": "UTC",
    "Coordinated Universal Time": "UTC",
    "India Standard Time": "Asia/Kolkata",
    "GMT Standard Time": "Europe/London",
}

_ICS_WEEKDAY_MAP: dict[str, int] = {
    "MO": 0,
    "TU": 1,
    "WE": 2,
    "TH": 3,
    "FR": 4,
    "SA": 5,
    "SU": 6,
}


class OutlookHttpTransport(Protocol):
    """HTTP transport abstraction supporting both JSON (Graph API) and text (.ics feed)."""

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
        ...


class HttpxOutlookTransport:
    """Default httpx transport for Outlook Graph OAuth2 and `.ics` calendar feeds."""

    def __init__(self, *, timeout_seconds: float = 15.0) -> None:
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
    ) -> tuple[int, str]:
        with httpx.Client(timeout=self.timeout_seconds, follow_redirects=True) as client:
            resp = client.request(
                method,
                url,
                headers=headers,
                params=params,
                data=data,
                json=json_body,
            )
            return resp.status_code, resp.text


def normalize_ics_url(raw_url: str) -> str:
    """Validate and normalize an Outlook/Teams `.ics` or `webcal://` URL safely."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("ICS URL cannot be empty")
    if cleaned.lower().startswith("webcal://"):
        cleaned = "https://" + cleaned[len("webcal://"):]
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError("Outlook ICS URL must use https:// (or webcal://)")
    host = (parsed.hostname or "").strip().lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise ValueError("Outlook ICS URL cannot target local/loopback hosts")
    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local:
            raise ValueError("Outlook ICS URL cannot target private IP addresses")
    except ValueError as exc:
        if "private" in str(exc) or "loopback" in str(exc):
            raise
    return cleaned


def mask_ics_url(url: str | None) -> str | None:
    """Redact secret token path/query segments when reporting `.ics` status."""
    if not url:
        return None
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}/.../*.ics"


def _resolve_tz(tzid: str | None) -> Any:
    if not tzid:
        return datetime.now().astimezone().tzinfo or UTC
    clean = tzid.strip().strip('"')
    mapped = WINDOWS_TZ_TO_IANA.get(clean, clean)
    try:
        return ZoneInfo(mapped)
    except Exception:  # noqa: BLE001
        return datetime.now().astimezone().tzinfo or UTC


def _unescape_ics_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = (
        value.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )
    return text or None


def _parse_ics_datetime(raw_value: str, params: dict[str, str]) -> tuple[datetime | None, bool]:
    val = raw_value.strip()
    tzid = params.get("TZID")
    is_date = params.get("VALUE", "").upper() == "DATE" or bool(re.fullmatch(r"\d{8}", val))
    if is_date and re.fullmatch(r"\d{8}", val):
        d = date(int(val[0:4]), int(val[4:6]), int(val[6:8]))
        tz = _resolve_tz(tzid)
        return datetime(d.year, d.month, d.day, 0, 0, tzinfo=tz).astimezone(UTC), True

    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z?)", val)
    if not m:
        return None, False
    yr, mo, dy, hr, mn, sc, z_flag = m.groups()
    if z_flag == "Z":
        return datetime(int(yr), int(mo), int(dy), int(hr), int(mn), int(sc), tzinfo=UTC), False
    tz = _resolve_tz(tzid)
    return datetime(int(yr), int(mo), int(dy), int(hr), int(mn), int(sc), tzinfo=tz).astimezone(UTC), False


def _parse_ics_duration(raw_dur: str) -> timedelta | None:
    m = re.fullmatch(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", raw_dur.strip())
    if not m:
        return None
    w, d, h, mn, s = (int(x or 0) for x in m.groups())
    return timedelta(weeks=w, days=d, hours=h, minutes=mn, seconds=s)


@dataclass(frozen=True)
class ParsedIcsEvent:
    uid: str
    title: str
    start_at: datetime
    end_at: datetime | None
    location: str | None
    notes: str | None


def _expand_rrule(
    *,
    start_dt: datetime,
    duration: timedelta | None,
    rrule_str: str,
    exdates: set[datetime],
    window_start: datetime,
    window_end: datetime,
) -> list[tuple[datetime, datetime | None]]:
    parts: dict[str, str] = {}
    for seg in rrule_str.split(";"):
        if "=" in seg:
            k, v = seg.split("=", 1)
            parts[k.strip().upper()] = v.strip().upper()

    freq = parts.get("FREQ")
    if freq not in {"DAILY", "WEEKLY"}:
        if start_dt >= window_start and start_dt < window_end and start_dt not in exdates:
            return [(start_dt, (start_dt + duration) if duration else None)]
        return []

    interval = max(1, int(parts.get("INTERVAL", "1")))
    max_count = int(parts["COUNT"]) if parts.get("COUNT", "").isdigit() else None
    until_dt: datetime | None = None
    if "UNTIL" in parts:
        parsed_until, _ = _parse_ics_datetime(parts["UNTIL"], {})
        until_dt = parsed_until

    bydays: list[int] = []
    if "BYDAY" in parts:
        for code in parts["BYDAY"].split(","):
            wd = _ICS_WEEKDAY_MAP.get(code.strip()[-2:])
            if wd is not None and wd not in bydays:
                bydays.append(wd)

    results: list[tuple[datetime, datetime | None]] = []
    emitted = 0

    if freq == "DAILY":
        cur = start_dt
        while cur < window_end and (until_dt is None or cur <= until_dt):
            if max_count is not None and emitted >= max_count:
                break
            emitted += 1
            if cur not in exdates and cur >= window_start - timedelta(days=1):
                end_dt = (cur + duration) if duration else None
                if (end_dt or cur) > window_start and cur < window_end:
                    results.append((cur, end_dt))
            cur = cur + timedelta(days=interval)
        return results

    # WEEKLY recurrence respecting optional BYDAY list
    target_days = sorted(bydays) if bydays else [start_dt.weekday()]
    week_monday = start_dt - timedelta(days=start_dt.weekday())
    while week_monday < window_end:
        for wd in target_days:
            candidate = week_monday + timedelta(days=wd)
            if candidate < start_dt:
                continue
            if until_dt is not None and candidate > until_dt:
                return results
            if max_count is not None and emitted >= max_count:
                return results
            emitted += 1
            if candidate not in exdates:
                end_dt = (candidate + duration) if duration else None
                if (end_dt or candidate) > window_start and candidate < window_end:
                    results.append((candidate, end_dt))
        week_monday = week_monday + timedelta(weeks=interval)
    return results


def parse_ics_events(
    raw_ics: str,
    *,
    window_start: datetime,
    window_end: datetime,
) -> list[ParsedIcsEvent]:
    """Parse RFC 5545 iCalendar text into normalized UTC event instances within `[window_start, window_end)`."""
    unfolded = re.sub(r"\r?\n[ \t]", "", raw_ics)
    lines = unfolded.splitlines()

    events: list[ParsedIcsEvent] = []
    in_event = False
    props: list[tuple[str, dict[str, str], str]] = []

    def _flush_event() -> None:
        if not props:
            return
        prop_map: dict[str, tuple[dict[str, str], str]] = {}
        exdates: set[datetime] = set()
        for name, params, val in props:
            if name == "EXDATE":
                for part in val.split(","):
                    ex_dt, _ = _parse_ics_datetime(part, params)
                    if ex_dt is not None:
                        exdates.add(ex_dt)
            elif name not in prop_map:
                prop_map[name] = (params, val)

        status_val = prop_map.get("STATUS", ({}, ""))[1].strip().upper()
        if status_val == "CANCELLED":
            return
        if "DTSTART" not in prop_map:
            return

        start_dt, is_all_day = _parse_ics_datetime(prop_map["DTSTART"][1], prop_map["DTSTART"][0])
        if start_dt is None:
            return

        end_dt: datetime | None = None
        if "DTEND" in prop_map:
            end_dt, _ = _parse_ics_datetime(prop_map["DTEND"][1], prop_map["DTEND"][0])
        elif "DURATION" in prop_map:
            dur = _parse_ics_duration(prop_map["DURATION"][1])
            if dur is not None:
                end_dt = start_dt + dur
        elif is_all_day:
            end_dt = start_dt + timedelta(days=1)

        duration = (end_dt - start_dt) if end_dt is not None else None
        raw_uid = prop_map.get("UID", ({}, ""))[1].strip() or f"anon-{int(start_dt.timestamp())}"
        uid_clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_uid)[:80]
        summary = _unescape_ics_text(prop_map.get("SUMMARY", ({}, ""))[1]) or "Untitled Event"
        location = _unescape_ics_text(prop_map.get("LOCATION", ({}, None))[1])
        notes = _unescape_ics_text(prop_map.get("DESCRIPTION", ({}, None))[1])

        rrule = prop_map.get("RRULE", ({}, ""))[1].strip()
        if rrule:
            occ = _expand_rrule(
                start_dt=start_dt,
                duration=duration,
                rrule_str=rrule,
                exdates=exdates,
                window_start=window_start,
                window_end=window_end,
            )
            for idx, (occ_start, occ_end) in enumerate(occ):
                events.append(
                    ParsedIcsEvent(
                        uid=f"{uid_clean}_{int(occ_start.timestamp())}_{idx}",
                        title=summary,
                        start_at=occ_start,
                        end_at=occ_end,
                        location=location,
                        notes=notes,
                    )
                )
        else:
            effective_end = end_dt or start_dt
            if effective_end >= window_start and start_dt < window_end:
                events.append(
                    ParsedIcsEvent(
                        uid=uid_clean,
                        title=summary,
                        start_at=start_dt,
                        end_at=end_dt,
                        location=location,
                        notes=notes,
                    )
                )

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        upper = line.upper()
        if upper == "BEGIN:VEVENT":
            in_event = True
            props = []
            continue
        if upper == "END:VEVENT":
            if in_event:
                _flush_event()
            in_event = False
            props = []
            continue
        if not in_event or ":" not in line:
            continue
        key_part, val_part = line.split(":", 1)
        segments = key_part.split(";")
        prop_name = segments[0].strip().upper()
        params: dict[str, str] = {}
        for p in segments[1:]:
            if "=" in p:
                pk, pv = p.split("=", 1)
                params[pk.strip().upper()] = pv.strip()
        props.append((prop_name, params, val_part))

    events.sort(key=lambda e: e.start_at)
    return events


def _parse_graph_dt(block: dict[str, Any] | None) -> datetime | None:
    if not block:
        return None
    dt_raw = str(block.get("dateTime") or "").strip()
    if not dt_raw:
        return None
    dt_clean = dt_raw.split(".")[0] if "." in dt_raw and "+" not in dt_raw and "Z" not in dt_raw else dt_raw
    try:
        dt = datetime.fromisoformat(dt_clean)
    except ValueError:
        return None
    if dt.tzinfo is None:
        tz = _resolve_tz(block.get("timeZone"))
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(UTC)


class OutlookCalendarSyncService:
    """Syncs Microsoft Outlook / Teams Calendar via private `.ics` feed or Graph OAuth2."""

    def __init__(
        self,
        memory: MemoryManager,
        task_store: DailyTaskStore,
        *,
        ics_url: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        tenant_id: str = "common",
        redirect_uri: str = "",
        transport: OutlookHttpTransport | None = None,
    ) -> None:
        self.memory = memory
        self.task_store = task_store
        self._env_ics_url = normalize_ics_url(ics_url) if ics_url and ics_url.strip() else None
        self.client_id = client_id.strip() if client_id else None
        self.client_secret = client_secret.strip() if client_secret else None
        self.tenant_id = (tenant_id or "common").strip()
        self.redirect_uri = redirect_uri.strip()
        self.transport: OutlookHttpTransport = transport or HttpxOutlookTransport()
        self._pending_state: str | None = None

    def _load_ics_pref(self) -> dict[str, Any]:
        raw = self.memory.load_preference(OUTLOOK_ICS_PREF_KEY)
        return dict(raw) if isinstance(raw, dict) else {}

    def _load_oauth_pref(self) -> dict[str, Any]:
        raw = self.memory.load_preference(OUTLOOK_OAUTH_PREF_KEY)
        return dict(raw) if isinstance(raw, dict) else {}

    @property
    def active_ics_url(self) -> str | None:
        stored = self._load_ics_pref().get("ics_url")
        if isinstance(stored, str) and stored.strip():
            return stored.strip()
        return self._env_ics_url

    @property
    def is_graph_configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.redirect_uri)

    @property
    def is_graph_connected(self) -> bool:
        tok = self._load_oauth_pref()
        return bool(tok.get("access_token") or tok.get("refresh_token"))

    @property
    def is_connected(self) -> bool:
        return bool(self.active_ics_url or self.is_graph_connected)

    @property
    def mode(self) -> str:
        if self.is_graph_connected:
            return "graph_oauth"
        if self.active_ics_url:
            return "ics_feed"
        if self.is_graph_configured:
            return "graph_ready"
        return "unconfigured"

    def status_dict(self) -> dict[str, Any]:
        ics_pref = self._load_ics_pref()
        oauth_pref = self._load_oauth_pref()
        return {
            "configured": bool(self.active_ics_url or self.is_graph_configured),
            "connected": self.is_connected,
            "mode": self.mode,
            "ics_configured": bool(self.active_ics_url),
            "ics_url_masked": mask_ics_url(self.active_ics_url),
            "graph_configured": self.is_graph_configured,
            "graph_connected": self.is_graph_connected,
            "redirect_uri": self.redirect_uri or None,
            "last_synced_at": oauth_pref.get("last_synced_at") or ics_pref.get("last_synced_at"),
        }

    def set_ics_url(self, raw_url: str) -> str:
        normalized = normalize_ics_url(raw_url)
        existing = self._load_ics_pref()
        existing["ics_url"] = normalized
        self.memory.save_preference(OUTLOOK_ICS_PREF_KEY, existing, category="calendar")
        return normalized

    def clear_ics_url(self) -> int:
        self.memory.save_preference(OUTLOOK_ICS_PREF_KEY, {}, category="calendar")
        return self.task_store.delete_events_by_prefix("m365-ics-")

    def build_auth_url(self) -> str:
        if not self.is_graph_configured:
            raise ValueError(
                "Microsoft Graph OAuth is not configured (set ROXY_OUTLOOK_CLIENT_ID and ROXY_OUTLOOK_CLIENT_SECRET)."
            )
        state = secrets.token_urlsafe(24)
        self._pending_state = state
        params = urlencode(
            {
                "client_id": self.client_id,
                "response_type": "code",
                "redirect_uri": self.redirect_uri,
                "response_mode": "query",
                "scope": MS_CALENDAR_SCOPES,
                "state": state,
            }
        )
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/authorize?{params}"

    def exchange_code(self, *, code: str, state: str) -> dict[str, Any]:
        if not self.is_graph_configured:
            raise ValueError("Microsoft Graph OAuth is not configured")
        if not self._pending_state or not state or not hmac.compare_digest(self._pending_state, state):
            raise ValueError("Invalid or expired Outlook OAuth state")
        self._pending_state = None

        import json

        status_code, body_text = self.transport.request(
            "POST",
            f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token",
            data={
                "client_id": self.client_id or "",
                "client_secret": self.client_secret or "",
                "code": code.strip(),
                "redirect_uri": self.redirect_uri,
                "grant_type": "authorization_code",
                "scope": MS_CALENDAR_SCOPES,
            },
        )
        data = json.loads(body_text) if body_text else {}
        if status_code >= 400 or "access_token" not in data:
            err = data.get("error_description") or data.get("error") or f"HTTP {status_code}"
            raise RuntimeError(f"Microsoft Graph token exchange failed: {err}")

        expires_in = int(data.get("expires_in", 3600))
        expires_at = (datetime.now(UTC) + timedelta(seconds=max(60, expires_in - 60))).isoformat()
        existing = self._load_oauth_pref()
        record = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token") or existing.get("refresh_token"),
            "expires_at": expires_at,
            "last_synced_at": existing.get("last_synced_at"),
        }
        self.memory.save_preference(OUTLOOK_OAUTH_PREF_KEY, record, category="calendar")
        return {"connected": True, "has_refresh_token": bool(record["refresh_token"])}

    def _ensure_graph_access_token(self) -> str:
        import json

        tokens = self._load_oauth_pref()
        access_token = tokens.get("access_token")
        expires_at_raw = tokens.get("expires_at")
        needs_refresh = not access_token
        if isinstance(expires_at_raw, str):
            try:
                if datetime.now(UTC) >= datetime.fromisoformat(expires_at_raw):
                    needs_refresh = True
            except ValueError:
                needs_refresh = True

        if not needs_refresh and isinstance(access_token, str):
            return access_token

        refresh_token = tokens.get("refresh_token")
        if not refresh_token or not self.is_graph_configured:
            raise ValueError("Microsoft Graph session expired; reconnect Outlook OAuth.")

        status_code, body_text = self.transport.request(
            "POST",
            f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token",
            data={
                "client_id": self.client_id or "",
                "client_secret": self.client_secret or "",
                "refresh_token": str(refresh_token),
                "grant_type": "refresh_token",
                "scope": MS_CALENDAR_SCOPES,
            },
        )
        data = json.loads(body_text) if body_text else {}
        if status_code >= 400 or "access_token" not in data:
            raise RuntimeError(f"Microsoft Graph token refresh failed: HTTP {status_code}")

        expires_in = int(data.get("expires_in", 3600))
        tokens["access_token"] = data["access_token"]
        tokens["expires_at"] = (
            datetime.now(UTC) + timedelta(seconds=max(60, expires_in - 60))
        ).isoformat()
        self.memory.save_preference(OUTLOOK_OAUTH_PREF_KEY, tokens, category="calendar")
        return str(tokens["access_token"])

    def sync_upcoming_events(
        self,
        *,
        days_ahead: int = 30,
        now: datetime | None = None,
    ) -> list[CalendarEventRecord]:
        """Pull upcoming Outlook/Teams events from Graph OAuth2 or private `.ics` feed."""
        win_start = (now if now is not None else datetime.now(UTC)).astimezone(UTC) - timedelta(hours=12)
        win_end = win_start + timedelta(days=max(1, days_ahead))

        if self.is_graph_connected:
            return self._sync_graph_events(win_start, win_end)
        if self.active_ics_url:
            return self._sync_ics_events(win_start, win_end)
        raise ValueError(
            "Outlook Calendar is not connected. Provide a Waterloo Outlook .ics link or Graph OAuth credentials."
        )

    def _sync_ics_events(self, win_start: datetime, win_end: datetime) -> list[CalendarEventRecord]:
        ics_url = self.active_ics_url
        if not ics_url:
            raise ValueError("Outlook ICS URL is not configured")
        status_code, raw_ics = self.transport.request("GET", ics_url)
        if status_code >= 400 or "BEGIN:VCALENDAR" not in raw_ics.upper():
            raise RuntimeError(f"Outlook ICS fetch failed: HTTP {status_code}")

        parsed = parse_ics_events(raw_ics, window_start=win_start, window_end=win_end)
        self.task_store.delete_events_by_prefix("m365-ics-", from_time=win_start)
        synced: list[CalendarEventRecord] = []
        for item in parsed:
            rec = self.task_store.upsert_calendar_event(
                event_id=f"m365-ics-{item.uid}",
                title=item.title,
                start_at=item.start_at,
                end_at=item.end_at,
                location=item.location,
                notes=item.notes,
            )
            synced.append(rec)

        pref = self._load_ics_pref()
        pref["ics_url"] = ics_url
        pref["last_synced_at"] = datetime.now(UTC).isoformat()
        self.memory.save_preference(OUTLOOK_ICS_PREF_KEY, pref, category="calendar")
        return synced

    def _sync_graph_events(self, win_start: datetime, win_end: datetime) -> list[CalendarEventRecord]:
        import json

        token = self._ensure_graph_access_token()
        status_code, body_text = self.transport.request(
            "GET",
            f"{MS_GRAPH_BASE}/me/calendarView",
            headers={
                "Authorization": f"Bearer {token}",
                "Prefer": 'outlook.timezone="UTC"',
            },
            params={
                "startDateTime": win_start.isoformat(),
                "endDateTime": win_end.isoformat(),
                "$top": "50",
                "$orderby": "start/dateTime",
            },
        )
        if status_code >= 400:
            raise RuntimeError(f"Microsoft Graph Calendar fetch failed: HTTP {status_code}")
        data = json.loads(body_text) if body_text else {}

        self.task_store.delete_events_by_prefix("m365-graph-", from_time=win_start)
        synced: list[CalendarEventRecord] = []
        for item in data.get("value", []):
            if item.get("isCancelled"):
                continue
            raw_id = item.get("id")
            if not raw_id:
                continue
            start_dt = _parse_graph_dt(item.get("start"))
            if start_dt is None:
                continue
            end_dt = _parse_graph_dt(item.get("end"))
            title = str(item.get("subject") or "Untitled Meeting").strip()
            loc_obj = item.get("location") or {}
            location = str(loc_obj.get("displayName") or "").strip() or None
            rec = self.task_store.upsert_calendar_event(
                event_id=f"m365-graph-{raw_id}",
                title=title,
                start_at=start_dt,
                end_at=end_dt,
                location=location,
                notes=item.get("bodyPreview"),
            )
            synced.append(rec)

        tokens = self._load_oauth_pref()
        tokens["last_synced_at"] = datetime.now(UTC).isoformat()
        self.memory.save_preference(OUTLOOK_OAUTH_PREF_KEY, tokens, category="calendar")
        return synced
