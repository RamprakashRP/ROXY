"""Unified Dual-Calendar Hub merging Google Calendar, Microsoft Outlook/Teams, and local events."""

import re
from datetime import datetime, timedelta
from typing import Any

from roxy.tasks.google_calendar import GoogleCalendarSyncService
from roxy.tasks.outlook_calendar import OutlookCalendarSyncService
from roxy.tasks.store import CalendarEventRecord, DailyTaskStore

_WEEKDAYS = {
    "monday": 0,
    "mon": 0,
    "tuesday": 1,
    "tue": 1,
    "tues": 1,
    "wednesday": 2,
    "wed": 2,
    "thursday": 3,
    "thu": 3,
    "thurs": 3,
    "friday": 4,
    "fri": 4,
    "saturday": 5,
    "sat": 5,
    "sunday": 6,
    "sun": 6,
}

_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


def infer_calendar_source(event_id: str) -> str:
    """Identify calendar provider label cleanly from an event ID prefix."""
    if event_id.startswith("gcal-"):
        return "Google"
    if event_id.startswith("m365-"):
        return "Outlook/Teams"
    return "ROXY Local"


def _day_bounds(anchor: datetime) -> tuple[datetime, datetime]:
    start = anchor.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def parse_availability_window(
    date_or_range: str | None = None,
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime, str]:
    """Parse a natural date or range phrase into `(start_local, end_local, human_label)`."""
    ref = now if now is not None else datetime.now().astimezone()
    raw = (date_or_range or "").strip().lower()
    raw = re.sub(r"^(?:on|for|this|during)\s+", "", raw).strip()

    if not raw or raw in {"today", "tonight", "now"}:
        start, end = _day_bounds(ref)
        return start, end, f"today ({start.strftime('%a, %b %d')})"

    if raw in {"tomorrow", "tmrw"}:
        start, end = _day_bounds(ref + timedelta(days=1))
        return start, end, f"tomorrow ({start.strftime('%a, %b %d')})"

    if raw == "yesterday":
        start, end = _day_bounds(ref - timedelta(days=1))
        return start, end, f"yesterday ({start.strftime('%a, %b %d')})"

    if raw in {"week", "this week"}:
        start, _ = _day_bounds(ref)
        end = start + timedelta(days=7)
        return start, end, f"the next 7 days ({start.strftime('%b %d')}–{(end - timedelta(days=1)).strftime('%b %d')})"

    if raw == "next week":
        days_until_mon = (7 - ref.weekday()) % 7 or 7
        start, _ = _day_bounds(ref + timedelta(days=days_until_mon))
        end = start + timedelta(days=7)
        return start, end, f"next week ({start.strftime('%b %d')}–{(end - timedelta(days=1)).strftime('%b %d')})"

    if raw in {"weekend", "this weekend"}:
        days_to_sat = (5 - ref.weekday()) % 7
        sat, _ = _day_bounds(ref + timedelta(days=days_to_sat))
        return sat, sat + timedelta(days=2), f"this weekend ({sat.strftime('%b %d')}–{(sat + timedelta(days=1)).strftime('%b %d')})"

    is_next = False
    day_token = raw
    if day_token.startswith("next "):
        is_next = True
        day_token = day_token[5:].strip()
    if day_token in _WEEKDAYS:
        target_wd = _WEEKDAYS[day_token]
        delta = (target_wd - ref.weekday()) % 7
        if is_next and delta == 0:
            delta = 7
        elif is_next:
            delta += 7
        start, end = _day_bounds(ref + timedelta(days=delta))
        return start, end, start.strftime("%A, %b %d")

    if iso_match := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", raw):
        yr, mo, dy = (int(g) for g in iso_match.groups())
        target = ref.replace(year=yr, month=mo, day=dy)
        start, end = _day_bounds(target)
        return start, end, start.strftime("%A, %b %d, %Y")

    if md_match := re.fullmatch(r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(\d{4}))?", raw):
        mo_name, day_str, yr_str = md_match.groups()
        mo_num = _MONTHS.get(mo_name)
        if mo_num is not None:
            yr = int(yr_str) if yr_str else ref.year
            target = ref.replace(year=yr, month=mo_num, day=int(day_str))
            if yr_str is None and target.date() < ref.date():
                target = target.replace(year=ref.year + 1)
            start, end = _day_bounds(target)
            return start, end, start.strftime("%A, %b %d, %Y")

    raise ValueError(
        f"Could not understand date/range '{date_or_range}'. Try 'today', 'tomorrow', 'Friday', 'this week', or '2026-12-18'."
    )


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def merge_and_dedup_events(
    events: list[CalendarEventRecord],
    *,
    local_tz: Any,
) -> list[dict[str, Any]]:
    """Convert CalendarEventRecords to unified local-time dicts while merging mirrored duplicates."""
    merged: list[dict[str, Any]] = []
    for ev in events:
        start_utc = datetime.fromisoformat(ev.start_at)
        end_utc = datetime.fromisoformat(ev.end_at) if ev.end_at else None
        source = infer_calendar_source(ev.id)
        norm = _norm_title(ev.title)

        matched: dict[str, Any] | None = None
        for existing in merged:
            if existing["_norm"] == norm and abs((start_utc - existing["_start_utc"]).total_seconds()) <= 300:
                matched = existing
                break

        if matched is not None:
            if source not in matched["sources"]:
                matched["sources"].append(source)
                matched["source"] = " + ".join(matched["sources"])
            if not matched["location"] and ev.location:
                matched["location"] = ev.location
            continue

        start_local = start_utc.astimezone(local_tz)
        end_local = end_utc.astimezone(local_tz) if end_utc else None
        time_str = (
            f"{start_local.strftime('%I:%M %p').lstrip('0')}–{end_local.strftime('%I:%M %p').lstrip('0')}"
            if end_local is not None
            else start_local.strftime("%I:%M %p").lstrip("0")
        )
        merged.append(
            {
                "id": ev.id,
                "title": ev.title,
                "source": source,
                "sources": [source],
                "start_at": ev.start_at,
                "end_at": ev.end_at,
                "local_time_label": f"{start_local.strftime('%a %b %d')} {time_str}",
                "location": ev.location,
                "notes": ev.notes,
                "_norm": norm,
                "_start_utc": start_utc,
            }
        )

    for entry in merged:
        entry.pop("_norm", None)
        entry.pop("_start_utc", None)
    return merged


class UnifiedCalendarHub:
    """Coordinates Google Calendar, Microsoft Outlook/Teams Calendar, and local schedule queries."""

    def __init__(
        self,
        task_store: DailyTaskStore,
        *,
        google: GoogleCalendarSyncService | None = None,
        outlook: OutlookCalendarSyncService | None = None,
    ) -> None:
        self.task_store = task_store
        self.google = google
        self.outlook = outlook

    def status_dict(self) -> dict[str, Any]:
        g_status = (
            self.google.status_dict()
            if self.google is not None
            else {"configured": False, "connected": False}
        )
        o_status = (
            self.outlook.status_dict()
            if self.outlook is not None
            else {"configured": False, "connected": False, "mode": "unconfigured"}
        )
        return {
            "configured": bool(g_status.get("configured") or o_status.get("configured")),
            "connected": bool(g_status.get("connected") or o_status.get("connected")),
            "google": g_status,
            "outlook": o_status,
        }

    def sync_all(self, *, now: datetime | None = None) -> dict[str, Any]:
        google_count = 0
        outlook_count = 0
        errors: dict[str, str] = {}

        if self.google is not None and self.google.is_connected:
            try:
                google_count = len(self.google.sync_upcoming_events())
            except Exception as exc:  # noqa: BLE001
                errors["google"] = str(exc)

        if self.outlook is not None and self.outlook.is_connected:
            try:
                outlook_count = len(self.outlook.sync_upcoming_events(now=now))
            except Exception as exc:  # noqa: BLE001
                errors["outlook"] = str(exc)

        return {
            "synced_count": google_count + outlook_count,
            "google_synced": google_count,
            "outlook_synced": outlook_count,
            "errors": errors,
        }

    def check_availability(
        self,
        date_or_range: str | None = None,
        *,
        sync_first: bool = False,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ref = now if now is not None else datetime.now().astimezone()
        win_start, win_end, label = parse_availability_window(date_or_range, now=ref)

        sync_errors: dict[str, str] = {}
        if sync_first:
            sync_res = self.sync_all(now=ref)
            sync_errors = sync_res["errors"]

        raw_events = self.task_store.list_events_in_range(
            start_time=win_start,
            end_time=win_end,
            limit=100,
        )
        local_tz = ref.tzinfo or datetime.now().astimezone().tzinfo
        events = merge_and_dedup_events(raw_events, local_tz=local_tz)
        sources_checked = ["ROXY Local"]
        if self.google is not None and self.google.is_connected:
            sources_checked.append("Google")
        if self.outlook is not None and self.outlook.is_connected:
            sources_checked.append("Outlook/Teams")

        is_free = len(events) == 0
        if is_free:
            summary = f"You look completely free for {label} across {', '.join(sources_checked)}."
        else:
            lines = [f"Schedule for {label} ({len(events)} event{'s' if len(events) != 1 else ''}):"]
            for ev in events:
                loc = f" @ {ev['location']}" if ev["location"] else ""
                lines.append(f"• [{ev['source']}] {ev['title']} — {ev['local_time_label']}{loc}")
            summary = "\n".join(lines)

        return {
            "window_label": label,
            "window_start": win_start.isoformat(),
            "window_end": win_end.isoformat(),
            "is_free": is_free,
            "event_count": len(events),
            "sources_checked": sources_checked,
            "sync_errors": sync_errors,
            "events": events,
            "summary": summary,
        }
