"""Google Android TV control adapter translating ROXY TV intents into safe ADB commands."""

import argparse
import logging
import os
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from roxy.clients.sdk import RoxyDeviceClient

logger = logging.getLogger(__name__)

# Android KeyEvent codes for Google Android TV over ADB
ADB_KEYEVENTS: dict[str, int] = {
    "on": 224,          # KEYCODE_WAKEUP
    "off": 223,         # KEYCODE_SLEEP
    "play": 126,        # KEYCODE_MEDIA_PLAY
    "pause": 127,       # KEYCODE_MEDIA_PAUSE
    "play_pause": 85,   # KEYCODE_MEDIA_PLAY_PAUSE
    "mute": 164,        # KEYCODE_VOLUME_MUTE
    "unmute": 164,      # KEYCODE_VOLUME_MUTE (toggle)
    "volume_up": 24,    # KEYCODE_VOLUME_UP
    "volume_down": 25,  # KEYCODE_VOLUME_DOWN
    "home": 3,          # KEYCODE_HOME
    "back": 4,          # KEYCODE_BACK
}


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
    ) -> None:
        self.adb_target = adb_target.strip()
        self.adb_binary = adb_binary.strip() or "adb"
        self.dry_run = dry_run
        self.runner: SubprocessRunner = (
            runner if runner is not None else DefaultSubprocessRunner()
        )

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
        args = self.build_adb_command(tv_command)
        if self.dry_run:
            logger.info("AndroidTV dry-run: %s", " ".join(args))
            return CommandExecutionResult(
                command=args,
                returncode=0,
                stdout="dry-run",
                stderr="",
                dry_run=True,
            )
        return self.runner.run(args)

    def poll_and_execute(self, client: RoxyDeviceClient) -> list[dict[str, Any]]:
        """Fetch queued actions from ROXY Gateway and run each TV action."""
        actions = client.pop_device_actions("google-android-tv")
        results: list[dict[str, Any]] = []
        for action in actions:
            payload = action.get("payload") or {}
            tv_cmd = str(payload.get("command", "")).strip()
            try:
                exec_res = self.execute_tv_command(tv_cmd)
                results.append(
                    {
                        "action_id": action.get("action_id"),
                        "command": tv_cmd,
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


def normalize_adb_target(raw_target: str) -> str:
    """Normalize TV IP or `host:port` target, defaulting ADB TCP port to 5555."""
    cleaned = raw_target.strip()
    if not cleaned:
        raise ValueError("TV ADB target cannot be empty.")
    return cleaned if ":" in cleaned else f"{cleaned}:5555"


def run_tv_bridge_loop(
    client: RoxyDeviceClient,
    adapter: AndroidTVAdapter,
    *,
    interval_seconds: float = 2.5,
    once: bool = False,
) -> list[dict[str, Any]]:
    """Poll ROXY Gateway for queued Android TV commands and execute via ADB."""
    sleep_s = max(0.5, float(interval_seconds))
    last_results: list[dict[str, Any]] = []
    while True:
        try:
            last_results = adapter.poll_and_execute(client)
            for item in last_results:
                status = "OK" if item.get("ok") else f"ERR ({item.get('error', item.get('returncode'))})"
                print(f"[ROXY TV] command={item.get('command')} -> {status}")
        except KeyboardInterrupt:
            print("\n[ROXY TV] Stopped.")
            break
        except Exception as exc:  # noqa: BLE001
            logger.warning("TV bridge poll failed (retrying in %.1fs): %s", sleep_s, exc)
        if once:
            break
        try:
            time.sleep(sleep_s)
        except KeyboardInterrupt:
            print("\n[ROXY TV] Stopped.")
            break
    return last_results


def build_arg_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for the ROXY Google Android TV ADB bridge."""
    parser = argparse.ArgumentParser(
        prog="roxy-tv-bridge",
        description="Poll ROXY Cloud Gateway for bedroom Google Android TV commands and run allowlisted ADB keyevents.",
    )
    parser.add_argument(
        "--gateway-url",
        default=os.getenv("ROXY_GATEWAY_URL", "https://roxy.ramprakashraja.dev"),
        help="ROXY Gateway base URL (default: ROXY_GATEWAY_URL or https://roxy.ramprakashraja.dev).",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("ROXY_TV_TOKEN", ""),
        help="Device Bearer token registered as device_type=google-android-tv (or ROXY_TV_TOKEN env).",
    )
    parser.add_argument(
        "--device-id",
        default=os.getenv("ROXY_TV_DEVICE_ID", "bedroom-android-tv"),
        help="Registered ROXY device ID for this TV bridge.",
    )
    parser.add_argument(
        "--tv-ip",
        dest="tv_target",
        default=os.getenv("ROXY_TV_ADB_TARGET", "192.168.1.50:5555"),
        help="Google Android TV LAN IP or host:port (default: 192.168.1.50:5555).",
    )
    parser.add_argument(
        "--adb-binary",
        default=os.getenv("ROXY_ADB_BINARY", "adb"),
        help="Path to adb binary (default: adb).",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.5,
        help="Polling interval in seconds (default: 2.5).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Poll once and exit (useful for testing).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print/simulate ADB commands without running adb.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `roxy-tv-bridge` / `python -m roxy.clients.android_tv`."""
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    token = str(args.token or "").strip()
    if not token:
        parser.error("A TV device Bearer token is required via --token or ROXY_TV_TOKEN.")
    target = normalize_adb_target(args.tv_target)
    client = RoxyDeviceClient(
        base_url=args.gateway_url,
        bearer_token=token,
        device_id=args.device_id,
        device_type="google-android-tv",
    )
    adapter = AndroidTVAdapter(
        adb_target=target,
        adb_binary=args.adb_binary,
        dry_run=args.dry_run,
    )
    print(
        f"[ROXY TV] Polling {args.gateway_url.rstrip('/')}/v1/devices/google-android-tv/actions "
        f"-> ADB {target} (dry_run={args.dry_run})"
    )
    run_tv_bridge_loop(client, adapter, interval_seconds=args.interval, once=args.once)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
