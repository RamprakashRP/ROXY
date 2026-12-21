"""Ephemeral chat retention, auto-titling, pre-purge memory distillation & Saved Chats (Module 20)."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from roxy.memory.manager import MemoryManager
from roxy.memory.store import ConversationTurnRecord, SavedChatRecord

_TRIVIAL_NOISE_RE = re.compile(
    r"^\s*(?:hi|hey|hello|ok|okay|yes|no|thanks|thank you|stop|cancel|mute|unmute|pause|play|"
    r"what time|status|save this chat|turn (?:on|off))\b",
    re.IGNORECASE,
)

_TITLE_PREFIX_RE = re.compile(
    r"^(?:(?:hey|hi|ok|okay)\s+roxy[,:\s]+|roxy[,:\s]+)?(?:(?:can|could|would|will)\s+you\s+|please\s+)*(?:help\s+me\s+(?:with|on)\s+|explain\s+(?:briefly\s+|to\s+me\s+)?|tell\s+me\s+about\s+|what\s+(?:is|are)\s+|how\s+(?:do\s+i|to)\s+)?",
    re.IGNORECASE,
)

_STOP_WORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "could", "do",
        "does", "explain", "for", "from", "have", "help", "hey", "hi", "how", "i", "in",
        "into", "is", "it", "its", "just", "many", "me", "much", "my", "of", "on", "or",
        "our", "please", "roxy", "save", "should", "so", "some", "tell", "that", "the",
        "their", "them", "there", "these", "this", "to", "us", "was", "we", "what",
        "when", "where", "which", "who", "will", "with", "would", "you", "your",
    }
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


def auto_title_conversation(turns: list[ConversationTurnRecord]) -> str:
    """Generate a concise topic title at 0 LLM tokens from what the conversation covered."""
    user_texts = []
    for t in turns:
        if t.role != "user":
            continue
        cleaned = _TITLE_PREFIX_RE.sub("", " ".join(t.text.split()).strip()).strip(" ?!.,:")
        is_pure_noise = not cleaned or (
            _TRIVIAL_NOISE_RE.match(t.text) is not None
            and (
                len(cleaned.split()) < 2
                or re.match(r"^\s*save\s+this\s+chat\b", t.text, re.IGNORECASE) is not None
            )
        )
        if is_pure_noise:
            continue
        user_texts.append(cleaned or t.text.strip())
    if not user_texts:
        user_texts = [" ".join(t.text.split()).strip() for t in turns if t.text.strip()]
    if not user_texts:
        return f"Saved Chat ({datetime.now().strftime('%b %d %H:%M')})"

    # Prefer the first substantive user prompt cleaned of conversational fluff
    for candidate in user_texts:
        stripped = _TITLE_PREFIX_RE.sub("", candidate).strip(" ?!.,:")
        words = [w.strip(",.?!:;\"'()") for w in stripped.split() if w.strip(",.?!:;\"'()")]
        meaningful = [w for w in words if w.lower() not in _STOP_WORDS]
        if len(meaningful) >= 2:
            chosen = meaningful[:5] if len(words) > 6 else words[:6]
            title = " ".join(
                w if (w.isupper() or any(c.isupper() for c in w[1:])) else w.capitalize()
                for w in chosen
            )
            return title[:56].rstrip(" -:")

    # Fallback: top frequent keywords across the whole conversation
    counts: Counter[str] = Counter()
    for text in user_texts:
        for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9-]{2,}", text):
            if tok.lower() not in _STOP_WORDS:
                counts[tok] += 1
    if counts:
        top = [word.capitalize() if word.islower() else word for word, _ in counts.most_common(4)]
        return " ".join(top)[:56]

    return f"Saved Chat ({datetime.now().strftime('%b %d %H:%M')})"


@dataclass(frozen=True)
class RetentionSweepResult:
    """Summary of one pre-purge distillation + timed chat deletion batch."""

    scanned_turns: int
    distilled_memories: int
    deleted_turns: int


class ChatRetentionManager:
    """Coordinates standalone Saved Chats (with device provenance) and timed TTL cleanup."""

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
        """Archive unarchived active turns as their own standalone Saved Chat with device tags."""
        turns = self.memory.load_recent_turns(
            session_id=session_id,
            limit=limit,
            include_archived=False,
        )
        if not turns:
            return None

        resolved_title = (title or "").strip() or auto_title_conversation(turns)

        used_devices: list[str] = []
        for turn in turns:
            tag = (turn.device_type or turn.device_id or "").strip()
            if tag and tag not in used_devices:
                used_devices.append(tag)
        fallback_tag = (device_type or device_id or "").strip()
        if fallback_tag and fallback_tag not in used_devices:
            used_devices.append(fallback_tag)
        origin_device = used_devices[0] if used_devices else (fallback_tag or None)

        lines = []
        for turn in turns:
            speaker = "You" if turn.role == "user" else "ROXY"
            dev_tag = turn.device_type or turn.device_id
            prefix = f"[{speaker} · {dev_tag}]" if dev_tag and turn.role == "user" else f"[{speaker}]"
            lines.append(f"{prefix} {turn.text}")
        transcript = "\n".join(lines)

        chat_id = f"chat-{uuid4().hex[:8]}"
        self.memory.store.mark_turns_saved(session_id, chat_id, [t.id for t in turns])
        record = self.memory.store.insert_saved_chat(
            chat_id=chat_id,
            session_id=session_id,
            title=resolved_title,
            transcript=transcript,
            device_id=device_id,
            device_type=device_type,
            turn_count=len(turns),
            origin_device=origin_device,
            used_devices=used_devices,
        )

        last_user = next((t.text for t in reversed(turns) if t.role == "user"), "")
        last_snip = " ".join(last_user.split())[:120]
        dev_summary = ", ".join(used_devices) if used_devices else "device"
        summary_mem = f"Saved chat '{resolved_title}' (via {dev_summary}): {last_snip}"
        self.memory.remember(
            summary_mem,
            kind="episode",
            tags=["saved_chat", record.id, *used_devices],
            source_device=origin_device,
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
