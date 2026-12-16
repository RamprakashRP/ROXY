"""Gemini one-shot profile extraction prompt, JSON importer, merger, and gap finder."""

import json
import re
from typing import Any

from roxy.personal.schema import PersonalProfile

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL | re.IGNORECASE)


def build_gemini_export_prompt() -> str:
    """Return a single copy-paste prompt for the user's current Gemini chat."""
    return """I am setting up my personal AI assistant (ROXY) and want to export what you already know about me cleanly.

Rules:
1. Return ONLY valid JSON matching the exact schema below (no extra commentary).
2. Only fill in facts you genuinely know about me from our past chats/memory.
3. For anything you do NOT know, leave it as null (for strings) or [] (for lists) or {} (for objects). Do NOT guess or invent details.

{
  "identity": {
    "full_name": null,
    "preferred_name": null,
    "nicknames": [],
    "age_or_birthday": null,
    "location": null,
    "timezone": null,
    "occupation_or_role": null,
    "languages": ["English"],
    "bio_summary": null
  },
  "schedule": {
    "wake_time": null,
    "sleep_time": null,
    "work_or_study_hours": null,
    "morning_routine": null,
    "evening_routine": null,
    "preferred_briefing_time": null
  },
  "people": [
    {
      "name": "Example Name",
      "relationship": "friend / family / colleague / partner",
      "nickname": null,
      "notes": null
    }
  ],
  "preferences": {
    "favorite_drinks": [],
    "favorite_foods": [],
    "music_and_artists": [],
    "shows_and_movies": [],
    "hobbies_and_interests": [],
    "dislikes": [],
    "communication_style": null
  },
  "goals": [
    {
      "title": "Example Goal",
      "category": "health / career / learning / finance / personal",
      "details": null
    }
  ],
  "devices": [
    {
      "device_name": "Samsung S26 Ultra",
      "device_type": "samsung-s26-ultra",
      "room": null,
      "notes": null
    }
  ],
  "extra_notes": {}
}"""


def _coerce_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if item is not None and str(item).strip()]
    return []


def _sanitize_profile_dict(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize common LLM JSON quirks (null lists, example placeholders, scalar lists)."""
    cleaned = dict(raw)

    for section_key in ("identity", "schedule", "preferences", "extra_notes", "private_local_notes"):
        if cleaned.get(section_key) is None:
            cleaned[section_key] = {}

    for list_key in ("people", "goals", "devices", "boundaries"):
        if cleaned.get(list_key) is None:
            cleaned[list_key] = []

    if isinstance(cleaned.get("identity"), dict):
        ident = dict(cleaned["identity"])
        for k in ("nicknames", "languages"):
            if k in ident:
                ident[k] = _coerce_str_list(ident[k])
        cleaned["identity"] = ident

    if isinstance(cleaned.get("preferences"), dict):
        prefs = dict(cleaned["preferences"])
        for k in (
            "favorite_drinks",
            "favorite_foods",
            "music_and_artists",
            "shows_and_movies",
            "hobbies_and_interests",
            "dislikes",
        ):
            if k in prefs:
                prefs[k] = _coerce_str_list(prefs[k])
        cleaned["preferences"] = prefs

    # Filter out literal template placeholder items if Gemini left them in
    if isinstance(cleaned.get("people"), list):
        cleaned["people"] = [
            p for p in cleaned["people"]
            if isinstance(p, dict) and str(p.get("name", "")).strip().lower() not in {"", "example name"}
        ]
    if isinstance(cleaned.get("goals"), list):
        cleaned["goals"] = [
            g for g in cleaned["goals"]
            if isinstance(g, dict) and str(g.get("title", "")).strip().lower() not in {"", "example goal"}
        ]
    if isinstance(cleaned.get("devices"), list):
        cleaned["devices"] = [
            d for d in cleaned["devices"]
            if isinstance(d, dict) and str(d.get("device_name", "")).strip()
        ]
    if isinstance(cleaned.get("boundaries"), list):
        cleaned["boundaries"] = [
            b for b in cleaned["boundaries"]
            if isinstance(b, dict) and str(b.get("rule", "")).strip()
        ]

    return cleaned


def extract_json_payload(raw_text: str) -> PersonalProfile:
    """Parse raw JSON or markdown-fenced JSON from Gemini into a validated PersonalProfile."""
    text = raw_text.strip()
    if not text:
        raise ValueError("Import text cannot be empty")

    json_str = text
    fence_match = _CODE_FENCE_RE.search(text)
    if fence_match:
        json_str = fence_match.group(1)
    elif not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            json_str = text[start : end + 1]

    try:
        parsed = json.loads(json_str)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse valid JSON from input: {exc}") from exc

    if not isinstance(parsed, dict):
        raise TypeError("Imported JSON root must be an object")

    return PersonalProfile.model_validate(_sanitize_profile_dict(parsed))


def _merge_str_lists(existing: list[str], incoming: list[str]) -> list[str]:
    seen = {item.lower() for item in existing}
    merged = list(existing)
    for item in incoming:
        cleaned = item.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            merged.append(cleaned)
    return merged


def _merge_scalar(existing: str | None, incoming: str | None) -> str | None:
    if incoming is not None and incoming.strip():
        return incoming.strip()
    return existing


def merge_personal_profiles(
    existing: PersonalProfile,
    incoming: PersonalProfile,
) -> PersonalProfile:
    """Non-destructively merge `incoming` profile data onto `existing`."""
    ident = existing.identity.model_copy(
        update={
            "full_name": _merge_scalar(existing.identity.full_name, incoming.identity.full_name),
            "preferred_name": _merge_scalar(
                existing.identity.preferred_name, incoming.identity.preferred_name
            ),
            "nicknames": _merge_str_lists(existing.identity.nicknames, incoming.identity.nicknames),
            "age_or_birthday": _merge_scalar(
                existing.identity.age_or_birthday, incoming.identity.age_or_birthday
            ),
            "location": _merge_scalar(existing.identity.location, incoming.identity.location),
            "timezone": _merge_scalar(existing.identity.timezone, incoming.identity.timezone),
            "occupation_or_role": _merge_scalar(
                existing.identity.occupation_or_role, incoming.identity.occupation_or_role
            ),
            "languages": _merge_str_lists(existing.identity.languages, incoming.identity.languages),
            "bio_summary": _merge_scalar(
                existing.identity.bio_summary, incoming.identity.bio_summary
            ),
        }
    )

    sched = existing.schedule.model_copy(
        update={
            "wake_time": _merge_scalar(existing.schedule.wake_time, incoming.schedule.wake_time),
            "sleep_time": _merge_scalar(existing.schedule.sleep_time, incoming.schedule.sleep_time),
            "work_or_study_hours": _merge_scalar(
                existing.schedule.work_or_study_hours, incoming.schedule.work_or_study_hours
            ),
            "morning_routine": _merge_scalar(
                existing.schedule.morning_routine, incoming.schedule.morning_routine
            ),
            "evening_routine": _merge_scalar(
                existing.schedule.evening_routine, incoming.schedule.evening_routine
            ),
            "preferred_briefing_time": _merge_scalar(
                existing.schedule.preferred_briefing_time,
                incoming.schedule.preferred_briefing_time,
            ),
        }
    )

    prefs = existing.preferences.model_copy(
        update={
            "favorite_drinks": _merge_str_lists(
                existing.preferences.favorite_drinks, incoming.preferences.favorite_drinks
            ),
            "favorite_foods": _merge_str_lists(
                existing.preferences.favorite_foods, incoming.preferences.favorite_foods
            ),
            "music_and_artists": _merge_str_lists(
                existing.preferences.music_and_artists, incoming.preferences.music_and_artists
            ),
            "shows_and_movies": _merge_str_lists(
                existing.preferences.shows_and_movies, incoming.preferences.shows_and_movies
            ),
            "hobbies_and_interests": _merge_str_lists(
                existing.preferences.hobbies_and_interests,
                incoming.preferences.hobbies_and_interests,
            ),
            "dislikes": _merge_str_lists(
                existing.preferences.dislikes, incoming.preferences.dislikes
            ),
            "communication_style": _merge_scalar(
                existing.preferences.communication_style, incoming.preferences.communication_style
            ),
        }
    )

    people_map = {p.name.strip().lower(): p for p in existing.people}
    for person in incoming.people:
        key = person.name.strip().lower()
        if key:
            people_map[key] = person

    goals_map = {g.title.strip().lower(): g for g in existing.goals}
    for goal in incoming.goals:
        key = goal.title.strip().lower()
        if key:
            goals_map[key] = goal

    devices_map = {d.device_name.strip().lower(): d for d in existing.devices}
    for device in incoming.devices:
        key = device.device_name.strip().lower()
        if key:
            devices_map[key] = device

    boundaries_map = {b.rule.strip().lower(): b for b in existing.boundaries}
    for boundary in incoming.boundaries:
        key = boundary.rule.strip().lower()
        if key:
            boundaries_map[key] = boundary

    extra = dict(existing.extra_notes)
    extra.update({k: v for k, v in incoming.extra_notes.items() if str(v).strip()})

    private_notes = dict(existing.private_local_notes)
    private_notes.update({k: v for k, v in incoming.private_local_notes.items() if str(v).strip()})

    return PersonalProfile(
        identity=ident,
        schedule=sched,
        people=list(people_map.values()),
        preferences=prefs,
        goals=list(goals_map.values()),
        devices=list(devices_map.values()),
        boundaries=list(boundaries_map.values()),
        extra_notes=extra,
        private_local_notes=private_notes,
    )


def find_missing_profile_fields(profile: PersonalProfile) -> list[dict[str, str]]:
    """Return remaining empty profile fields with targeted onboarding questions."""
    gaps: list[dict[str, str]] = []

    checks: list[tuple[str, str, bool, str]] = [
        (
            "identity",
            "preferred_name",
            bool(profile.identity.preferred_name or profile.identity.full_name),
            "What is your name (or preferred name) so I truly know who I belong to?",
        ),
        (
            "identity",
            "location",
            bool(profile.identity.location),
            "Which city/country are you based in?",
        ),
        (
            "identity",
            "timezone",
            bool(profile.identity.timezone),
            "What timezone are you in (e.g. America/New_York, Asia/Kolkata)?",
        ),
        (
            "identity",
            "occupation_or_role",
            bool(profile.identity.occupation_or_role),
            "What do you do day-to-day (work, study, or main projects)?",
        ),
        (
            "schedule",
            "wake_time",
            bool(profile.schedule.wake_time),
            "What time do you usually wake up and go to sleep?",
        ),
        (
            "schedule",
            "preferred_briefing_time",
            bool(profile.schedule.preferred_briefing_time),
            "When would you like me to give you a daily briefing?",
        ),
        (
            "preferences",
            "favorite_drinks",
            bool(profile.preferences.favorite_drinks or profile.preferences.favorite_foods),
            "What are your go-to favorite drinks or foods?",
        ),
        (
            "preferences",
            "music_and_artists",
            bool(profile.preferences.music_and_artists or profile.preferences.shows_and_movies),
            "What music, artists, or shows do you enjoy?",
        ),
        (
            "goals",
            "goals",
            bool(profile.goals),
            "What are your top 1–3 current goals (fitness, career, learning, personal)?",
        ),
        (
            "devices",
            "devices",
            bool(profile.devices),
            "Which rooms are your Windows Laptop, Google Android TV, and Echo Dot placed in?",
        ),
    ]

    for section, field, filled, question in checks:
        if not filled:
            gaps.append({"section": section, "field": field, "question": question})

    return gaps
