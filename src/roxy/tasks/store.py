"""SQLite persistence for alarms, reminders, timers, calendar events, deals, and device intents."""

import json
import re
import sqlite3
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

_RELATIVE_RE = re.compile(
    r"^\s*(?:in\s+)?(\d+)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days)\s*$",
    re.IGNORECASE,
)
_CLOCK_RE = re.compile(
    r"^\s*(?:(today|tomorrow)\s+(?:at\s+)?)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*$",
    re.IGNORECASE,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def parse_natural_trigger_time(expr: str, *, now: datetime | None = None) -> datetime:
    """Parse relative ('in 15 mins'), clock ('7:30 AM'), or ISO time strings into UTC datetime."""
    cleaned = expr.strip()
    if not cleaned:
        raise ValueError("Time expression cannot be empty")

    ref = now if now is not None else datetime.now().astimezone()

    if rel := _RELATIVE_RE.match(cleaned):
        amount = int(rel.group(1))
        unit = rel.group(2).lower()
        if amount <= 0:
            raise ValueError("Relative duration must be positive")
        if unit.startswith("s"):
            delta = timedelta(seconds=amount)
        elif unit.startswith("m"):
            delta = timedelta(minutes=amount)
        elif unit.startswith("h"):
            delta = timedelta(hours=amount)
        else:
            delta = timedelta(days=amount)
        return (ref + delta).astimezone(UTC)

    if clk := _CLOCK_RE.match(cleaned):
        day_word = (clk.group(1) or "").lower()
        hour = int(clk.group(2))
        minute = int(clk.group(3) or 0)
        ampm = (clk.group(4) or "").lower()

        if ampm:
            if not 1 <= hour <= 12 or not 0 <= minute <= 59:
                raise ValueError(f"Invalid 12-hour clock time: '{expr}'")
            if ampm == "am":
                hour = 0 if hour == 12 else hour
            else:
                hour = 12 if hour == 12 else hour + 12
        elif not 0 <= hour <= 23 or not 0 <= minute <= 59:
            raise ValueError(f"Invalid 24-hour clock time: '{expr}'")

        candidate = ref.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if day_word == "tomorrow" or (not day_word and candidate <= ref):
            candidate = candidate + timedelta(days=1)
        return candidate.astimezone(UTC)

    # ISO-8601 fallback
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ref.tzinfo or UTC)
        return dt.astimezone(UTC)
    except ValueError as exc:
        raise ValueError(
            f"Could not understand time '{expr}'. Try 'in 15 minutes', '7:30 AM', or ISO format."
        ) from exc


@dataclass(frozen=True)
class ReminderRecord:
    """Persisted alarm, reminder, or timer."""

    id: str
    kind: str  # alarm | reminder | timer
    title: str
    trigger_at: str
    repeat_rule: str  # none | daily | weekdays
    status: str  # pending | triggered | dismissed
    target_device_id: str | None
    created_at: str


@dataclass(frozen=True)
class CalendarEventRecord:
    """Persisted calendar event."""

    id: str
    title: str
    start_at: str
    end_at: str | None
    location: str | None
    notes: str | None
    created_at: str


@dataclass(frozen=True)
class DealWatchRecord:
    """Persisted price/deal watch item."""

    id: str
    item_name: str
    max_price: float | None
    currency: str
    category: str
    search_query: str
    notes: str | None
    created_at: str


@dataclass(frozen=True)
class DeviceActionRecord:
    """Queued device control action (TV on/off, media, phone call) for Module 8 adapters."""

    action_id: str
    action_type: str
    target_device_type: str
    payload: dict[str, Any]
    status: str
    created_at: str


class DailyTaskStore:
    """Thread-safe SQLite store for alarms, reminders, calendar, deals, and device intents."""

    def __init__(self, conn: sqlite3.Connection, lock: threading.RLock) -> None:
        self._conn = conn
        self._lock = lock
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS reminders_alarms (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    trigger_at TEXT NOT NULL,
                    repeat_rule TEXT NOT NULL DEFAULT 'none',
                    status TEXT NOT NULL DEFAULT 'pending',
                    target_device_id TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_reminders_status_due
                    ON reminders_alarms (status, trigger_at);

                CREATE TABLE IF NOT EXISTS calendar_events (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    start_at TEXT NOT NULL,
                    end_at TEXT,
                    location TEXT,
                    notes TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_calendar_start
                    ON calendar_events (start_at);

                CREATE TABLE IF NOT EXISTS deal_watches (
                    id TEXT PRIMARY KEY,
                    item_name TEXT NOT NULL,
                    max_price REAL,
                    currency TEXT NOT NULL DEFAULT 'CAD',
                    category TEXT NOT NULL DEFAULT 'general',
                    search_query TEXT NOT NULL,
                    notes TEXT,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS device_action_queue (
                    action_id TEXT PRIMARY KEY,
                    action_type TEXT NOT NULL,
                    target_device_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    created_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    # --- Alarms / Reminders / Timers ---

    def create_reminder(
        self,
        *,
        kind: str,
        title: str,
        trigger_at: datetime,
        repeat_rule: str = "none",
        target_device_id: str | None = None,
    ) -> ReminderRecord:
        rid = f"{kind[:3]}-{uuid4().hex[:8]}"
        now_iso = _utc_now().isoformat()
        trig_iso = trigger_at.astimezone(UTC).isoformat()
        rep = repeat_rule if repeat_rule in {"none", "daily", "weekdays"} else "none"
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO reminders_alarms
                    (id, kind, title, trigger_at, repeat_rule, status, target_device_id, created_at)
                VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (rid, kind, title, trig_iso, rep, target_device_id, now_iso),
            )
            self._conn.commit()
        return ReminderRecord(rid, kind, title, trig_iso, rep, "pending", target_device_id, now_iso)

    def list_reminders(self, *, status: str | None = "pending", limit: int = 50) -> list[ReminderRecord]:
        with self._lock:
            if status is not None:
                rows = self._conn.execute(
                    """
                    SELECT * FROM reminders_alarms
                    WHERE status = ?
                    ORDER BY trigger_at ASC
                    LIMIT ?
                    """,
                    (status, max(1, limit)),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM reminders_alarms
                    ORDER BY trigger_at ASC
                    LIMIT ?
                    """,
                    (max(1, limit),),
                ).fetchall()
        return [
            ReminderRecord(
                id=str(r["id"]),
                kind=str(r["kind"]),
                title=str(r["title"]),
                trigger_at=str(r["trigger_at"]),
                repeat_rule=str(r["repeat_rule"]),
                status=str(r["status"]),
                target_device_id=r["target_device_id"],
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def dismiss_reminder(self, reminder_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE reminders_alarms SET status = 'dismissed' WHERE id = ? AND status != 'dismissed'",
                (reminder_id,),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def pop_due_reminders(self, *, now: datetime | None = None) -> list[ReminderRecord]:
        """Find all pending reminders/alarms due by `now` and mark/reschedule them."""
        ref = (now if now is not None else _utc_now()).astimezone(UTC)
        ref_iso = ref.isoformat()
        due: list[ReminderRecord] = []

        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM reminders_alarms
                WHERE status = 'pending' AND trigger_at <= ?
                ORDER BY trigger_at ASC
                """,
                (ref_iso,),
            ).fetchall()

            for r in rows:
                rec = ReminderRecord(
                    id=str(r["id"]),
                    kind=str(r["kind"]),
                    title=str(r["title"]),
                    trigger_at=str(r["trigger_at"]),
                    repeat_rule=str(r["repeat_rule"]),
                    status=str(r["status"]),
                    target_device_id=r["target_device_id"],
                    created_at=str(r["created_at"]),
                )
                due.append(rec)

                if rec.repeat_rule == "daily":
                    next_dt = datetime.fromisoformat(rec.trigger_at) + timedelta(days=1)
                    self._conn.execute(
                        "UPDATE reminders_alarms SET trigger_at = ? WHERE id = ?",
                        (next_dt.isoformat(), rec.id),
                    )
                elif rec.repeat_rule == "weekdays":
                    next_dt = datetime.fromisoformat(rec.trigger_at) + timedelta(days=1)
                    while next_dt.weekday() >= 5:
                        next_dt += timedelta(days=1)
                    self._conn.execute(
                        "UPDATE reminders_alarms SET trigger_at = ? WHERE id = ?",
                        (next_dt.isoformat(), rec.id),
                    )
                else:
                    self._conn.execute(
                        "UPDATE reminders_alarms SET status = 'triggered' WHERE id = ?",
                        (rec.id,),
                    )
            if rows:
                self._conn.commit()
        return due

    # --- Calendar Events ---

    def add_calendar_event(
        self,
        *,
        title: str,
        start_at: datetime,
        end_at: datetime | None = None,
        location: str | None = None,
        notes: str | None = None,
    ) -> CalendarEventRecord:
        return self.upsert_calendar_event(
            event_id=f"evt-{uuid4().hex[:8]}",
            title=title,
            start_at=start_at,
            end_at=end_at,
            location=location,
            notes=notes,
        )

    def upsert_calendar_event(
        self,
        *,
        event_id: str,
        title: str,
        start_at: datetime,
        end_at: datetime | None = None,
        location: str | None = None,
        notes: str | None = None,
    ) -> CalendarEventRecord:
        now_iso = _utc_now().isoformat()
        start_iso = start_at.astimezone(UTC).isoformat()
        end_iso = end_at.astimezone(UTC).isoformat() if end_at else None
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO calendar_events (id, title, start_at, end_at, location, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    start_at = excluded.start_at,
                    end_at = excluded.end_at,
                    location = excluded.location,
                    notes = excluded.notes
                """,
                (event_id, title, start_iso, end_iso, location, notes, now_iso),
            )
            self._conn.commit()
        return CalendarEventRecord(event_id, title, start_iso, end_iso, location, notes, now_iso)

    def list_upcoming_events(
        self,
        *,
        from_time: datetime | None = None,
        limit: int = 20,
    ) -> list[CalendarEventRecord]:
        ref_iso = (from_time if from_time is not None else _utc_now()).astimezone(UTC).isoformat()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM calendar_events
                WHERE start_at >= ?
                ORDER BY start_at ASC
                LIMIT ?
                """,
                (ref_iso, max(1, limit)),
            ).fetchall()
        return [
            CalendarEventRecord(
                id=str(r["id"]),
                title=str(r["title"]),
                start_at=str(r["start_at"]),
                end_at=r["end_at"],
                location=r["location"],
                notes=r["notes"],
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def list_events_in_range(
        self,
        *,
        start_time: datetime,
        end_time: datetime,
        limit: int = 100,
    ) -> list[CalendarEventRecord]:
        """List events overlapping `[start_time, end_time)` ordered chronologically."""
        start_iso = start_time.astimezone(UTC).isoformat()
        end_iso = end_time.astimezone(UTC).isoformat()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM calendar_events
                WHERE start_at < ?
                  AND (end_at IS NULL OR end_at > ? OR start_at >= ?)
                ORDER BY start_at ASC
                LIMIT ?
                """,
                (end_iso, start_iso, start_iso, max(1, limit)),
            ).fetchall()
        return [
            CalendarEventRecord(
                id=str(r["id"]),
                title=str(r["title"]),
                start_at=str(r["start_at"]),
                end_at=r["end_at"],
                location=r["location"],
                notes=r["notes"],
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def delete_events_by_prefix(self, prefix: str, *, from_time: datetime | None = None) -> int:
        """Remove synced events matching an ID prefix (used to prune cancelled remote events)."""
        clean_prefix = prefix.strip()
        if not clean_prefix:
            return 0
        with self._lock:
            if from_time is not None:
                cur = self._conn.execute(
                    "DELETE FROM calendar_events WHERE id LIKE ? AND start_at >= ?",
                    (f"{clean_prefix}%", from_time.astimezone(UTC).isoformat()),
                )
            else:
                cur = self._conn.execute(
                    "DELETE FROM calendar_events WHERE id LIKE ?",
                    (f"{clean_prefix}%",),
                )
            self._conn.commit()
            return cur.rowcount

    # --- Deal Watchlist ---

    def add_deal_watch(
        self,
        *,
        item_name: str,
        max_price: float | None = None,
        currency: str = "CAD",
        category: str = "general",
        search_query: str | None = None,
        notes: str | None = None,
    ) -> DealWatchRecord:
        did = f"deal-{uuid4().hex[:8]}"
        now_iso = _utc_now().isoformat()
        query = (search_query or item_name).strip()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO deal_watches
                    (id, item_name, max_price, currency, category, search_query, notes, active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (did, item_name.strip(), max_price, currency.upper(), category, query, notes, now_iso),
            )
            self._conn.commit()
        return DealWatchRecord(
            did, item_name.strip(), max_price, currency.upper(), category, query, notes, now_iso
        )

    def list_deal_watches(self, *, limit: int = 50) -> list[DealWatchRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM deal_watches WHERE active = 1 ORDER BY created_at DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return [
            DealWatchRecord(
                id=str(r["id"]),
                item_name=str(r["item_name"]),
                max_price=float(r["max_price"]) if r["max_price"] is not None else None,
                currency=str(r["currency"]),
                category=str(r["category"]),
                search_query=str(r["search_query"]),
                notes=r["notes"],
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def remove_deal_watch(self, deal_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE deal_watches SET active = 0 WHERE id = ? AND active = 1",
                (deal_id,),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # --- Device Action Queue (TV on/off, calls, media) ---

    def queue_device_action(
        self,
        *,
        action_type: str,
        target_device_type: str,
        payload: dict[str, Any],
    ) -> DeviceActionRecord:
        aid = f"act-{uuid4().hex[:8]}"
        now_iso = _utc_now().isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO device_action_queue
                    (action_id, action_type, target_device_type, payload_json, status, created_at)
                VALUES (?, ?, ?, ?, 'queued', ?)
                """,
                (aid, action_type, target_device_type, json.dumps(payload), now_iso),
            )
            self._conn.commit()
        return DeviceActionRecord(aid, action_type, target_device_type, payload, "queued", now_iso)

    def peek_queued_device_actions(self, target_device_type: str) -> list[DeviceActionRecord]:
        """Return queued actions without marking them dispatched yet."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM device_action_queue
                WHERE target_device_type = ? AND status = 'queued'
                ORDER BY created_at ASC
                """,
                (target_device_type,),
            ).fetchall()
        return [
            DeviceActionRecord(
                action_id=str(r["action_id"]),
                action_type=str(r["action_type"]),
                target_device_type=str(r["target_device_type"]),
                payload=dict(json.loads(str(r["payload_json"]))),
                status=str(r["status"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def mark_device_actions_dispatched(self, action_ids: list[str]) -> int:
        """Mark specific queued actions as dispatched after confirmed live delivery."""
        if not action_ids:
            return 0
        placeholders = ",".join("?" for _ in action_ids)
        with self._lock:
            cur = self._conn.execute(
                f"UPDATE device_action_queue SET status = 'dispatched' WHERE action_id IN ({placeholders}) AND status = 'queued'",
                tuple(action_ids),
            )
            self._conn.commit()
            return cur.rowcount

    def pop_queued_device_actions(self, target_device_type: str) -> list[DeviceActionRecord]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM device_action_queue
                WHERE target_device_type = ? AND status = 'queued'
                ORDER BY created_at ASC
                """,
                (target_device_type,),
            ).fetchall()
            if rows:
                self._conn.execute(
                    "UPDATE device_action_queue SET status = 'dispatched' WHERE target_device_type = ? AND status = 'queued'",
                    (target_device_type,),
                )
                self._conn.commit()
        return [
            DeviceActionRecord(
                action_id=str(r["action_id"]),
                action_type=str(r["action_type"]),
                target_device_type=str(r["target_device_type"]),
                payload=dict(json.loads(str(r["payload_json"]))),
                status=str(r["status"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]
