"""Device registry, SHA-256 Bearer token auth, and offline push queue."""

import hashlib
import hmac
import secrets
import sqlite3
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from roxy.gateway.arbitrator import default_priority_for
from roxy.gateway.schemas import DeviceInfo, ProactiveNotificationRecord


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AuthenticatedDevice:
    """Verified device record attached to an authenticated Gateway request."""

    device_id: str
    device_name: str
    device_type: str
    room: str | None
    priority: int


class DeviceRegistryStore:
    """SQLite-backed device registry and offline notification queue.

    Shares the SQLite connection and lock with `SQLiteMemoryStore` so both
    file-backed and `:memory:` databases work seamlessly in production and tests.
    """

    def __init__(self, conn: sqlite3.Connection, lock: threading.RLock) -> None:
        self._conn = conn
        self._lock = lock
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS registered_devices (
                    device_id TEXT PRIMARY KEY,
                    device_name TEXT NOT NULL,
                    device_type TEXT NOT NULL,
                    room TEXT,
                    priority INTEGER NOT NULL,
                    token_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_seen_at TEXT,
                    active INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS proactive_queue (
                    notification_id TEXT PRIMARY KEY,
                    target_device_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    urgency TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    delivered INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_proactive_target
                    ON proactive_queue (target_device_id, delivered);
                """
            )
            self._conn.commit()

    def register_device(
        self,
        *,
        device_id: str,
        device_name: str,
        device_type: str,
        room: str | None = "bedroom",
        priority: int | None = None,
    ) -> tuple[DeviceInfo, str]:
        """Register or rotate credentials for `device_id`, returning raw token once."""
        raw_token = f"roxy_dev_{secrets.token_urlsafe(24)}"
        token_hash = _hash_token(raw_token)
        now = _utc_now_iso()
        resolved_priority = (
            priority if priority is not None else default_priority_for(device_type)
        )

        with self._lock:
            self._conn.execute(
                """
                INSERT INTO registered_devices (
                    device_id, device_name, device_type, room, priority,
                    token_hash, created_at, last_seen_at, active
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 1)
                ON CONFLICT(device_id) DO UPDATE SET
                    device_name = excluded.device_name,
                    device_type = excluded.device_type,
                    room = excluded.room,
                    priority = excluded.priority,
                    token_hash = excluded.token_hash,
                    active = 1
                """,
                (
                    device_id,
                    device_name,
                    device_type,
                    room,
                    resolved_priority,
                    token_hash,
                    now,
                ),
            )
            self._conn.commit()

        info = DeviceInfo(
            device_id=device_id,
            device_name=device_name,
            device_type=device_type,
            room=room,
            priority=resolved_priority,
            created_at=now,
            last_seen_at=None,
            online=False,
        )
        return info, raw_token

    def authenticate_token(self, raw_token: str) -> AuthenticatedDevice | None:
        """Verify a raw Bearer token in constant time and update `last_seen_at`."""
        cleaned = raw_token.strip()
        if not cleaned:
            return None
        candidate_hash = _hash_token(cleaned)

        with self._lock:
            rows = self._conn.execute(
                """
                SELECT device_id, device_name, device_type, room, priority, token_hash
                FROM registered_devices
                WHERE active = 1
                """
            ).fetchall()

            matched_row = None
            for row in rows:
                if hmac.compare_digest(str(row["token_hash"]), candidate_hash):
                    matched_row = row
                    break

            if matched_row is None:
                return None

            now = _utc_now_iso()
            self._conn.execute(
                "UPDATE registered_devices SET last_seen_at = ? WHERE device_id = ?",
                (now, str(matched_row["device_id"])),
            )
            self._conn.commit()

        return AuthenticatedDevice(
            device_id=str(matched_row["device_id"]),
            device_name=str(matched_row["device_name"]),
            device_type=str(matched_row["device_type"]),
            room=matched_row["room"],
            priority=int(matched_row["priority"]),
        )

    def get_device(self, device_id: str) -> DeviceInfo | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT device_id, device_name, device_type, room, priority, created_at, last_seen_at
                FROM registered_devices
                WHERE device_id = ? AND active = 1
                """,
                (device_id,),
            ).fetchone()
        if row is None:
            return None
        return DeviceInfo(
            device_id=str(row["device_id"]),
            device_name=str(row["device_name"]),
            device_type=str(row["device_type"]),
            room=row["room"],
            priority=int(row["priority"]),
            created_at=str(row["created_at"]),
            last_seen_at=row["last_seen_at"],
            online=False,
        )

    def list_devices(self, *, online_ids: set[str] | None = None) -> list[DeviceInfo]:
        online_set = online_ids or set()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT device_id, device_name, device_type, room, priority, created_at, last_seen_at
                FROM registered_devices
                WHERE active = 1
                ORDER BY priority DESC, device_id ASC
                """
            ).fetchall()
        return [
            DeviceInfo(
                device_id=str(r["device_id"]),
                device_name=str(r["device_name"]),
                device_type=str(r["device_type"]),
                room=r["room"],
                priority=int(r["priority"]),
                created_at=str(r["created_at"]),
                last_seen_at=r["last_seen_at"],
                online=str(r["device_id"]) in online_set,
            )
            for r in rows
        ]

    def revoke_device(self, device_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE registered_devices SET active = 0 WHERE device_id = ? AND active = 1",
                (device_id,),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def rotate_device_token(self, device_id: str) -> tuple[DeviceInfo, str] | None:
        """Rotate Bearer token for an active device, invalidating the old token."""
        existing = self.get_device(device_id)
        if existing is None:
            return None
        return self.register_device(
            device_id=existing.device_id,
            device_name=existing.device_name,
            device_type=existing.device_type,
            room=existing.room,
            priority=existing.priority,
        )

    # --- Offline proactive notification queue ---

    def enqueue_notification(
        self,
        *,
        target_device_id: str,
        title: str,
        message: str,
        urgency: str = "normal",
    ) -> ProactiveNotificationRecord:
        notif_id = f"notif-{uuid4().hex[:8]}"
        now = _utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO proactive_queue (
                    notification_id, target_device_id, title, message, urgency, created_at, delivered
                )
                VALUES (?, ?, ?, ?, ?, ?, 0)
                """,
                (notif_id, target_device_id, title, message, urgency, now),
            )
            self._conn.commit()
        return ProactiveNotificationRecord(
            notification_id=notif_id,
            title=title,
            message=message,
            target_device_id=target_device_id,
            urgency=urgency,  # type: ignore[arg-type]
            created_at=now,
        )

    def mark_notification_delivered(self, notification_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE proactive_queue SET delivered = 1 WHERE notification_id = ?",
                (notification_id,),
            )
            self._conn.commit()

    def pop_pending_notifications(self, target_device_id: str) -> list[ProactiveNotificationRecord]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT notification_id, target_device_id, title, message, urgency, created_at
                FROM proactive_queue
                WHERE target_device_id = ? AND delivered = 0
                ORDER BY created_at ASC
                """,
                (target_device_id,),
            ).fetchall()
            if rows:
                self._conn.execute(
                    "UPDATE proactive_queue SET delivered = 1 WHERE target_device_id = ? AND delivered = 0",
                    (target_device_id,),
                )
                self._conn.commit()

        return [
            ProactiveNotificationRecord(
                notification_id=str(r["notification_id"]),
                title=str(r["title"]),
                message=str(r["message"]),
                target_device_id=str(r["target_device_id"]),
                urgency=str(r["urgency"]),  # type: ignore[arg-type]
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]
