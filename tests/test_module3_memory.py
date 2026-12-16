"""Module 3 & Post-Module 3 Audit tests for unified memory, preferences, and persistence."""

import threading
from pathlib import Path
from typing import Any

import pytest

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.brain.router import RouteTier
from roxy.config import RoxySettings
from roxy.memory.embeddings import LocalHashedEmbedder
from roxy.memory.manager import MemoryManager
from roxy.memory.store import SQLiteMemoryStore


class MemoryTestFakeLLM:
    """Fake LLM capturing system prompt, messages, and recalled memories injected."""

    def __init__(self, reply_text: str = "Got it, Sir.") -> None:
        self.reply_text = reply_text
        self.calls: list[dict[str, Any]] = []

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
        self.calls.append(
            {
                "model_name": model_name,
                "system_instruction": system_instruction,
                "messages": list(messages),
                "tool_declarations": tool_declarations,
            }
        )
        return LLMResponse(
            text=self.reply_text,
            model_name=model_name,
            latency_ms=10.0,
            usage=TokenUsage(input_tokens=80, output_tokens=20, total_tokens=100),
        )


def _settings(db_path: str | Path = ":memory:", **overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": str(db_path),
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_cross_device_persistence_across_brain_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "roxy_test.db"

    # Device 1: Samsung S26 Ultra saves honorific, a memory, and a conversation turn
    llm1 = MemoryTestFakeLLM("Of course, Boss. Explaining quantum bits now.")
    phone_brain = RoxyBrain(
        settings=_settings(db_file),
        llm_client=llm1,
        device_type="samsung-s26-ultra",
        device_id="s26-01",
        room="bedroom",
    )
    phone_brain.process_turn("call me Boss")
    phone_brain.process_turn("remember that my favorite coffee is black espresso")
    phone_brain.process_turn("Explain qubits briefly")
    phone_brain.memory.store.close()

    # Device 2: Google Android TV starts fresh (new RoxyBrain) pointing at same DB
    llm2 = MemoryTestFakeLLM("Your espresso preference is noted, Boss.")
    tv_brain = RoxyBrain(
        settings=_settings(db_file),
        llm_client=llm2,
        device_type="google-android-tv",
        device_id="tv-01",
        room="living-room",
    )
    try:
        assert tv_brain.persona.honorific == "Boss"
        assert len(tv_brain.history) == 6  # 3 user + 3 model turns hydrated
        active = tv_brain.memory.get_active_device()
        assert active is not None
        assert active.last_device_type == "samsung-s26-ultra"
        assert active.last_room == "bedroom"

        # Tier 0 recall works across devices at zero API cost
        recalled_turn = tv_brain.process_turn("what do you remember about coffee?")
        assert recalled_turn.route.tier == RouteTier.LOCAL
        assert recalled_turn.usage.total_tokens == 0
        assert "black espresso" in recalled_turn.reply_text
    finally:
        tv_brain.memory.store.close()


def test_local_embedder_is_deterministic_across_instances() -> None:
    v1 = LocalHashedEmbedder().embed("Samsung S26 Ultra living room TV")
    v2 = LocalHashedEmbedder().embed("Samsung S26 Ultra living room TV")
    assert v1 == v2
    assert len(v1) == 128


def test_memory_deduplication_edit_and_soft_delete() -> None:
    store = SQLiteMemoryStore(":memory:")
    mgr = MemoryManager(store=store)

    rec1, created1 = mgr.remember("I prefer dark mode", kind="preference", tags=["ui"])
    rec2, created2 = mgr.remember("  i prefer   dark mode ", kind="preference", tags=["theme"], importance=5)
    assert created1 is True
    assert created2 is False
    assert rec1.id == rec2.id
    assert rec2.importance == 5
    assert rec2.tags == ["theme", "ui"]

    edited = mgr.edit_memory(rec1.id, content="I always prefer OLED dark mode", importance=4)
    assert edited is not None
    assert "OLED" in edited.content

    assert mgr.forget_memory(rec1.id) is True
    assert mgr.list_memories() == []
    assert mgr.recall("OLED dark mode") == []

    # Re-remembering after soft-delete creates a fresh active record
    rec3, created3 = mgr.remember("I always prefer OLED dark mode")
    assert created3 is True
    assert rec3.id != rec1.id
    store.close()


def test_forget_memory_tool_is_gated_by_tier2_confirmation() -> None:
    llm = MemoryTestFakeLLM()
    brain = RoxyBrain(settings=_settings(), llm_client=llm)
    rec, _ = brain.memory.remember("Gate code is 4411", kind="note")

    res = brain.registry.invoke(
        "forget_memory",
        {"memory_id": rec.id},
        brain.context,
        confirmed=False,
    )
    assert res.status == "pending_confirmation"
    assert brain.memory.store.get_memory(rec.id) is not None

    executed = brain.registry.invoke(
        "forget_memory",
        {"memory_id": rec.id},
        brain.context,
        confirmed=True,
    )
    assert executed.status == "executed"
    assert brain.memory.store.get_memory(rec.id) is None
    brain.memory.store.close()


def test_memory_injection_is_selective_and_bypasses_response_cache() -> None:
    llm = MemoryTestFakeLLM("You like oat milk lattes, Sir.")
    brain = RoxyBrain(settings=_settings(), llm_client=llm)
    brain.memory.remember("User likes oat milk lattes in the morning", kind="preference")

    # Relevant query injects memory AND does not cache personalized answer
    r1 = brain.process_turn("Suggest a good morning latte drink")
    assert len(r1.recalled_memories) == 1
    assert "oat milk lattes" in llm.calls[0]["messages"][-1].text
    assert len(brain.cache) == 0

    # Unrelated query does NOT inject coffee memory noise
    r2 = brain.process_turn("Explain how DNS resolution works")
    assert r2.recalled_memories == []
    assert "Relevant Persistent Memory" not in llm.calls[1]["messages"][-1].text
    brain.memory.store.close()


def test_concurrent_multithread_sqlite_access_is_safe(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent.db"
    store = SQLiteMemoryStore(db_file)
    mgr = MemoryManager(store=store)
    errors: list[Exception] = []

    def worker(idx: int) -> None:
        try:
            for j in range(10):
                mgr.save_turn("user", f"msg {idx}-{j}", device_type=f"dev-{idx}")
                mgr.remember(f"Fact {idx}-{j} about device {idx}", kind="episode")
                mgr.recall(f"device {idx}", limit=3)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(mgr.list_memories(limit=100)) == 40
    store.close()


def test_invalid_memory_inputs_fail_cleanly() -> None:
    store = SQLiteMemoryStore(":memory:")
    mgr = MemoryManager(store=store)
    with pytest.raises(ValueError):
        mgr.remember("   ")
    with pytest.raises(ValueError):
        mgr.edit_memory("mem-missing", content="   ")
    assert mgr.forget_memory("mem-missing") is False
    assert mgr.edit_memory("mem-missing", importance=5) is None
    store.close()
