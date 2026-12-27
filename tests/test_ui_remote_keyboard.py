"""Tests for UI ES-module integrity fix and Remote Laptop Keyboard across TV/Phone/Tab."""

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.clients.android_tv import AndroidTVAdapter, CommandExecutionResult, sanitize_adb_text
from roxy.clients.sdk import RoxyDeviceClient
from roxy.config import RoxySettings
from roxy.gateway.app import create_app


class _FakeLLM:
    def generate(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list[ConversationMessage],
        temperature: float,
        tool_declarations: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        return LLMResponse(
            text="Ready, Sir.",
            model_name=model_name,
            latency_ms=4.0,
            usage=TokenUsage(10, 5, 15),
        )


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": ":memory:",
        "roxy_gateway_admin_key": "kb-admin-key",
        "roxy_tts_provider": "mock",
        "roxy_stt_provider": "mock",
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def _pair(client: TestClient, device_id: str, device_type: str) -> dict[str, str]:
    reg = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "kb-admin-key"},
        json={
            "device_id": device_id,
            "device_name": device_id,
            "device_type": device_type,
            "room": "bedroom",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["bearer_token"]
    return {"Authorization": f"Bearer {token}"}


def test_ui_app_js_valid_es_module_and_no_missing_ids() -> None:
    import re

    ui_dir = Path(__file__).resolve().parent.parent / "src" / "roxy" / "ui"
    app_js = (ui_dir / "app.js").read_text(encoding="utf-8")
    index_html = (ui_dir / "index.html").read_text(encoding="utf-8")
    sw_js = (ui_dir / "sw.js").read_text(encoding="utf-8")

    # Ensure duplicate renderSavedChats regression is gone
    assert app_js.count("function renderSavedChats(") == 1
    assert "roxy-ui-shell-v9" not in sw_js
    assert "roxy-ui-shell-v" in sw_js

    # Ensure all $("id") selectors match index.html
    html_ids = set(re.findall(r'id="([^"]+)"', index_html))
    js_ids = set(re.findall(r'\$\("([^"]+)"\)', app_js))
    assert not (js_ids - html_ids)
    assert "remote-kb-input" in html_ids
    assert "remote-kb-target" in html_ids

    # If node is installed, parse app.js strictly as an ES module (same mode as Chrome/Edge <script type="module">)
    node_bin = shutil.which("node")
    if node_bin:
        proc = subprocess.run(
            [
                node_bin,
                "--experimental-vm-modules",
                "--input-type=module",
                "-e",
                (
                    "import fs from 'fs'; import vm from 'vm'; "
                    "const code = fs.readFileSync('src/roxy/ui/app.js', 'utf8'); "
                    "new vm.SourceTextModule(code);"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"ES module parse failed: {proc.stderr}"


class _RecordingRunner:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    def run(self, args: list[str]) -> CommandExecutionResult:
        self.commands.append(args)
        return CommandExecutionResult(command=args, returncode=0, stdout="ok", stderr="")


def test_android_tv_adapter_text_sanitization_and_adb_command() -> None:
    assert sanitize_adb_text("hello\x00 world\n") == "hello world"
    with pytest.raises(ValueError):
        sanitize_adb_text("   \n\t ")

    runner = _RecordingRunner()
    adapter = AndroidTVAdapter(adb_target="10.0.0.182", runner=runner)
    cmd = adapter.build_adb_text_command("Inception; rm -rf /")
    assert cmd[:6] == ["adb", "-s", "10.0.0.182:5555", "shell", "input", "text"]
    # Encodes spaces cleanly and single-quotes shell metacharacters
    assert "%s" in cmd[6]
    assert cmd[6].startswith("'") and cmd[6].endswith("'")

    res = adapter.execute_tv_text("dark knight", submit=True)
    assert res.returncode == 0
    assert len(runner.commands) == 2
    assert runner.commands[0][-2:] == ["text", "dark%sknight"] or runner.commands[0][-1] == "dark%sknight"
    assert runner.commands[1][-2:] == ["keyevent", "66"]


def test_android_tv_adapter_poll_executes_tv_input_text(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _RecordingRunner()
    adapter = AndroidTVAdapter(adb_target="10.0.0.182:5555", runner=runner)
    client = RoxyDeviceClient(
        base_url="http://localhost:8000",
        bearer_token="tok",
        device_id="tv-1",
        device_type="google-android-tv",
    )
    monkeypatch.setattr(
        client,
        "pop_device_actions",
        lambda device_type: [
            {
                "action_id": "act-text-1",
                "action_type": "tv_input_text",
                "payload": {"command": "input_text", "text": "lo fi beats", "submit": True},
            },
            {
                "action_id": "act-key-2",
                "action_type": "tv_media",
                "payload": {"command": "backspace"},
            },
        ],
    )
    outcomes = adapter.poll_and_execute(client)
    assert len(outcomes) == 2
    assert outcomes[0]["ok"] is True
    assert outcomes[1]["ok"] is True
    assert runner.commands[-1][-2:] == ["keyevent", "67"]


def test_ui_remote_keyboard_routes_to_tv_and_phone() -> None:
    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=_FakeLLM())
    app = create_app(settings=s, brain=brain)
    client = TestClient(app)

    laptop_headers = _pair(client, "omen16-web", "windows-laptop")
    phone_headers = _pair(client, "s26-ultra-bridge", "samsung-s26-ultra")

    # 1. Text to Google TV queues tv_input_text
    r_tv = client.post(
        "/v1/ui/remote-keyboard",
        headers=laptop_headers,
        json={"target_device": "google-android-tv", "action": "text", "text": "Interstellar", "submit": True},
    )
    assert r_tv.status_code == 200
    assert r_tv.json()["action_type"] == "tv_input_text"
    assert r_tv.json()["target_device"] == "google-android-tv"

    # 2. Clear to Google TV queues tv_input_text clear_text
    r_tv_clr = client.post(
        "/v1/ui/remote-keyboard",
        headers=laptop_headers,
        json={"target_device": "tv", "action": "clear"},
    )
    assert r_tv_clr.status_code == 200

    # Pop TV queue and inspect payloads
    tv_actions = client.get("/v1/devices/google-android-tv/actions", headers={"X-Admin-Key": "kb-admin-key"})
    assert tv_actions.status_code == 200
    items = tv_actions.json()
    assert len(items) == 2
    assert items[0]["payload"]["command"] == "input_text"
    assert items[0]["payload"]["text"] == "Interstellar"
    assert items[0]["payload"]["submit"] is True
    assert items[1]["payload"]["command"] == "clear_text"

    # 3. Text to S26 Ultra queues remote_keyboard and delivers via /v1/bridges/mobile/poll
    r_ph = client.post(
        "/v1/ui/remote-keyboard",
        headers=laptop_headers,
        json={"target_device": "samsung-s26-ultra", "action": "text", "text": "Explain quantum tunneling", "submit": True},
    )
    assert r_ph.status_code == 200
    assert r_ph.json()["action_type"] == "remote_keyboard"

    poll = client.get("/v1/bridges/mobile/poll", headers=phone_headers)
    assert poll.status_code == 200
    queued = poll.json()["queued_phone_actions"]
    assert len(queued) == 1
    assert queued[0]["action_type"] == "remote_keyboard"
    assert queued[0]["payload"]["text"] == "Explain quantum tunneling"

    # 4. Empty text rejected for action='text'
    r_bad = client.post(
        "/v1/ui/remote-keyboard",
        headers=laptop_headers,
        json={"target_device": "samsung-tab-s12", "action": "text", "text": "   "},
    )
    assert r_bad.status_code == 400


def test_builtin_tool_remote_keyboard_type() -> None:
    from roxy.brain.tools import ToolContext

    s = _settings()
    brain = RoxyBrain(settings=s, llm_client=_FakeLLM())
    ctx = ToolContext(
        device_id="omen16",
        device_type="windows-laptop",
        room="bedroom",
        tasks=brain.tasks,
    )
    tool_res = brain.registry.invoke(
        "remote_keyboard_type",
        {"target_device": "tab s12", "action": "text", "text": "Compare M4 vs Snapdragon", "submit": True},
        ctx,
    )
    assert tool_res.status == "executed"
    assert tool_res.output["queued"] is True
    assert tool_res.output["target_device"] == "samsung-tab-s12"
    actions = brain.tasks.pop_queued_device_actions("samsung-tab-s12")
    assert len(actions) == 1
    assert actions[0].action_type == "remote_keyboard"
    assert actions[0].payload["text"] == "Compare M4 vs Snapdragon"
