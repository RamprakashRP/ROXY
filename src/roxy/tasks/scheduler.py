"""Proactive background scheduler and zero-token daily briefing builder."""

from collections.abc import Awaitable, Callable
from datetime import datetime

from roxy.personal.service import PersonalProfileService
from roxy.tasks.calendar_hub import merge_and_dedup_events
from roxy.tasks.store import DailyTaskStore, ReminderRecord

ProactiveTriggerCallback = Callable[[ReminderRecord], Awaitable[None]]


class ProactiveTaskScheduler:
    """Checks due alarms/reminders/timers and dispatches proactive alerts."""

    def __init__(
        self,
        store: DailyTaskStore,
        *,
        on_trigger: ProactiveTriggerCallback | None = None,
    ) -> None:
        self.store = store
        self.on_trigger = on_trigger

    async def tick(self, *, now: datetime | None = None) -> list[ReminderRecord]:
        """Evaluate due reminders/alarms once and invoke callback for each."""
        due = self.store.pop_due_reminders(now=now)
        if self.on_trigger is not None:
            for item in due:
                await self.on_trigger(item)
        return due


def build_daily_briefing(
    task_store: DailyTaskStore,
    personal: PersonalProfileService | None = None,
    *,
    honorific: str = "Sir",
    now: datetime | None = None,
) -> str:
    """Assemble a concise, zero-token personalized daily briefing."""
    ref = now if now is not None else datetime.now().astimezone()
    date_label = ref.strftime("%A, %B %d, %Y")
    reminders = task_store.list_reminders(status="pending", limit=5)
    events = task_store.list_upcoming_events(from_time=ref, limit=5)
    deals = task_store.list_deal_watches(limit=5)

    lines = [f"Here is your briefing for {date_label}, {honorific}:"]

    if events:
        merged = merge_and_dedup_events(events, local_tz=ref.tzinfo or datetime.now().astimezone().tzinfo)
        evt_strs = [f"[{e['source']}] {e['title']} ({e['local_time_label']})" for e in merged]
        lines.append("• Upcoming Calendar: " + "; ".join(evt_strs))
    else:
        lines.append("• Calendar: Clear ahead—no upcoming events saved.")

    if reminders:
        rem_strs = [f"[{r.kind}] {r.title}" for r in reminders]
        lines.append("• Active Alarms/Reminders: " + "; ".join(rem_strs))
    else:
        lines.append("• Alarms/Reminders: None pending.")

    if deals:
        deal_strs = [
            f"{d.item_name}" + (f" (target <= {d.max_price} {d.currency})" if d.max_price else "")
            for d in deals
        ]
        lines.append("• Deal Watchlist: " + "; ".join(deal_strs))

    if personal is not None:
        prof = personal.get_profile()
        if prof.goals:
            lines.append("• Top Focus: " + prof.goals[0].title)

    return "\n".join(lines)
