"""Reusable lightweight HTTP/WebSocket SDK for ROXY device clients & bridges."""

from typing import Any

import httpx


class RoxyDeviceClient:
    """Client SDK for devices talking to the central ROXY Gateway."""

    def __init__(
        self,
        *,
        base_url: str,
        bearer_token: str,
        device_id: str,
        device_type: str,
        room: str | None = "bedroom",
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.bearer_token = bearer_token
        self.device_id = device_id
        self.device_type = device_type
        self.room = room
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.bearer_token}"}

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            headers=self._headers(),
            timeout=self.timeout_seconds,
            transport=self._transport,
        )

    def health(self) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get("/health")
            resp.raise_for_status()
            return dict(resp.json())

    def send_turn(
        self,
        text: str,
        *,
        modality: str = "text",
        reply_target_device_id: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "text": text,
            "device_id": self.device_id,
            "device_type": self.device_type,
            "room": self.room,
            "modality": modality,
        }
        if reply_target_device_id:
            payload["reply_target_device_id"] = reply_target_device_id
        with self._client() as client:
            resp = client.post("/v1/chat", json=payload)
            resp.raise_for_status()
            return dict(resp.json())

    def speak(self, text: str, *, preset_id: str | None = None) -> bytes:
        payload: dict[str, Any] = {"text": text}
        if preset_id:
            payload["preset_id"] = preset_id
        with self._client() as client:
            resp = client.post("/v1/voice/speak", json=payload)
            resp.raise_for_status()
            return resp.content

    def pop_pending_notifications(self) -> list[dict[str, Any]]:
        with self._client() as client:
            resp = client.get("/v1/notifications/pending")
            resp.raise_for_status()
            return list(resp.json())

    def pop_device_actions(self, target_device_type: str | None = None) -> list[dict[str, Any]]:
        dev_type = target_device_type or self.device_type
        with self._client() as client:
            resp = client.get(f"/v1/devices/{dev_type}/actions")
            resp.raise_for_status()
            return list(resp.json())
