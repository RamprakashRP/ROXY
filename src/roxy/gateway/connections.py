"""WebSocket connection manager for real-time bidirectional ROXY device links."""

from contextlib import suppress
from typing import Any

from fastapi import WebSocket


class ConnectionManager:
    """Tracks live WebSocket connections keyed by `device_id`."""

    def __init__(self) -> None:
        self._connections: dict[str, WebSocket] = {}

    async def connect(self, device_id: str, websocket: WebSocket) -> None:
        """Accept a WebSocket connection, replacing any stale socket for `device_id`."""
        await websocket.accept()
        previous = self._connections.get(device_id)
        self._connections[device_id] = websocket
        if previous is not None and previous is not websocket:
            with suppress(Exception):
                await previous.close(code=1000)

    def disconnect(self, device_id: str, websocket: WebSocket | None = None) -> None:
        """Remove `device_id` only if `websocket` matches the active connection."""
        current = self._connections.get(device_id)
        if current is None:
            return
        if websocket is None or current is websocket:
            self._connections.pop(device_id, None)

    def online_device_ids(self) -> set[str]:
        return set(self._connections.keys())

    async def send_json(self, device_id: str, payload: dict[str, Any]) -> bool:
        """Send JSON payload to a connected device; return False if offline or broken."""
        ws = self._connections.get(device_id)
        if ws is None:
            return False
        try:
            await ws.send_json(payload)
            return True
        except Exception:  # noqa: BLE001
            self.disconnect(device_id, ws)
            return False

    async def close_device(self, device_id: str, code: int = 4401) -> None:
        """Force-close a connected device socket (e.g., on token revocation)."""
        ws = self._connections.pop(device_id, None)
        if ws is not None:
            with suppress(Exception):
                await ws.close(code=code)
