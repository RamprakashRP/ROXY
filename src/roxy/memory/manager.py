"""High-level unified memory manager for cross-device continuity and semantic recall."""

import re
from dataclasses import dataclass
from uuid import uuid4

from roxy.memory.embeddings import (
    EmbeddingProvider,
    LocalHashedEmbedder,
    cosine_similarity,
    lexical_overlap_score,
)
from roxy.memory.store import (
    ConversationTurnRecord,
    DeviceContextSnapshot,
    MemoryRecord,
    SQLiteMemoryStore,
)

MemoryKind = str  # "fact" | "preference" | "routine" | "episode" | "note"
_VALID_KINDS = frozenset({"fact", "preference", "routine", "episode", "note"})


@dataclass(frozen=True)
class MemoryMatch:
    """A recalled long-term memory paired with its combined relevance score."""

    record: MemoryRecord
    score: float


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


class MemoryManager:
    """Coordinates short-term turns, user preferences, and semantic long-term memory."""

    def __init__(
        self,
        store: SQLiteMemoryStore | None = None,
        embedder: EmbeddingProvider | None = None,
        *,
        default_session_id: str = "global",
    ) -> None:
        self.store = store if store is not None else SQLiteMemoryStore()
        self.embedder: EmbeddingProvider = (
            embedder if embedder is not None else LocalHashedEmbedder()
        )
        self.default_session_id = default_session_id

    # --- Short-term cross-device conversation buffer ---

    def save_turn(
        self,
        role: str,
        text: str,
        *,
        session_id: str | None = None,
        device_id: str | None = None,
        device_type: str | None = None,
        room: str | None = None,
    ) -> int:
        sid = session_id or self.default_session_id
        turn_id = self.store.append_turn(
            sid,
            role,
            text,
            device_id=device_id,
            device_type=device_type,
            room=room,
        )
        if device_id or device_type or room:
            self.store.update_session_device_state(
                sid,
                device_id=device_id,
                device_type=device_type,
                room=room,
            )
        return turn_id

    def load_recent_turns(
        self,
        *,
        session_id: str | None = None,
        limit: int = 40,
        include_archived: bool = False,
    ) -> list[ConversationTurnRecord]:
        return self.store.get_recent_turns(
            session_id or self.default_session_id,
            limit=limit,
            include_archived=include_archived,
        )

    def clear_short_term_history(self, *, session_id: str | None = None) -> int:
        return self.store.clear_turns(session_id or self.default_session_id)

    def get_active_device(self, *, session_id: str | None = None) -> DeviceContextSnapshot | None:
        return self.store.get_session_device_state(session_id or self.default_session_id)

    # --- Preferences ---

    def save_preference(self, key: str, value: object, *, category: str = "persona") -> None:
        self.store.set_preference(key, value, category=category)

    def load_preference(self, key: str, default: object = None) -> object:
        return self.store.get_preference(key, default=default)

    def load_all_preferences(self, *, category: str | None = None) -> dict[str, object]:
        return self.store.get_all_preferences(category=category)

    # --- Long-term semantic/episodic memories ---

    def remember(
        self,
        content: str,
        *,
        kind: str = "fact",
        tags: list[str] | None = None,
        source_device: str | None = None,
        importance: int = 3,
    ) -> tuple[MemoryRecord, bool]:
        """Store a long-term memory or refresh an existing identical entry."""
        cleaned = content.strip()
        if not cleaned:
            raise ValueError("Memory content cannot be empty")
        resolved_kind = kind.lower().strip() if kind else "fact"
        if resolved_kind not in _VALID_KINDS:
            resolved_kind = "fact"
        bounded_importance = max(1, min(5, int(importance)))
        cleaned_tags = sorted({t.strip().lower() for t in (tags or []) if t.strip()})
        norm = _normalize_text(cleaned)

        existing = self.store.find_active_by_normalized(norm)
        if existing is not None:
            merged_tags = sorted(set(existing.tags) | set(cleaned_tags))
            updated = self.store.update_memory(
                existing.id,
                tags=merged_tags,
                importance=max(existing.importance, bounded_importance),
            )
            return (updated or existing), False

        embedding_text = cleaned if not cleaned_tags else f"{cleaned} {' '.join(cleaned_tags)}"
        embedding = self.embedder.embed(embedding_text)
        memory_id = f"mem-{uuid4().hex[:8]}"
        record = self.store.insert_memory(
            memory_id=memory_id,
            kind=resolved_kind,
            content=cleaned,
            normalized_content=norm,
            tags=cleaned_tags,
            source_device=source_device,
            importance=bounded_importance,
            embedding=embedding,
        )
        return record, True

    def recall(
        self,
        query: str,
        *,
        limit: int = 5,
        min_score: float = 0.22,
        kind: str | None = None,
    ) -> list[MemoryMatch]:
        """Rank active memories by hybrid semantic vector + lexical overlap score."""
        cleaned = query.strip()
        if not cleaned:
            return []

        candidates = self.store.list_memories(kind=kind, limit=500)
        if not candidates:
            return []

        query_vec = self.embedder.embed(cleaned)
        matches: list[MemoryMatch] = []

        for mem in candidates:
            target_text = mem.content if not mem.tags else f"{mem.content} {' '.join(mem.tags)}"
            vec_sim = max(0.0, cosine_similarity(query_vec, mem.embedding))
            lex_sim = lexical_overlap_score(cleaned, target_text)
            # Blend lexical precision with semantic recall; require genuine signal
            combined = (0.45 * vec_sim) + (0.55 * lex_sim)
            if combined <= 0.0:
                continue
            importance_boost = 0.02 * (mem.importance - 3)
            final_score = round(min(1.0, max(0.0, combined + importance_boost)), 4)
            if final_score >= min_score:
                matches.append(MemoryMatch(record=mem, score=final_score))

        matches.sort(key=lambda m: (m.score, m.record.importance), reverse=True)
        return matches[: max(1, limit)]

    def list_memories(self, *, kind: str | None = None, limit: int = 50) -> list[MemoryRecord]:
        return self.store.list_memories(kind=kind, limit=limit)

    def edit_memory(
        self,
        memory_id: str,
        *,
        content: str | None = None,
        tags: list[str] | None = None,
        importance: int | None = None,
    ) -> MemoryRecord | None:
        new_norm = None
        new_vec = None
        if content is not None:
            cleaned = content.strip()
            if not cleaned:
                raise ValueError("Updated memory content cannot be empty")
            new_norm = _normalize_text(cleaned)
            tag_str = " ".join(tags) if tags else ""
            new_vec = self.embedder.embed(f"{cleaned} {tag_str}".strip())
            content = cleaned
        bounded_imp = max(1, min(5, int(importance))) if importance is not None else None
        return self.store.update_memory(
            memory_id,
            content=content,
            normalized_content=new_norm,
            tags=tags,
            importance=bounded_imp,
            embedding=new_vec,
        )

    def forget_memory(self, memory_id: str, *, hard: bool = False) -> bool:
        return self.store.delete_memory(memory_id, hard=hard)

    def forget_matching(self, query: str, *, limit: int = 3) -> list[MemoryRecord]:
        matches = self.recall(query, limit=limit, min_score=0.35)
        deleted: list[MemoryRecord] = []
        for match in matches:
            if self.store.delete_memory(match.record.id, hard=False):
                deleted.append(match.record)
        return deleted

    def clear_all_memories(self) -> int:
        return self.store.clear_memories()
