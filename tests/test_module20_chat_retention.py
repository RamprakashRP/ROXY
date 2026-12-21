"""Module 20 Audit Tests — Per-device chat isolation, pre-purge distillation, batch TTL & Save Chat."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import LLMResponse, TokenUsage
from roxy.brain.router import RouteTier
from roxy.config import RoxySettings
from roxy.gateway.app import create_app


class _RetentionLLM:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list,
        temperature: float,
        tool_declarations=None,
        max_output_tokens=None,
        thinking_level=None,
    ) -> LLMResponse:
        self.calls.append({"messages": list(messages)})
        return LLMResponse(
            text="Noted, Sir.",
            model_name=model_name,
            usage=TokenUsage(input_tokens=20, output_tokens=5, total_tokens=25),
        )


def _settings(tmp_path, **overrides) -> RoxySettings:
    defaults = {
        "google_ai_studio_api_key": "test-key-module20",
        "roxy_memory_db_path": str(tmp_path / "m20.db"),
        "roxy_enable_local_weather": False,
        "roxy_gateway_admin_key": "admin-m20",
        "roxy_chat_scope": "per_device",
        "roxy_chat_retention_hours": 24.0,
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_per_device_chat_isolation_preserves_shared_long_term_memory(tmp_path) -> None:
    llm = _RetentionLLM()
    cfg = _settings(tmp_path)
    brain = RoxyBrain(settings=cfg, llm_client=llm)
    app = create_app(settings=cfg, brain=brain)
    client = TestClient(app)

    t_watch = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "admin-m20"},
        json={
            "device_id": "watch9-bridge",
            "device_name": "Galaxy Watch9",
            "device_type": "samsung-watch9",
        },
    ).json()["bearer_token"]
    t_lap = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "admin-m20"},
        json={
            "device_id": "omen-laptop",
            "device_name": "HP OMEN 16",
            "device_type": "laptop",
        },
    ).json()["bearer_token"]

    # Watch9 saves a memory + has a watch-only chat turn
    client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_watch}"},
        json={"text": "remember that my locker code is 4812"},
    )
    client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_watch}"},
        json={"text": "Watch ping check"},
    )

    # Laptop UI bootstrap shows ONLY laptop turns (empty so far), not Watch9's turns
    boot_lap = client.get("/v1/ui/bootstrap", headers={"Authorization": f"Bearer {t_lap}"}).json()
    assert boot_lap["chat_scope"] == "per_device"
    assert boot_lap["session_id"] == "device:omen-laptop"
    assert boot_lap["history"] == []

    # Yet long-term memory saved from Watch9 IS recalled on Laptop at zero cost
    recalled = client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_lap}"},
        json={"text": "what do you remember about my locker code?"},
    ).json()
    assert "4812" in recalled["reply_text"]
    assert recalled["tokens_used"] == 0


def test_save_this_chat_pins_and_pre_purge_distillation_promotes_facts(tmp_path) -> None:
    llm = _RetentionLLM()
    cfg = _settings(tmp_path)
    brain = RoxyBrain(settings=cfg, llm_client=llm)

    # Session A: user wants the whole conversation saved
    brain.switch_device("laptop", device_id="omen-laptop")
    brain.process_turn("Explain gradient checkpointing briefly")
    save_res = brain.process_turn("Save this chat as ML Study Notes")
    assert save_res.route.tier == RouteTier.LOCAL
    assert save_res.usage.total_tokens == 0
    assert "ML Study Notes" in save_res.reply_text

    saved_list = brain.memory.store.list_saved_chats()
    assert len(saved_list) == 1
    assert saved_list[0].title == "ML Study Notes"
    assert "Explain gradient checkpointing briefly" in saved_list[0].transcript

    # Session B: unpinned chat containing 1 trivial greeting and 1 durable fact
    brain.switch_device("samsung-s26-ultra", device_id="s26-bridge")
    brain.process_turn("hi")
    brain.process_turn("I prefer dark roast iced coffee without any sugar.")

    # Age all conversation_turns back 48 hours to simulate batch TTL expiry
    old_ts = (datetime.now(UTC) - timedelta(hours=48)).isoformat()
    with brain.memory.store._lock:
        brain.memory.store._conn.execute(
            "UPDATE conversation_turns SET created_at = ?",
            (old_ts,),
        )
        brain.memory.store._conn.commit()

    sweep = brain.retention.prune_expired_chats(retention_hours=24.0)
    assert sweep.scanned_turns == 4  # unpinned s26 turns only (2 user + 2 model)
    assert sweep.distilled_memories == 1  # promoted durable preference, skipped "hi"
    assert sweep.deleted_turns == 4

    # Pinned chat turns from "ML Study Notes" survived + saved_chats record intact
    pinned_turns = brain.memory.load_recent_turns(session_id="device:omen-laptop")
    assert len(pinned_turns) >= 2
    assert len(brain.memory.store.list_saved_chats()) == 1

    # Distilled preference survived inside long-term `memories` after raw chat purge
    matches = brain.memory.recall("dark roast iced coffee", limit=3, min_score=0.1)
    assert any("dark roast iced coffee" in m.record.content.lower() for m in matches)
