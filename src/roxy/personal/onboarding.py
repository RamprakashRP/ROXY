"""Gemini one-shot profile extraction prompt, JSON importer, merger, and gap finder."""

import json
import re
from typing import Any

from roxy.personal.schema import DeviceRoomEntry, GoalEntry, PersonalProfile, PersonContact

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL | re.IGNORECASE)


def build_gemini_export_prompt() -> str:
    """Return a friendly plain-English prompt that Gemini answers without refusal."""
    return """Hey! Based on our chats and what you remember about me, could you give me a quick summary about myself using simple bullet points?

Please include only things you actually know (skip anything you aren't sure about):
- Name / Nickname:
- City & Timezone:
- Work / Study / What I do:
- Languages:
- Typical Schedule (wake/sleep/work hours/routines):
- Favorite Drinks & Foods:
- Music, Movies/Shows & Hobbies:
- Dislikes:
- Current Goals:
- Key People I've mentioned:
- Devices I use:"""


_BULLET_LINE_RE = re.compile(r"^\s*(?:[-*•]+|\d+\.)?\s*\*{0,2}([^:\n]{2,45}?)\*{0,2}\s*:\s*(.+?)\s*$")


def _parse_bullet_summary(raw_text: str) -> PersonalProfile:
    """Deterministically parse Gemini's bullet-point summary into PersonalProfile (0 tokens)."""
    profile = PersonalProfile()
    matched_any = False

    for line in raw_text.splitlines():
        m = _BULLET_LINE_RE.match(line)
        if not m:
            continue
        raw_key = m.group(1).strip().lower()
        val = m.group(2).strip().strip("*").strip()
        if not val or val.lower() in {"none", "n/a", "unknown", "not mentioned", "null", "-"}:
            continue
        matched_any = True

        if "name" in raw_key and ("full" in raw_key or "nickname" not in raw_key or "/" in raw_key):
            profile.identity.full_name = val
            profile.identity.preferred_name = val.split()[0]
        elif "nick" in raw_key:
            profile.identity.nicknames = _coerce_str_list(val)
        elif "city" in raw_key or "location" in raw_key:
            if "timezone" in raw_key and "," in val:
                parts = [p.strip() for p in val.rsplit(",", maxsplit=1)]
                profile.identity.location = parts[0]
                profile.identity.timezone = parts[1]
            else:
                profile.identity.location = val
        elif "timezone" in raw_key or "tz" == raw_key:
            profile.identity.timezone = val
        elif "work" in raw_key or "study" in raw_key or "occupation" in raw_key or "role" in raw_key or "what i do" in raw_key:
            profile.identity.occupation_or_role = val
        elif "language" in raw_key:
            profile.identity.languages = _coerce_str_list(val)
        elif "schedule" in raw_key or "routine" in raw_key or "wake" in raw_key or "sleep" in raw_key:
            profile.schedule.work_or_study_hours = val
        elif "drink" in raw_key and "food" in raw_key or "drink" in raw_key:
            profile.preferences.favorite_drinks = _coerce_str_list(val)
        elif "food" in raw_key:
            profile.preferences.favorite_foods = _coerce_str_list(val)
        elif "music" in raw_key or "movie" in raw_key or "show" in raw_key or "hobb" in raw_key:
            profile.preferences.hobbies_and_interests = _coerce_str_list(val)
        elif "dislike" in raw_key:
            profile.preferences.dislikes = _coerce_str_list(val)
        elif "goal" in raw_key:
            for g in _coerce_str_list(val):
                profile.goals.append(GoalEntry(title=g, category="personal"))
        elif "people" in raw_key or "person" in raw_key or "contact" in raw_key:
            for p in _coerce_str_list(val):
                profile.people.append(PersonContact(name=p, relationship="contact"))
        elif "device" in raw_key:
            for d in _coerce_str_list(val):
                profile.devices.append(DeviceRoomEntry(device_name=d, device_type="device"))
        else:
            profile.extra_notes[raw_key] = val

    if not matched_any:
        raise ValueError("Could not find JSON or structured Key: Value bullet points in input")
    return profile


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
    """Parse JSON, markdown-fenced JSON, or bulleted summary text into PersonalProfile."""
    text = raw_text.strip()
    if not text:
        raise ValueError("Import text cannot be empty")

    json_str: str | None = None
    fence_match = _CODE_FENCE_RE.search(text)
    if fence_match:
        json_str = fence_match.group(1)
    elif "{" in text and "}" in text:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            json_str = text[start : end + 1]

    if json_str is not None:
        try:
            parsed = json.loads(json_str)
            if not isinstance(parsed, dict):
                raise TypeError("Imported JSON root must be an object")
            return PersonalProfile.model_validate(_sanitize_profile_dict(parsed))
        except json.JSONDecodeError:
            # Fall back to bullet parser if braces weren't valid JSON
            pass

    return _parse_bullet_summary(text)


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
