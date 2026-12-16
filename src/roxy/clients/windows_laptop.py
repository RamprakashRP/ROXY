"""Lightweight Windows Laptop (HP OMEN 16) client wrapper for ROXY."""

import platform
import webbrowser
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from roxy.clients.sdk import RoxyDeviceClient


@dataclass(frozen=True)
class LaptopStatus:
    """Lightweight machine status snapshot (zero heavy polling)."""

    hostname: str
    os_name: str
    os_release: str
    machine: str


def safe_open_url(url: str) -> bool:
    """Open only http/https URLs in the default browser (blocks file:// or local schemes)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Only valid http/https URLs are allowed, got '{url}'")
    return bool(webbrowser.open(url.strip()))


class WindowsLaptopClient:
    """Minimal-footprint companion client for the HP OMEN 16 Windows laptop."""

    def __init__(self, sdk_client: RoxyDeviceClient) -> None:
        self.sdk = sdk_client

    @staticmethod
    def get_machine_status() -> LaptopStatus:
        return LaptopStatus(
            hostname=platform.node(),
            os_name=platform.system(),
            os_release=platform.release(),
            machine=platform.machine(),
        )

    def ask(self, text: str, *, speak_reply: bool = False) -> dict[str, Any]:
        """Send a prompt from the laptop to the central ROXY Gateway."""
        resp = self.sdk.send_turn(text, modality="text")
        if speak_reply and resp.get("reply_text"):
            audio_bytes = self.sdk.speak(str(resp["reply_text"]))
            resp["audio_bytes_len"] = len(audio_bytes)
        return resp
