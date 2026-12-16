"""Module 7 & Post-Module 7 Audit tests for daily tasks, TV/calls, search, and deals."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from roxy.brain.engine import RoxyBrain
from roxy.brain.llm_client import ConversationMessage, LLMResponse, TokenUsage, ToolCallSpec
from roxy.brain.router import RouteTier
from roxy.config import RoxySettings
from roxy.gateway.app import create_app
from roxy.tasks.store import DailyTaskStore, parse_natural_trigger_time
from roxy.tasks.web_deals import DealHunter, SearchResult, WebSearchClient, compare_unit_prices


class MockSearchTransport:
    def __init__(self, results: list[SearchResult] | None = None) -> None:
        self.results = results or [
            SearchResult(
                title="Waterloo Shawarma 2-for-1 Promo",
                url="https://example.com/deal",
                snippet="50% off pickup deals in Waterloo.",
            )
        ]
        self.queries: list[str] = []

    def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        self.queries.append(query)
        return self.results[:max_results]


class TasksTestFakeLLM:
    def __init__(self, responses: list[LLMResponse] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls = 0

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
        self.calls += 1
        if self.responses:
            return self.responses.pop(0)
        return LLMResponse(
            text="Handled for you, Sir.",
            model_name=model_name,
            latency_ms=10.0,
            usage=TokenUsage(60, 15, 75),
        )


def _settings(**overrides: Any) -> RoxySettings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "google_ai_studio_api_key": "fake-key",
        "roxy_fast_model": "fast-model",
        "roxy_reasoning_model": "reasoning-model",
        "roxy_memory_db_path": ":memory:",
        "roxy_gateway_admin_key": "admin-secret",
    }
    defaults.update(overrides)
    return RoxySettings(**defaults)


def test_natural_time_parsing_and_repeating_alarms() -> None:
    ref = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)  # Wednesday 10:00 UTC
    assert parse_natural_trigger_time("in 15 minutes", now=ref) == ref + timedelta(minutes=15)

    # 7:30 AM is already past 10:00 -> rolls to next day
    next_730 = parse_natural_trigger_time("7:30 AM", now=ref)
    assert next_730 == datetime(2026, 12, 17, 7, 30, tzinfo=UTC)

    for bad in ["", "0 minutes", "25:99", "sometime soon"]:
        with pytest.raises(ValueError):
            parse_natural_trigger_time(bad, now=ref)

    brain = RoxyBrain(settings=_settings(), llm_client=TasksTestFakeLLM())
    store: DailyTaskStore = brain.tasks

    # One-shot reminder vs daily repeating alarm vs Friday->Monday weekday alarm
    one_shot = store.create_reminder(kind="reminder", title="Stretch", trigger_at=ref)
    daily = store.create_reminder(
        kind="alarm", title="Wake up", trigger_at=ref, repeat_rule="daily"
    )
    friday = datetime(2026, 12, 18, 7, 30, tzinfo=UTC)
    weekday = store.create_reminder(
        kind="alarm", title="Class", trigger_at=friday, repeat_rule="weekdays"
    )

    due1 = store.pop_due_reminders(now=ref + timedelta(minutes=1))
    assert {r.id for r in due1} == {one_shot.id, daily.id}
    pending_after = {r.id: r for r in store.list_reminders(status="pending")}
    assert one_shot.id not in pending_after
    assert daily.id in pending_after
    assert datetime.fromisoformat(pending_after[daily.id].trigger_at) == ref + timedelta(days=1)

    # Trigger weekday alarm on Friday -> jumps to Monday (2026-12-21)
    store.pop_due_reminders(now=friday + timedelta(minutes=1))
    mon = store.list_reminders(status="pending")
    wk = next(r for r in mon if r.id == weekday.id)
    assert datetime.fromisoformat(wk.trigger_at).weekday() == 0
    brain.memory.store.close()


def test_tier0_tv_alarms_briefing_and_deals_with_zero_api_calls() -> None:
    llm = TasksTestFakeLLM()
    brain = RoxyBrain(settings=_settings(), llm_client=llm)

    r_tv_off = brain.process_turn("turn off the tv")
    assert r_tv_off.route.tier == RouteTier.LOCAL
    assert r_tv_off.usage.total_tokens == 0

    r_tv_pause = brain.process_turn("pause the tv")
    assert r_tv_pause.route.tier == RouteTier.LOCAL

    queued_tv = brain.tasks.pop_queued_device_actions("google-android-tv")
    assert [a.payload["command"] for a in queued_tv] == ["off", "pause"]

    r_alarm = brain.process_turn("set an alarm for 7:30 AM to fix sleep")
    assert r_alarm.route.tier == RouteTier.LOCAL
    r_rem = brain.process_turn("remind me in 10 minutes to drink water")
    assert r_rem.route.tier == RouteTier.LOCAL
    assert len(brain.tasks.list_reminders(status="pending")) == 2

    brain.tasks.add_deal_watch(item_name="ASUS 27 inch monitor", max_price=220.0, category="marketplace")
    r_deals = brain.process_turn("list my deal watchlist")
    assert r_deals.route.tier == RouteTier.LOCAL
    assert "ASUS 27 inch monitor" in r_deals.reply_text

    r_brief = brain.process_turn("give me my daily briefing")
    assert r_brief.route.tier == RouteTier.LOCAL
    assert "fix sleep" in r_brief.reply_text
    assert llm.calls == 0
    brain.memory.store.close()


def test_phone_call_requires_tier2_confirmation_and_resolves_contact_nickname() -> None:
    llm = TasksTestFakeLLM(
        [
            LLMResponse(
                text="",
                tool_calls=[ToolCallSpec(name="place_phone_call", arguments={"contact": "Papa"})],
                model_name="fast-model",
            ),
            LLMResponse(text="Calling Sheerin Suresh Babu on your S26 Ultra, Sir.", model_name="fast-model"),
        ]
    )
    brain = RoxyBrain(settings=_settings(), llm_client=llm)
    brain.personal.add_person("Sheerin Suresh Babu", relationship="girlfriend", nickname="Papa")

    gated = brain.process_turn("Call Papa on my phone")
    assert gated.pending_confirmation is not None
    assert brain.tasks.pop_queued_device_actions("samsung-s26-ultra") == []

    confirmed = brain.process_turn("Yes, go ahead")
    assert confirmed.pending_confirmation is None
    queued_calls = brain.tasks.pop_queued_device_actions("samsung-s26-ultra")
    assert len(queued_calls) == 1
    assert queued_calls[0].action_type == "phone_call"
    assert queued_calls[0].payload["contact_name"] == "Sheerin Suresh Babu"
    brain.memory.store.close()


def test_deal_hunter_and_unit_price_comparison() -> None:
    transport = MockSearchTransport()
    hunter = DealHunter(WebSearchClient(transport), default_region="Waterloo Ontario")
    q, results = hunter.search_deals("shawarma", category="food")
    assert "Waterloo Ontario" in q
    assert len(results) == 1

    comp = compare_unit_prices(
        [
            {"name": "Store A", "price": 12.0, "shipping": 5.0, "quantity": 2},
            {"name": "Marketplace B", "price": 14.0, "shipping": 0.0, "quantity": 2},
        ]
    )
    assert comp["best_value"]["name"] == "Marketplace B"
    assert comp["best_value"]["unit_cost"] == 7.0
    assert comp["savings_per_unit_vs_worst"] == 1.5

    with pytest.raises(ValueError):
        compare_unit_prices([{"name": "Bad", "price": -5.0, "quantity": 1}])


def test_gateway_scheduler_tick_pushes_due_alarm_and_exposes_device_actions() -> None:
    brain = RoxyBrain(settings=_settings(), llm_client=TasksTestFakeLLM())
    app = create_app(settings=_settings(), brain=brain)
    client = TestClient(app)

    reg_phone = client.post(
        "/v1/devices/register",
        headers={"X-Admin-Key": "admin-secret"},
        json={"device_id": "s26-1", "device_name": "S26 Ultra", "device_type": "samsung-s26-ultra"},
    )
    t_phone = reg_phone.json()["bearer_token"]

    # Schedule an already-due alarm + queue TV action
    past_due = datetime.now(UTC) - timedelta(seconds=5)
    brain.tasks.create_reminder(
        kind="alarm", title="Sleep wind-down", trigger_at=past_due, target_device_id="s26-1"
    )
    brain.tasks.queue_device_action(
        action_type="tv_power", target_device_type="google-android-tv", payload={"command": "off"}
    )

    tick = client.post("/v1/scheduler/tick", headers={"X-Admin-Key": "admin-secret"})
    assert tick.status_code == 200
    assert tick.json()["triggered_count"] == 1

    # Offline phone picks up triggered alarm on pending notifications
    pending = client.get("/v1/notifications/pending", headers={"Authorization": f"Bearer {t_phone}"})
    assert pending.status_code == 200
    assert len(pending.json()) == 1
    assert "Sleep wind-down" in pending.json()[0]["message"]

    # Android TV adapter pops queued TV power action
    tv_actions = client.get(
        "/v1/devices/google-android-tv/actions",
        headers={"X-Admin-Key": "admin-secret"},
    )
    assert tv_actions.status_code == 200
    assert len(tv_actions.json()) == 1
    assert tv_actions.json()[0]["payload"]["command"] == "off"
    brain.memory.store.close()
