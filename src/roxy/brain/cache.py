"""Normalized TTL response cache for repeated zero-cost informational hits."""

import re
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

from roxy.brain.persona import PersonaProfile

_NON_CACHEABLE_SIGNAL = re.compile(
    r"\b("
    r"now|today|tonight|yesterday|tomorrow|current|currently|latest|recent|"
    r"time|date|weather|news|score|price|stock|my|mine|remember|earlier|previous|"
    r"send|text|email|message|call me"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CacheEntry:
    """Cached reply stored with insertion timestamp."""

    reply_text: str
    model_name: str
    created_at: float


class ResponseCache:
    """Bounded LRU+TTL cache for pure informational queries."""

    def __init__(
        self,
        *,
        ttl_seconds: int = 900,
        max_entries: int = 256,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._clock = clock or time.monotonic
        self._entries: OrderedDict[tuple[str, str, str, str], CacheEntry] = OrderedDict()

    @staticmethod
    def normalize_query(text: str) -> str:
        collapsed = re.sub(r"\s+", " ", text.strip().lower())
        return collapsed.rstrip("?!., ")

    @staticmethod
    def is_cacheable(user_text: str, *, used_tools: bool = False) -> bool:
        if used_tools:
            return False
        if len(user_text.strip()) < 4 or len(user_text.strip()) > 300:
            return False
        return _NON_CACHEABLE_SIGNAL.search(user_text) is None

    def _make_key(self, user_text: str, persona: PersonaProfile) -> tuple[str, str, str, str]:
        return (
            self.normalize_query(user_text),
            persona.honorific.lower(),
            persona.flirt_level,
            persona.response_mode,
        )

    def get(self, user_text: str, persona: PersonaProfile) -> CacheEntry | None:
        if not self.is_cacheable(user_text):
            return None
        key = self._make_key(user_text, persona)
        entry = self._entries.get(key)
        if entry is None:
            return None
        if (self._clock() - entry.created_at) > self.ttl_seconds:
            del self._entries[key]
            return None
        self._entries.move_to_end(key)
        return entry

    def put(
        self,
        user_text: str,
        persona: PersonaProfile,
        *,
        reply_text: str,
        model_name: str,
        used_tools: bool = False,
    ) -> None:
        if not reply_text.strip() or not self.is_cacheable(user_text, used_tools=used_tools):
            return
        key = self._make_key(user_text, persona)
        self._entries[key] = CacheEntry(
            reply_text=reply_text,
            model_name=model_name,
            created_at=self._clock(),
        )
        self._entries.move_to_end(key)
        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)
