"""ROXY Module 7: Everyday tasks, alarms, reminders, calendar, web search, and deal hunter."""

from roxy.tasks.scheduler import ProactiveTaskScheduler, build_daily_briefing
from roxy.tasks.store import (
    CalendarEventRecord,
    DailyTaskStore,
    DealWatchRecord,
    DeviceActionRecord,
    ReminderRecord,
    parse_natural_trigger_time,
)
from roxy.tasks.web_deals import DealHunter, SearchResult, WebSearchClient, compare_unit_prices

__all__ = [
    "CalendarEventRecord",
    "DailyTaskStore",
    "DealHunter",
    "DealWatchRecord",
    "DeviceActionRecord",
    "ProactiveTaskScheduler",
    "ReminderRecord",
    "SearchResult",
    "WebSearchClient",
    "build_daily_briefing",
    "compare_unit_prices",
    "parse_natural_trigger_time",
]
