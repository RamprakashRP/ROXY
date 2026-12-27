"""Google Android TV control adapter translating ROXY TV intents into safe ADB commands."""

import argparse
import logging
import os
import re
import shlex
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Any, Protocol

from dotenv import load_dotenv

from roxy.clients.sdk import RoxyDeviceClient

logger = logging.getLogger(__name__)

# Android KeyEvent codes for Google Android TV over ADB
ADB_KEYEVENTS: dict[str, int] = {
    "on": 224,            # KEYCODE_WAKEUP
    "off": 223,           # KEYCODE_SLEEP
    "play": 126,          # KEYCODE_MEDIA_PLAY
    "pause": 127,         # KEYCODE_MEDIA_PAUSE
    "play_pause": 85,     # KEYCODE_MEDIA_PLAY_PAUSE
    "rewind": 89,         # KEYCODE_MEDIA_REWIND
    "fast_forward": 90,   # KEYCODE_MEDIA_FAST_FORWARD
    "mute": 164,          # KEYCODE_VOLUME_MUTE
    "unmute": 164,        # KEYCODE_VOLUME_MUTE (toggle)
    "mute_toggle": 164,   # KEYCODE_VOLUME_MUTE (toggle)
    "volume_up": 24,      # KEYCODE_VOLUME_UP
    "volume_down": 25,    # KEYCODE_VOLUME_DOWN
    "home": 3,            # KEYCODE_HOME
    "back": 4,            # KEYCODE_BACK
    "up": 19,             # KEYCODE_DPAD_UP
    "down": 20,           # KEYCODE_DPAD_DOWN
    "left": 21,           # KEYCODE_DPAD_LEFT
    "right": 22,          # KEYCODE_DPAD_RIGHT
    "select": 23,         # KEYCODE_DPAD_CENTER
    "settings": 176,      # KEYCODE_SETTINGS
    "backspace": 67,      # KEYCODE_DEL
    "enter": 66,          # KEYCODE_ENTER
    "space": 62,          # KEYCODE_SPACE
    "search": 84,         # KEYCODE_SEARCH
}

ALLOWED_TV_COMMANDS: frozenset[str] = frozenset(ADB_KEYEVENTS.keys()) | {
    "open_app",
    "play_media",
    "input_text",
}

_MAC_HEX_RE = re.compile(r"^[0-9a-fA-F]{12}$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_adb_text(raw_text: str) -> str:
    """Validate and strip control chars before passing text to `adb shell input text`."""
    cleaned = _CONTROL_CHAR_RE.sub("", raw_text or "").strip()
    if not cleaned:
        raise ValueError("Remote keyboard text cannot be empty")
    if len(cleaned) > 500:
        raise ValueError("Remote keyboard text cannot exceed 500 characters")
    return cleaned


def normalize_adb_target(target: str) -> str:
    """Normalize an ADB TCP target, defaulting to port 5555 when omitted."""
    cleaned = target.strip()
    if not cleaned:
        raise ValueError("TV ADB target cannot be empty")
    if ":" not in cleaned:
        return f"{cleaned}:5555"
    return cleaned


def build_wol_magic_packet(mac_address: str) -> bytes:
    """Build a standard 102-byte Wake-on-LAN UDP magic packet from a MAC address."""
    hex_digits = re.sub(r"[:-]", "", mac_address.strip())
    if not _MAC_HEX_RE.fullmatch(hex_digits):
        raise ValueError(f"Invalid MAC address '{mac_address}' (expected format AA:BB:CC:DD:EE:FF)")
    mac_bytes = bytes.fromhex(hex_digits)
    return b"\xff" * 6 + mac_bytes * 16


def send_wol_packet(
    mac_address: str,
    *,
    broadcast_ip: str = "255.255.255.255",
    port: int = 9,
) -> bool:
    """Best-effort UDP broadcast of a Wake-on-LAN magic packet."""
    packet = build_wol_magic_packet(mac_address)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(packet, (broadcast_ip, port))
        return True
    except OSError as exc:
        logger.warning("Wake-on-LAN broadcast failed for %s: %s", mac_address, exc)
        return False


@dataclass(frozen=True)
class CommandExecutionResult:
    """Result of executing or simulating an ADB command."""

    command: list[str]
    returncode: int
    stdout: str
    stderr: str
    dry_run: bool = False


class SubprocessRunner(Protocol):
    """Protocol for running system commands cleanly (mockable in tests)."""

    def run(self, args: list[str]) -> CommandExecutionResult:
        ...


class DefaultSubprocessRunner:
    """Executes allowlisted ADB commands via `subprocess.run` without shell=True."""

    def __init__(self, *, timeout_seconds: float = 5.0) -> None:
        self.timeout_seconds = timeout_seconds

    def run(self, args: list[str]) -> CommandExecutionResult:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=self.timeout_seconds,
            check=False,
        )
        return CommandExecutionResult(
            command=args,
            returncode=proc.returncode,
            stdout=proc.stdout.strip(),
            stderr=proc.stderr.strip(),
            dry_run=False,
        )


class AndroidTVAdapter:
    """Consumes queued `google-android-tv` actions and executes safe ADB keyevents."""

    def __init__(
        self,
        *,
        adb_target: str = "192.168.1.50:5555",
        adb_binary: str = "adb",
        dry_run: bool = False,
        runner: SubprocessRunner | None = None,
        tv_mac: str | None = None,
        wol_broadcast: str = "255.255.255.255",
        auto_connect: bool = True,
    ) -> None:
        self.adb_target = normalize_adb_target(adb_target)
        self.adb_binary = adb_binary.strip() or "adb"
        self.dry_run = dry_run
        self.runner: SubprocessRunner = (
            runner if runner is not None else DefaultSubprocessRunner()
        )
        self.tv_mac = tv_mac.strip() if tv_mac and tv_mac.strip() else None
        self.wol_broadcast = wol_broadcast.strip() or "255.255.255.255"
        self.auto_connect = auto_connect

    def connect(self) -> CommandExecutionResult:
        """Connect ADB to the target TV over TCP/IP."""
        args = [self.adb_binary, "connect", self.adb_target]
        if self.dry_run:
            logger.info("AndroidTV dry-run connect: %s", " ".join(args))
            return CommandExecutionResult(
                command=args,
                returncode=0,
                stdout="dry-run connected",
                stderr="",
                dry_run=True,
            )
        return self.runner.run(args)

    def build_adb_command(self, tv_command: str) -> list[str]:
        """Build an allowlisted ADB shell keyevent argument list."""
        cmd_key = tv_command.strip().lower()
        if cmd_key not in ADB_KEYEVENTS:
            valid = ", ".join(sorted(ADB_KEYEVENTS))
            raise ValueError(f"Unsupported Android TV command '{tv_command}'. Valid: {valid}")
        keycode = str(ADB_KEYEVENTS[cmd_key])
        return [
            self.adb_binary,
            "-s",
            self.adb_target,
            "shell",
            "input",
            "keyevent",
            keycode,
        ]

    def execute_tv_command(self, tv_command: str) -> CommandExecutionResult:
        cmd_key = tv_command.strip().lower()
        args = self.build_adb_command(cmd_key)
        if self.dry_run:
            logger.info("AndroidTV dry-run: %s", " ".join(args))
            return CommandExecutionResult(
                command=args,
                returncode=0,
                stdout="dry-run",
                stderr="",
                dry_run=True,
            )

        if cmd_key == "on" and self.tv_mac:
            send_wol_packet(self.tv_mac, broadcast_ip=self.wol_broadcast)

        res = self.runner.run(args)
        if res.returncode != 0 and self.auto_connect:
            logger.info("ADB command failed (rc=%s); attempting adb connect %s", res.returncode, self.adb_target)
            conn = self.connect()
            if conn.returncode == 0:
                res = self.runner.run(args)
        return res

    def build_adb_text_command(self, text: str) -> list[str]:
        """Build a shell-escaped `adb shell input text` command list."""
        cleaned = sanitize_adb_text(text)
        adb_encoded = cleaned.replace(" ", "%s")
        return [
            self.adb_binary,
            "-s",
            self.adb_target,
            "shell",
            "input",
            "text",
            shlex.quote(adb_encoded),
        ]

    def execute_tv_text(
        self, text: str, *, submit: bool = False
    ) -> CommandExecutionResult:
        """Type text onto the focused Android TV field and optionally press Enter."""
        args = self.build_adb_text_command(text)
        if self.dry_run:
            logger.info("AndroidTV dry-run text: %s", " ".join(args))
            return CommandExecutionResult(
                command=args,
                returncode=0,
                stdout="dry-run-text",
                stderr="",
                dry_run=True,
            )

        res = self.runner.run(args)
        if res.returncode != 0 and self.auto_connect:
            conn = self.connect()
            if conn.returncode == 0:
                res = self.runner.run(args)

        if submit and res.returncode == 0:
            enter_res = self.execute_tv_command("enter")
            if enter_res.returncode != 0:
                return enter_res
        return res

    def poll_and_execute(self, client: RoxyDeviceClient) -> list[dict[str, Any]]:
        """Fetch queued actions from ROXY Gateway and run each TV action."""
        actions = client.pop_device_actions("google-android-tv")
        results: list[dict[str, Any]] = []
        for action in actions:
            payload = action.get("payload") or {}
            action_type = str(action.get("action_type", "")).strip().lower()
            tv_cmd = str(payload.get("command", "")).strip()
            try:
                if action_type == "tv_input_text" or tv_cmd.lower() == "input_text":
                    exec_res = self.execute_tv_text(
                        str(payload.get("text", "")),
                        submit=bool(payload.get("submit", False)),
                    )
                    label = tv_cmd or "input_text"
                else:
                    exec_res = self.execute_tv_command(tv_cmd)
                    label = tv_cmd
                results.append(
                    {
                        "action_id": action.get("action_id"),
                        "command": label,
                        "ok": exec_res.returncode == 0,
                        "returncode": exec_res.returncode,
                        "dry_run": exec_res.dry_run,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                results.append(
                    {
                        "action_id": action.get("action_id"),
                        "command": tv_cmd,
                        "ok": False,
                        "error": str(exc),
                    }
                )
        return results


def run_tv_bridge_loop(
    client: RoxyDeviceClient,
    adapter: AndroidTVAdapter,
    *,
    poll_interval_seconds: float = 1.5,
    once: bool = False,
) -> int:
    """Continuously poll ROXY Gateway for queued TV actions and run them locally."""
    interval = max(0.5, float(poll_interval_seconds))
    backoff = interval
    while True:
        try:
            executed = adapter.poll_and_execute(client)
            backoff = interval
            for item in executed:
                status = "OK" if item.get("ok") else f"ERR ({item.get('error') or item.get('returncode')})"
                print(f"[ROXY TV] {item.get('command')!r} -> {status}", flush=True)
        except KeyboardInterrupt:
            print("\n[ROXY TV] Bridge stopped cleanly.", flush=True)
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"[ROXY TV] Poll error ({exc}); retrying in {backoff:.1f}s...", file=sys.stderr, flush=True)
            time.sleep(backoff)
            backoff = min(30.0, backoff * 1.5)
            if once:
                return 1
            continue

        if once:
            return 0
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            print("\n[ROXY TV] Bridge stopped cleanly.", flush=True)
            return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for the local Google Android TV ADB bridge worker (`roxy-tv`)."""
    load_dotenv()

    parser = argparse.ArgumentParser(
        prog="roxy-tv",
        description="Local ADB bridge polling ROXY Gateway for Google Android TV commands.",
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("ROXY_PUBLIC_URL") or "https://roxy.ramprakashraja.dev",
        help="ROXY Gateway base URL (default: ROXY_PUBLIC_URL or https://roxy.ramprakashraja.dev)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("ROXY_TV_DEVICE_TOKEN") or os.environ.get("ROXY_DEVICE_TOKEN") or "",
        help="Device Bearer token registered on ROXY Gateway (or set ROXY_TV_DEVICE_TOKEN)",
    )
    parser.add_argument(
        "--device-id",
        default=os.environ.get("ROXY_TV_DEVICE_ID") or "bedroom-google-tv",
        help="Registered device_id (default: bedroom-google-tv)",
    )
    parser.add_argument(
        "--tv-ip",
        default=os.environ.get("ROXY_TV_ADB_TARGET") or "",
        help="TV IP or IP:PORT for ADB over Wi-Fi (e.g. 192.168.1.50 or 192.168.1.50:5555)",
    )
    parser.add_argument(
        "--tv-mac",
        default=os.environ.get("ROXY_TV_MAC_ADDRESS") or "",
        help="Optional TV Wi-Fi/Ethernet MAC address for Wake-on-LAN before KEYCODE_WAKEUP",
    )
    parser.add_argument(
        "--adb-bin",
        default=os.environ.get("ROXY_ADB_BINARY") or "adb",
        help="Path to adb executable (default: adb)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=float(os.environ.get("ROXY_TV_POLL_INTERVAL") or 1.5),
        help="Gateway polling interval in seconds (minimum 0.5, default 1.5)",
    )
    parser.add_argument(
        "--connect-now",
        action="store_true",
        help="Run `adb connect <tv-ip>` on startup before polling",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Poll once and exit (useful for sanity checks)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log ADB commands without running adb",
    )

    args = parser.parse_args(argv)
    if not args.token.strip():
        parser.error("Missing device token. Pass --token <bearer_token> or set ROXY_TV_DEVICE_TOKEN.")
    tv_target = args.tv_ip.strip() or ("192.168.1.50:5555" if args.dry_run else "")
    if not tv_target:
        parser.error("Missing TV IP. Pass --tv-ip <ip[:5555]> or set ROXY_TV_ADB_TARGET.")

    adapter = AndroidTVAdapter(
        adb_target=tv_target,
        adb_binary=args.adb_bin,
        dry_run=args.dry_run,
        tv_mac=args.tv_mac or None,
    )
    if args.connect_now:
        conn = adapter.connect()
        print(f"[ROXY TV] adb connect {adapter.adb_target}: rc={conn.returncode} {conn.stdout or conn.stderr}", flush=True)

    client = RoxyDeviceClient(
        base_url=args.url,
        bearer_token=args.token.strip(),
        device_id=args.device_id.strip(),
        device_type="google-android-tv",
        room="bedroom",
    )
    print(
        f"[ROXY TV] Polling {args.url}/v1/devices/google-android-tv/actions -> ADB {adapter.adb_target} "
        f"(every {max(0.5, args.interval):.1f}s{' [DRY-RUN]' if args.dry_run else ''})",
        flush=True,
    )
    return run_tv_bridge_loop(client, adapter, poll_interval_seconds=args.interval, once=args.once)


if __name__ == "__main__":
    raise SystemExit(main())
