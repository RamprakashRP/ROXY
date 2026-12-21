"""SQLite persistence layer for ROXY memory, preferences, and cross-device turns."""

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class ConversationTurnRecord:
    """Persisted short-term conversation message with device metadata."""

    id: int
    session_id: str
    role: str
    text: str
    device_id: str | None
    device_type: str | None
    room: str | None
    created_at: str
    pinned: bool = False
    saved_chat_id: str | None = None


@dataclass(frozen=True)
class SavedChatRecord:
    """Permanently bookmarked conversation snapshot exempt from TTL auto-purge."""

    id: str
    session_id: str
    title: str
    transcript: str
    device_id: str | None
    device_type: str | None
    turn_count: int
    created_at: str
    origin_device: str | None = None
    used_devices: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class MemoryRecord:
    """Persisted long-term episodic/semantic memory item."""

    id: str
    kind: str  # fact | preference | routine | episode | note
    content: str
    tags: list[str]
    source_device: str | None
    importance: int
    embedding: list[float]
    created_at: str
    updated_at: str
    active: bool = True


@dataclass(frozen=True)
class DeviceContextSnapshot:
    """Tracks the user's most recent active device and room for a session."""

    session_id: str
    last_device_id: str | None
    last_device_type: str | None
    last_room: str | None
    updated_at: str


class SQLiteMemoryStore:
    """Thread-safe SQLite store backing ROXY's unified memory and preferences."""

    def __init__(
        self,
        db_path: str | Path = "data/roxy_memory.db",
        *,
        journal_mode: str = "WAL",
    ) -> None:
        self.db_path = str(db_path)
        mode = journal_mode.strip().upper()
        self.journal_mode = mode if mode in {"WAL", "DELETE"} else "WAL"
        self._lock = threading.RLock()
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            if self.db_path != ":memory:":
                self._conn.execute(f"PRAGMA journal_mode={self.journal_mode};")
            self._conn.execute("PRAGMA busy_timeout=5000;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversation_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    device_id TEXT,
                    device_type TEXT,
                    room TEXT,
                    created_at TEXT NOT NULL,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    saved_chat_id TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_turns_session_id
                    ON conversation_turns (session_id, id);

                CREATE TABLE IF NOT EXISTS saved_chats (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    transcript TEXT NOT NULL,
                    device_id TEXT,
                    device_type TEXT,
                    turn_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    origin_device TEXT,
                    used_devices_json TEXT NOT NULL DEFAULT '[]'
                );
                CREATE INDEX IF NOT EXISTS idx_saved_chats_created
                    ON saved_chats (created_at DESC);

                CREATE TABLE IF NOT EXISTS user_preferences (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    category TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS session_state (
                    session_id TEXT PRIMARY KEY,
                    last_device_id TEXT,
                    last_device_type TEXT,
                    last_room TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    content TEXT NOT NULL,
                    normalized_content TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    source_device TEXT,
                    importance INTEGER NOT NULL,
                    embedding_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1
                );
                CREATE INDEX IF NOT EXISTS idx_memories_active_kind
                    ON memories (active, kind);
                CREATE INDEX IF NOT EXISTS idx_memories_norm
                    ON memories (normalized_content);
                """
            )
            cols = {
                str(r["name"])
                for r in self._conn.execute("PRAGMA table_info(conversation_turns)").fetchall()
            }
            if "pinned" not in cols:
                self._conn.execute(
                    "ALTER TABLE conversation_turns ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0"
                )
            if "saved_chat_id" not in cols:
                self._conn.execute(
                    "ALTER TABLE conversation_turns ADD COLUMN saved_chat_id TEXT"
                )
            sc_cols = {
                str(r["name"])
                for r in self._conn.execute("PRAGMA table_info(saved_chats)").fetchall()
            }
            if "origin_device" not in sc_cols:
                self._conn.execute("ALTER TABLE saved_chats ADD COLUMN origin_device TEXT")
            if "used_devices_json" not in sc_cols:
                self._conn.execute(
                    "ALTER TABLE saved_chats ADD COLUMN used_devices_json TEXT NOT NULL DEFAULT '[]'"
                )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- Short-term conversation turns ---

    def append_turn(
        self,
        session_id: str,
        role: str,
        text: str,
        *,
        device_id: str | None = None,
        device_type: str | None = None,
        room: str | None = None,
    ) -> int:
        now = _utc_now_iso()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO conversation_turns
                    (session_id, role, text, device_id, device_type, room, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, role, text, device_id, device_type, room, now),
            )
            self._conn.commit()
            return int(cur.lastrowid or 0)

    def get_recent_turns(
        self,
        session_id: str,
        limit: int = 40,
        *,
        include_archived: bool = False,
    ) -> list[ConversationTurnRecord]:
        filter_clause = "" if include_archived else " AND saved_chat_id IS NULL"
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT id, session_id, role, text, device_id, device_type, room, created_at, pinned, saved_chat_id
                FROM conversation_turns
                WHERE session_id = ?{filter_clause}
                ORDER BY id DESC
                LIMIT ?
                """,
                (session_id, max(1, limit)),
            ).fetchall()
        records = [
            ConversationTurnRecord(
                id=int(r["id"]),
                session_id=str(r["session_id"]),
                role=str(r["role"]),
                text=str(r["text"]),
                device_id=r["device_id"],
                device_type=r["device_type"],
                room=r["room"],
                created_at=str(r["created_at"]),
                pinned=bool(r["pinned"]),
                saved_chat_id=r["saved_chat_id"],
            )
            for r in rows
        ]
        records.reverse()
        return records

    def mark_turns_saved(
        self,
        session_id: str,
        chat_id: str,
        turn_ids: list[int] | None = None,
    ) -> int:
        with self._lock:
            if turn_ids:
                placeholders = ",".join("?" for _ in turn_ids)
                cur = self._conn.execute(
                    f"UPDATE conversation_turns SET pinned = 1, saved_chat_id = ? "
                    f"WHERE session_id = ? AND id IN ({placeholders})",
                    [chat_id, session_id, *turn_ids],
                )
            else:
                cur = self._conn.execute(
                    "UPDATE conversation_turns SET pinned = 1, saved_chat_id = ? "
                    "WHERE session_id = ? AND saved_chat_id IS NULL",
                    (chat_id, session_id),
                )
            self._conn.commit()
            return int(cur.rowcount)

    def pin_session_turns(self, session_id: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE conversation_turns SET pinned = 1 WHERE session_id = ? AND pinned = 0",
                (session_id,),
            )
            self._conn.commit()
            return int(cur.rowcount)

    def get_expired_unpinned_turns(
        self, cutoff_iso: str, *, limit: int = 500
    ) -> list[ConversationTurnRecord]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, session_id, role, text, device_id, device_type, room, created_at, pinned, saved_chat_id
                FROM conversation_turns
                WHERE pinned = 0 AND saved_chat_id IS NULL AND created_at < ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (cutoff_iso, max(1, limit)),
            ).fetchall()
        return [
            ConversationTurnRecord(
                id=int(r["id"]),
                session_id=str(r["session_id"]),
                role=str(r["role"]),
                text=str(r["text"]),
                device_id=r["device_id"],
                device_type=r["device_type"],
                room=r["room"],
                created_at=str(r["created_at"]),
                pinned=bool(r["pinned"]),
                saved_chat_id=r["saved_chat_id"],
            )
            for r in rows
        ]

    def delete_turns_by_ids(self, turn_ids: list[int]) -> int:
        if not turn_ids:
            return 0
        placeholders = ",".join("?" for _ in turn_ids)
        with self._lock:
            cur = self._conn.execute(
                f"DELETE FROM conversation_turns WHERE pinned = 0 AND saved_chat_id IS NULL AND id IN ({placeholders})",
                turn_ids,
            )
            self._conn.commit()
            return int(cur.rowcount)

    def insert_saved_chat(
        self,
        *,
        chat_id: str,
        session_id: str,
        title: str,
        transcript: str,
        device_id: str | None,
        device_type: str | None,
        turn_count: int,
        origin_device: str | None = None,
        used_devices: list[str] | None = None,
    ) -> SavedChatRecord:
        now = _utc_now_iso()
        used = list(used_devices or [])
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO saved_chats
                    (id, session_id, title, transcript, device_id, device_type, turn_count, created_at, origin_device, used_devices_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chat_id,
                    session_id,
                    title,
                    transcript,
                    device_id,
                    device_type,
                    turn_count,
                    now,
                    origin_device,
                    json.dumps(used),
                ),
            )
            self._conn.commit()
        return SavedChatRecord(
            id=chat_id,
            session_id=session_id,
            title=title,
            transcript=transcript,
            device_id=device_id,
            device_type=device_type,
            turn_count=turn_count,
            created_at=now,
            origin_device=origin_device,
            used_devices=used,
        )

    def list_saved_chats(self, *, limit: int = 50) -> list[SavedChatRecord]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, session_id, title, transcript, device_id, device_type, turn_count, created_at, origin_device, used_devices_json
                FROM saved_chats
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (max(1, limit),),
            ).fetchall()
        return [
            SavedChatRecord(
                id=str(r["id"]),
                session_id=str(r["session_id"]),
                title=str(r["title"]),
                transcript=str(r["transcript"]),
                device_id=r["device_id"],
                device_type=r["device_type"],
                turn_count=int(r["turn_count"]),
                created_at=str(r["created_at"]),
                origin_device=r["origin_device"],
                used_devices=list(json.loads(str(r["used_devices_json"] or "[]"))),
            )
            for r in rows
        ]

    def delete_saved_chat(self, chat_id: str) -> bool:
        with self._lock:
            self._conn.execute("DELETE FROM conversation_turns WHERE saved_chat_id = ?", (chat_id,))
            cur = self._conn.execute("DELETE FROM saved_chats WHERE id = ?", (chat_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def clear_turns(self, session_id: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM conversation_turns WHERE session_id = ? AND saved_chat_id IS NULL",
                (session_id,),
            )
            self._conn.commit()
            return int(cur.rowcount)

    # --- Active cross-device state ---

    def update_session_device_state(
        self,
        session_id: str,
        *,
        device_id: str | None,
        device_type: str | None,
        room: str | None,
    ) -> None:
        now = _utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO session_state
                    (session_id, last_device_id, last_device_type, last_room, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    last_device_id = excluded.last_device_id,
                    last_device_type = excluded.last_device_type,
                    last_room = excluded.last_room,
                    updated_at = excluded.updated_at
                """,
                (session_id, device_id, device_type, room, now),
            )
            self._conn.commit()

    def get_session_device_state(self, session_id: str) -> DeviceContextSnapshot | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT session_id, last_device_id, last_device_type, last_room, updated_at
                FROM session_state
                WHERE session_id = ?
                """,
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        return DeviceContextSnapshot(
            session_id=str(row["session_id"]),
            last_device_id=row["last_device_id"],
            last_device_type=row["last_device_type"],
            last_room=row["last_room"],
            updated_at=str(row["updated_at"]),
        )

    # --- Structured preferences ---

    def set_preference(self, key: str, value: Any, category: str = "general") -> None:
        now = _utc_now_iso()
        payload = json.dumps(value)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO user_preferences (key, value_json, category, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    category = excluded.category,
                    updated_at = excluded.updated_at
                """,
                (key, payload, category, now),
            )
            self._conn.commit()

    def get_preference(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute(
                "SELECT value_json FROM user_preferences WHERE key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return default
        return json.loads(str(row["value_json"]))

    def get_all_preferences(self, category: str | None = None) -> dict[str, Any]:
        with self._lock:
            if category is not None:
                rows = self._conn.execute(
                    "SELECT key, value_json FROM user_preferences WHERE category = ? ORDER BY key",
                    (category,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT key, value_json FROM user_preferences ORDER BY key"
                ).fetchall()
        return {str(r["key"]): json.loads(str(r["value_json"])) for r in rows}

    # --- Long-term memories ---

    def find_active_by_normalized(self, normalized_content: str) -> MemoryRecord | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM memories
                WHERE active = 1 AND normalized_content = ?
                LIMIT 1
                """,
                (normalized_content,),
            ).fetchone()
        return self._row_to_memory(row) if row else None

    def insert_memory(
        self,
        *,
        memory_id: str,
        kind: str,
        content: str,
        normalized_content: str,
        tags: list[str],
        source_device: str | None,
        importance: int,
        embedding: list[float],
    ) -> MemoryRecord:
        now = _utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO memories (
                    id, kind, content, normalized_content, tags_json,
                    source_device, importance, embedding_json, created_at, updated_at, active
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    memory_id,
                    kind,
                    content,
                    normalized_content,
                    json.dumps(tags),
                    source_device,
                    importance,
                    json.dumps(embedding),
                    now,
                    now,
                ),
            )
            self._conn.commit()
        return MemoryRecord(
            id=memory_id,
            kind=kind,
            content=content,
            tags=tags,
            source_device=source_device,
            importance=importance,
            embedding=embedding,
            created_at=now,
            updated_at=now,
            active=True,
        )

    def get_memory(self, memory_id: str) -> MemoryRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM memories WHERE id = ? AND active = 1",
                (memory_id,),
            ).fetchone()
        return self._row_to_memory(row) if row else None

    def list_memories(
        self,
        *,
        kind: str | None = None,
        limit: int = 100,
    ) -> list[MemoryRecord]:
        with self._lock:
            if kind is not None:
                rows = self._conn.execute(
                    """
                    SELECT * FROM memories
                    WHERE active = 1 AND kind = ?
                    ORDER BY importance DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (kind, max(1, limit)),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM memories
                    WHERE active = 1
                    ORDER BY importance DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (max(1, limit),),
                ).fetchall()
        return [self._row_to_memory(r) for r in rows]

    def update_memory(
        self,
        memory_id: str,
        *,
        content: str | None = None,
        normalized_content: str | None = None,
        tags: list[str] | None = None,
        importance: int | None = None,
        embedding: list[float] | None = None,
    ) -> MemoryRecord | None:
        existing = self.get_memory(memory_id)
        if existing is None:
            return None

        new_content = content if content is not None else existing.content
        new_norm = normalized_content if normalized_content is not None else new_content.strip().lower()
        new_tags = tags if tags is not None else existing.tags
        new_importance = importance if importance is not None else existing.importance
        new_embedding = embedding if embedding is not None else existing.embedding
        now = _utc_now_iso()

        with self._lock:
            self._conn.execute(
                """
                UPDATE memories
                SET content = ?, normalized_content = ?, tags_json = ?,
                    importance = ?, embedding_json = ?, updated_at = ?
                WHERE id = ? AND active = 1
                """,
                (
                    new_content,
                    new_norm,
                    json.dumps(new_tags),
                    new_importance,
                    json.dumps(new_embedding),
                    now,
                    memory_id,
                ),
            )
            self._conn.commit()
        return self.get_memory(memory_id)

    def delete_memory(self, memory_id: str, *, hard: bool = False) -> bool:
        with self._lock:
            if hard:
                cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            else:
                cur = self._conn.execute(
                    "UPDATE memories SET active = 0, updated_at = ? WHERE id = ? AND active = 1",
                    (_utc_now_iso(), memory_id),
                )
            self._conn.commit()
            return cur.rowcount > 0

    def clear_memories(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories")
            self._conn.commit()
            return int(cur.rowcount)

    @staticmethod
    def _row_to_memory(row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(
            id=str(row["id"]),
            kind=str(row["kind"]),
            content=str(row["content"]),
            tags=list(json.loads(str(row["tags_json"]))),
            source_device=row["source_device"],
            importance=int(row["importance"]),
            embedding=list(json.loads(str(row["embedding_json"]))),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            active=bool(row["active"]),
        )
