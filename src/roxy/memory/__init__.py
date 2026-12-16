"""Unified persistent memory, preferences, and cross-device context for ROXY."""

from roxy.memory.embeddings import (
    EmbeddingProvider,
    GeminiEmbedder,
    LocalHashedEmbedder,
    cosine_similarity,
    lexical_overlap_score,
)
from roxy.memory.manager import MemoryManager, MemoryMatch
from roxy.memory.store import (
    ConversationTurnRecord,
    DeviceContextSnapshot,
    MemoryRecord,
    SQLiteMemoryStore,
)

__all__ = [
    "ConversationTurnRecord",
    "DeviceContextSnapshot",
    "EmbeddingProvider",
    "GeminiEmbedder",
    "LocalHashedEmbedder",
    "MemoryManager",
    "MemoryMatch",
    "MemoryRecord",
    "SQLiteMemoryStore",
    "cosine_similarity",
    "lexical_overlap_score",
]
