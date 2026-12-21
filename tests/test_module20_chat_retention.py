"""Module 20 Audit Tests — Shared active chat, per-conversation Saved Chats, auto-titling & TTL purge."""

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
        "roxy_chat_scope": "shared",
        "roxy_chat_retention_hours": 24.0,
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_cross_device_conversation_saves_separately_with_auto_title_and_device_tags(tmp_path) -> None:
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

    # Conversation 1 starts on Watch9 and continues seamlessly on OMEN 16
    client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_watch}"},
        json={"text": "Hey ROXY can you explain gradient checkpointing for PyTorch models?"},
    )
    client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_lap}"},
        json={"text": "How much VRAM does activation checkpointing save?"},
    )

    # Save Conversation 1 WITHOUT a manual title -> should auto-title from topic & tag devices
    save1 = client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_lap}"},
        json={"text": "Save this chat"},
    ).json()
    assert save1["route_tier"] == "local"
    assert save1["tokens_used"] == 0
    assert "Gradient Checkpointing" in save1["reply_text"]

    # Conversation 2 starts fresh on Laptop (does NOT mix Conversation 1's turns!)
    client.post(
        "/v1/chat",
        headers={"Authorization": f"Bearer {t_lap}"},
        json={"text": "Find Waterloo shawarma deals tonight"},
    )
    save2 = client.post(
        "/v1/ui/saved-chats",
        headers={"Authorization": f"Bearer {t_lap}"},
        json={},
    ).json()
    assert save2["saved"] is True

    listed = client.get("/v1/ui/saved-chats", headers={"Authorization": f"Bearer {t_lap}"}).json()[
        "saved_chats"
    ]
    assert len(listed) == 2

    by_title = {item["title"]: item for item in listed}
    chat1 = next(v for k, v in by_title.items() if "Gradient" in k)
    chat2 = next(v for k, v in by_title.items() if "Shawarma" in k)

    assert chat1["origin_device"] == "samsung-watch9"
    assert chat1["used_devices"] == ["samsung-watch9", "laptop"]
    assert "gradient checkpointing" in chat1["transcript"].lower()
    assert "shawarma" not in chat1["transcript"].lower()

    assert chat2["origin_device"] == "laptop"
    assert chat2["used_devices"] == ["laptop"]
    assert "gradient checkpointing" not in chat2["transcript"].lower()

    # Manual delete removes only that saved chat
    del_resp = client.delete(
        f"/v1/ui/saved-chats/{chat2['id']}",
        headers={"Authorization": f"Bearer {t_lap}"},
    )
    assert del_resp.status_code == 200
    remaining = client.get("/v1/ui/saved-chats", headers={"Authorization": f"Bearer {t_lap}"}).json()[
        "saved_chats"
    ]
    assert len(remaining) == 1
    assert remaining[0]["id"] == chat1["id"]


def test_unpinned_turns_expire_with_distillation_while_saved_chats_survive(tmp_path) -> None:
    llm = _RetentionLLM()
    cfg = _settings(tmp_path)
    brain = RoxyBrain(settings=cfg, llm_client=llm)

    # Archived conversation 1
    brain.switch_device("samsung-s26-ultra", device_id="s26-bridge")
    brain.process_turn("Explain STAT 841 survival curves")
    saved = brain.process_turn("Save this chat")
    assert saved.route.tier == RouteTier.LOCAL

    # Unsaved conversation 2 with durable preference + trivial greeting
    brain.switch_device("rayban-meta", device_id="iris-bridge")
    brain.process_turn("hi")
    brain.process_turn("I prefer dark roast iced coffee without any sugar.")

    old_ts = (datetime.now(UTC) - timedelta(hours=48)).isoformat()
    with brain.memory.store._lock:
        brain.memory.store._conn.execute(
            "UPDATE conversation_turns SET created_at = ?",
            (old_ts,),
        )
        brain.memory.store._conn.commit()

    sweep = brain.retention.prune_expired_chats(retention_hours=24.0)
    assert sweep.scanned_turns == 4
    assert sweep.distilled_memories == 1
    assert sweep.deleted_turns == 4

    # Saved chat remains intact after batch purge
    assert len(brain.memory.store.list_saved_chats()) == 1
    matches = brain.memory.recall("dark roast iced coffee", limit=3, min_score=0.1)
    assert any("dark roast iced coffee" in m.record.content.lower() for m in matches)
