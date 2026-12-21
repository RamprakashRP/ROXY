"""Ephemeral chat retention, pre-purge memory distillation, and explicit Saved Chats (Module 20)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from roxy.memory.manager import MemoryManager
from roxy.memory.store import SavedChatRecord

_TRIVIAL_NOISE_RE = re.compile(
    r"^\s*(?:hi|hey|hello|ok|okay|yes|no|thanks|thank you|stop|cancel|mute|unmute|pause|play|"
    r"what time|status|save this chat|turn (?:on|off))\b",
    re.IGNORECASE,
)

_DURABLE_SIGNAL_RES: list[tuple[str, re.Pattern[str]]] = [
    (
        "preference",
        re.compile(
            r"\b(?:i\s+(?:prefer|love|hate|dislike|always\s+use|never\s+eat|avoid)|my\s+favorite)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "routine",
        re.compile(
            r"\b(?:my\s+(?:exam|interview|class|deadline|flight|meeting|shift|appointment|sleep\s+schedule)\s+is)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "fact",
        re.compile(
            r"\b(?:i\s+(?:live\s+in|moved\s+to|work\s+at|study\s+at|am\s+allergic\s+to|got\s+a)|my\s+(?:friend|girlfriend|mom|dad|sister|brother|professor|supervisor|goal|project)\b)",
            re.IGNORECASE,
        ),
    ),
]


def extract_durable_fact(user_text: str) -> tuple[str, str] | None:
    """Heuristically identify high-signal user facts before an expiring chat batch is purged."""
    cleaned = " ".join((user_text or "").split()).strip()
    if len(cleaned) < 16 or len(cleaned) > 320:
        return None
    if cleaned.endswith("?") or _TRIVIAL_NOISE_RE.match(cleaned):
        return None

    for kind, pattern in _DURABLE_SIGNAL_RES:
        if pattern.search(cleaned):
            return kind, cleaned
    return None


@dataclass(frozen=True)
class RetentionSweepResult:
    """Summary of one pre-purge distillation + timed chat deletion batch."""

    scanned_turns: int
    distilled_memories: int
    deleted_turns: int


class ChatRetentionManager:
    """Coordinates explicit `Save this chat` snapshots and timed cleanup with pre-purge recall."""

    def __init__(self, memory: MemoryManager) -> None:
        self.memory = memory

    def save_conversation(
        self,
        session_id: str,
        *,
        title: str | None = None,
        device_id: str | None = None,
        device_type: str | None = None,
        limit: int = 80,
    ) -> SavedChatRecord | None:
        """Pin active session turns and archive the transcript permanently in `saved_chats`."""
        turns = self.memory.load_recent_turns(session_id=session_id, limit=limit)
        if not turns:
            return None

        resolved_title = (title or "").strip()
        if not resolved_title:
            first_user = next((t.text for t in turns if t.role == "user"), turns[0].text)
            snippet = " ".join(first_user.split())[:60]
            resolved_title = snippet or f"Saved Chat ({datetime.now().strftime('%b %d %H:%M')})"

        lines = []
        for turn in turns:
            speaker = "You" if turn.role == "user" else "ROXY"
            lines.append(f"[{speaker}] {turn.text}")
        transcript = "\n".join(lines)

        self.memory.store.pin_session_turns(session_id)
        record = self.memory.store.insert_saved_chat(
            chat_id=f"chat-{uuid4().hex[:8]}",
            session_id=session_id,
            title=resolved_title,
            transcript=transcript,
            device_id=device_id,
            device_type=device_type,
            turn_count=len(turns),
        )

        last_user = next((t.text for t in reversed(turns) if t.role == "user"), "")
        last_snip = " ".join(last_user.split())[:120]
        summary_mem = f"Saved chat '{resolved_title}' ({len(turns)} messages): {last_snip}"
        self.memory.remember(
            summary_mem,
            kind="episode",
            tags=["saved_chat", record.id, session_id],
            source_device=device_id,
            importance=4,
        )
        return record

    def prune_expired_chats(
        self,
        *,
        retention_hours: float = 24.0,
        now: datetime | None = None,
        batch_limit: int = 500,
    ) -> RetentionSweepResult:
        """Promote durable user facts from expired unpinned turns, then batch-delete old turns."""
        if retention_hours <= 0:
            return RetentionSweepResult(scanned_turns=0, distilled_memories=0, deleted_turns=0)

        ref = now if now is not None else datetime.now(UTC)
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=UTC)
        cutoff_iso = (ref - timedelta(hours=retention_hours)).isoformat()

        expired = self.memory.store.get_expired_unpinned_turns(cutoff_iso, limit=batch_limit)
        if not expired:
            return RetentionSweepResult(scanned_turns=0, distilled_memories=0, deleted_turns=0)

        distilled = 0
        for turn in expired:
            if turn.role != "user":
                continue
            extracted = extract_durable_fact(turn.text)
            if extracted is None:
                continue
            kind, fact_text = extracted
            tags = ["auto_distilled"]
            if turn.device_type:
                tags.append(turn.device_type)
            _, created = self.memory.remember(
                fact_text,
                kind=kind,
                tags=tags,
                source_device=turn.device_id,
                importance=3,
            )
            if created:
                distilled += 1

        deleted = self.memory.store.delete_turns_by_ids([t.id for t in expired])
        return RetentionSweepResult(
            scanned_turns=len(expired),
            distilled_memories=distilled,
            deleted_turns=deleted,
        )
