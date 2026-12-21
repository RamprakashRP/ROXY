"""Context-aware device routing and same-room collision deduplication."""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_DEVICE_PRIORITIES: dict[str, int] = {
    "rayban-meta": 100,
    "samsung-watch9": 95,
    "samsung-s26-ultra": 90,
    "windows-laptop": 80,
    "samsung-tab-s12": 75,
    "android-tablet": 75,
    "echo-dot": 70,
    "google-android-tv": 60,
    "cli": 50,
}


def default_priority_for(device_type: str) -> int:
    """Return default arbitration priority for a device type."""
    return DEFAULT_DEVICE_PRIORITIES.get(device_type.strip().lower(), 50)


def _normalize_utterance(text: str) -> str:
    collapsed = re.sub(r"\s+", " ", text.strip().lower())
    return collapsed.rstrip("?!., ")


@dataclass
class _RecentUtterance:
    normalized_text: str
    room_key: str
    device_id: str
    priority: int
    timestamp: float


class DeviceContextArbitrator:
    """Prevents duplicate execution when nearby mics hear the same utterance.

    Particularly important when multiple devices share one room (e.g., bedroom).
    """

    def __init__(
        self,
        *,
        dedup_window_seconds: float = 2.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.dedup_window_seconds = max(0.0, dedup_window_seconds)
        self._clock = clock or time.monotonic
        self._recent: list[_RecentUtterance] = []
        self.last_active_device_id: str | None = None

    def should_deduplicate(
        self,
        *,
        text: str,
        device_id: str,
        room: str | None,
        priority: int,
    ) -> bool:
        """Return True if another device in the same room already handled this utterance."""
        if self.dedup_window_seconds <= 0.0:
            self.last_active_device_id = device_id
            return False

        now = self._clock()
        self._recent = [
            item for item in self._recent if (now - item.timestamp) <= self.dedup_window_seconds
        ]

        norm = _normalize_utterance(text)
        room_key = (room or "default").strip().lower()

        for item in self._recent:
            if (
                item.room_key == room_key
                and item.normalized_text == norm
                and item.device_id != device_id
            ):
                # Suppress duplicate from another device in the same room
                return True

        self._recent.append(
            _RecentUtterance(
                normalized_text=norm,
                room_key=room_key,
                device_id=device_id,
                priority=priority,
                timestamp=now,
            )
        )
        self.last_active_device_id = device_id
        return False

    def resolve_reply_target(
        self,
        *,
        source_device_id: str,
        explicit_target_device_id: str | None,
        online_device_ids: set[str],
    ) -> str:
        """Choose target device for the response (explicit online target or source device)."""
        if explicit_target_device_id and explicit_target_device_id in online_device_ids:
            return explicit_target_device_id
        return source_device_id
