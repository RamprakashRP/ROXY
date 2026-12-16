"""Google Android TV control adapter translating ROXY TV intents into safe ADB commands."""

import logging
import subprocess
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
