"""Module 4 & Post-Module 4 Audit tests for Personal Customization & privacy controls."""

from pathlib import Path
from typing import Any

import pytest

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage
from roxy.brain.router import RouteTier
from roxy.config import RoxySettings
from roxy.personal.onboarding import build_gemini_export_prompt, extract_json_payload


class CapturingFakeLLM:
    """Fake LLM capturing exact prompt text sent to cloud."""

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
                "messages": list(messages),
            }
        )
        return LLMResponse(
            text=self.reply_text,
            model_name=model_name,
            latency_ms=10.0,
            usage=TokenUsage(input_tokens=70, output_tokens=15, total_tokens=85),
        )


def _settings(db_path: str | Path = ":memory:") -> RoxySettings:
    return RoxySettings(
        _env_file=None,  # type: ignore[call-arg]
        google_ai_studio_api_key="fake-key",
        roxy_fast_model="fast-model",
        roxy_reasoning_model="reasoning-model",
        roxy_memory_db_path=str(db_path),
    )


def test_gemini_markdown_fenced_import_merges_cleanly_and_finds_gaps(tmp_path: Path) -> None:
    db_file = tmp_path / "profile.db"
    llm = CapturingFakeLLM()
    brain = RoxyBrain(settings=_settings(db_file), llm_client=llm)

    messy_gemini_output = """Here is what I know about you:
```json
{
  "identity": {
    "preferred_name": "Ram",
    "languages": "English, Tamil",
    "location": null
  },
  "people": [
    {"name": "Example Name", "relationship": "friend"},
    {"name": "Maya", "relationship": "sister", "notes": "Lives in Toronto"}
  ],
  "preferences": {
    "favorite_drinks": ["Iced Matcha", "Black Coffee"],
    "dislikes": null
  },
  "goals": [
    {"name": "ignored"},
    {"title": "Example Goal", "category": "health"},
    {"title": "Build ROXY AI", "category": "personal"}
  ]
}
```
Let me know if you want changes!"""

    summary = brain.personal.import_from_text(messy_gemini_output)
    assert "identity" in summary.populated_sections
    assert "preferences" in summary.populated_sections
    assert summary.people_count == 1  # placeholder filtered out
    assert summary.goals_count == 1  # placeholder filtered out

    # Gap finder should NOT ask for preferred_name/drinks/goals, SHOULD ask for location/timezone/schedule
    gap_fields = {g["field"] for g in summary.remaining_gaps}
    assert "preferred_name" not in gap_fields
    assert "favorite_drinks" not in gap_fields
    assert "goals" not in gap_fields
    assert "location" in gap_fields
    assert "timezone" in gap_fields

    # Second partial import must NOT wipe existing fields
    brain.personal.import_from_text('{"identity": {"location": "Austin, TX"}}')
    reloaded_brain = RoxyBrain(settings=_settings(db_file), llm_client=llm)
    try:
        prof = reloaded_brain.personal.get_profile()
        assert prof.identity.preferred_name == "Ram"
        assert prof.identity.location == "Austin, TX"
        assert prof.identity.languages == ["English", "Tamil"]
        assert prof.people[0].name == "Maya"
    finally:
        brain.memory.store.close()
        reloaded_brain.memory.store.close()


def test_local_only_and_private_notes_never_leak_to_cloud_prompts() -> None:
    llm = CapturingFakeLLM()
    brain = RoxyBrain(settings=_settings(), llm_client=llm)

    brain.personal.update_field("identity", "preferred_name", "Ram")
    brain.personal.update_field("private_local_notes", "bank_pin", "SECRET-9988")
    brain.personal.add_person(
        "SecretContact",
        relationship="private",
        notes="TOP-SECRET-MEETING",
        sensitivity="local_only",
    )
    brain.personal.add_boundary("Never share SECRET-9988 or private vault", sensitivity="local_only")
    brain.personal.add_person("Alex", relationship="colleague", sensitivity="normal")

    # Even when asking about contacts or private notes on a cloud turn, local_only must stay blocked!
    brain.process_turn("Tell me about all my contacts and private notes")
    sent_to_cloud = llm.calls[0]["messages"][-1].text
    assert "Name=Ram" in sent_to_cloud
    assert "Alex (colleague)" in sent_to_cloud
    assert "SecretContact" not in sent_to_cloud
    assert "TOP-SECRET-MEETING" not in sent_to_cloud
    assert "SECRET-9988" not in sent_to_cloud
    cloud_ctx = brain.personal.select_cloud_context("Who is SecretContact?")
    assert cloud_ctx is not None and "SecretContact" not in cloud_ctx
    brain.memory.store.close()


def test_selective_context_injection_respects_token_diet_and_skips_cache() -> None:
    llm = CapturingFakeLLM("Try an Iced Matcha, Sir!")
    brain = RoxyBrain(settings=_settings(), llm_client=llm)
    brain.personal.import_from_text(
        """{
          "identity": {"preferred_name": "Ram", "location": "Austin"},
          "schedule": {"wake_time": "06:30 AM", "sleep_time": "11:00 PM"},
          "preferences": {"favorite_drinks": ["Iced Matcha"]},
          "goals": [{"title": "Run 5k", "category": "health"}],
          "devices": [{"device_name": "Living Room TV", "device_type": "google-android-tv", "room": "living-room"}]
        }"""
    )

    # Pure technical question -> only tiny identity anchor, NO schedule/prefs/goals/devices
    brain.process_turn("Explain how DNS caching works")
    tech_prompt = llm.calls[0]["messages"][-1].text
    assert "Name=Ram" in tech_prompt
    assert "06:30 AM" not in tech_prompt
    assert "Iced Matcha" not in tech_prompt
    assert "Run 5k" not in tech_prompt
    assert "Living Room TV" not in tech_prompt
    assert len(brain.cache) == 0  # Personalized cloud reply not cached globally

    # Drink suggestion -> injects preferences, still skips unrelated schedule/goals/devices
    brain.process_turn("Suggest a good drink for me")
    drink_prompt = llm.calls[1]["messages"][-1].text
    assert "Iced Matcha" in drink_prompt
    assert "06:30 AM" not in drink_prompt
    assert "Run 5k" not in drink_prompt
    brain.memory.store.close()


def test_tier0_personal_lookups_run_at_zero_api_cost() -> None:
    llm = CapturingFakeLLM()
    brain = RoxyBrain(settings=_settings(), llm_client=llm)
    brain.personal.import_from_text(
        """{
          "identity": {"full_name": "Ramprakash Raja", "preferred_name": "Ram", "location": "Austin", "timezone": "EST"},
          "schedule": {"wake_time": "6:30 AM", "sleep_time": "11:30 PM"},
          "people": [{"name": "Maya", "relationship": "sister", "notes": "Toronto"}],
          "goals": [{"title": "Ship ROXY", "category": "personal"}],
          "devices": [{"device_name": "S26 Ultra", "device_type": "samsung-s26-ultra", "room": "pocket"}]
        }"""
    )

    for q, expected in [
        ("who am i?", "Ram"),
        ("what is my name?", "Ramprakash Raja"),
        ("where do I live?", "Austin"),
        ("what's my schedule?", "6:30 AM"),
        ("what are my goals?", "Ship ROXY"),
        ("what are my devices?", "S26 Ultra"),
        ("who is Maya?", "sister"),
    ]:
        res = brain.process_turn(q)
        assert res.route.tier == RouteTier.LOCAL
        assert res.usage.total_tokens == 0
        assert expected in res.reply_text

    assert len(llm.calls) == 0
    brain.memory.store.close()


def test_invalid_profile_import_and_field_errors_fail_cleanly() -> None:
    with pytest.raises(ValueError):
        extract_json_payload("not json at all")
    with pytest.raises((ValueError, TypeError)):
        extract_json_payload("[1, 2, 3]")
    assert "bullet points" in build_gemini_export_prompt()


def test_plain_english_bullet_summary_imports_cleanly_at_zero_cost() -> None:
    llm = CapturingFakeLLM()
    brain = RoxyBrain(settings=_settings(), llm_client=llm)

    gemini_bullets = """Sure! Here is what I remember about you:
- **Name / Nickname:** Ramprakash Raja
- **City & Timezone:** Austin, CST
- **Work / Study / What I do:** Software Engineer
- **Favorite Drinks & Foods:** Iced Matcha, Black Coffee
- **Current Goals:** Build ROXY, Morning workouts
- **Devices I use:** Samsung S26 Ultra, Google Android TV
- **Dislikes:** None"""

    summary = brain.personal.import_from_text(gemini_bullets)
    prof = brain.personal.get_profile()
    assert prof.identity.full_name == "Ramprakash Raja"
    assert prof.identity.preferred_name == "Ramprakash"
    assert prof.identity.location == "Austin"
    assert prof.identity.timezone == "CST"
    assert prof.identity.occupation_or_role == "Software Engineer"
    assert "Iced Matcha" in prof.preferences.favorite_drinks
    assert summary.goals_count == 2
    assert summary.devices_count == 2
    assert len(llm.calls) == 0
    brain.memory.store.close()
