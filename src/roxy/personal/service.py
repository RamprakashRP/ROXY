"""Service layer managing persistent PersonalProfile, zero-cost lookups, and onboarding."""

import re
from dataclasses import dataclass

from roxy.memory.manager import MemoryManager
from roxy.personal.context import PersonalContextSelector
from roxy.personal.onboarding import (
    build_gemini_export_prompt,
    extract_json_payload,
    find_missing_profile_fields,
    merge_personal_profiles,
)
from roxy.personal.schema import (
    BoundaryRule,
    DeviceRoomEntry,
    GoalEntry,
    PersonalProfile,
    PersonContact,
    SensitivityLevel,
)

PROFILE_PREF_KEY = "personal_profile_v1"
PROFILE_CATEGORY = "personal_profile"

_WHO_AM_I_RE = re.compile(
    r"^\s*(?:who\s+am\s+i|what\s+do\s+you\s+know\s+about\s+me|show\s+my\s+profile|my\s+profile)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_MY_NAME_RE = re.compile(
    r"^\s*(?:what(?:'s|\s+is)\s+my\s+(?:full\s+)?name|do\s+you\s+know\s+my\s+name)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_MY_LOCATION_RE = re.compile(
    r"^\s*(?:where\s+do\s+i\s+live|what(?:'s|\s+is)\s+my\s+(?:location|city|timezone))\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_MY_SCHEDULE_RE = re.compile(
    r"^\s*(?:what(?:'s|\s+is)\s+my\s+(?:schedule|routine)|when\s+do\s+i\s+(?:wake\s+up|sleep))\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_MY_GOALS_RE = re.compile(
    r"^\s*(?:what\s+are\s+my\s+goals|show\s+my\s+goals)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_MY_DEVICES_RE = re.compile(
    r"^\s*(?:what\s+are\s+my\s+devices|list\s+my\s+devices)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_WHO_IS_PERSON_RE = re.compile(
    r"^\s*who\s+is\s+([A-Za-z][A-Za-z0-9 _'-]{0,30})\s*[?!.]*\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ProfileImportSummary:
    """Summary returned after importing a Gemini or JSON profile payload."""

    populated_sections: list[str]
    people_count: int
    goals_count: int
    devices_count: int
    remaining_gaps: list[dict[str, str]]


class PersonalProfileService:
    """Coordinates PersonalProfile CRUD, Gemini import, gap checks, and local lookups."""

    def __init__(self, memory: MemoryManager) -> None:
        self.memory = memory
        self.selector = PersonalContextSelector()
        self._profile = self._load_from_store()

    def _load_from_store(self) -> PersonalProfile:
        raw = self.memory.load_preference(PROFILE_PREF_KEY)
        if isinstance(raw, dict):
            try:
                return PersonalProfile.model_validate(raw)
            except Exception:  # noqa: BLE001
                return PersonalProfile()
        return PersonalProfile()

    def reload(self) -> PersonalProfile:
        self._profile = self._load_from_store()
        return self._profile

    def get_profile(self) -> PersonalProfile:
        return self._profile

    def save_profile(self, profile: PersonalProfile) -> PersonalProfile:
        self._profile = profile
        self.memory.save_preference(
            PROFILE_PREF_KEY,
            profile.model_dump(mode="json"),
            category=PROFILE_CATEGORY,
        )
        return self._profile

    def get_gemini_export_prompt(self) -> str:
        return build_gemini_export_prompt()

    def import_from_text(self, raw_text: str, *, replace: bool = False) -> ProfileImportSummary:
        incoming = extract_json_payload(raw_text)
        merged = incoming if replace else merge_personal_profiles(self._profile, incoming)
        self.save_profile(merged)

        populated: list[str] = []
        if merged.identity.preferred_name or merged.identity.full_name or merged.identity.bio_summary:
            populated.append("identity")
        if any(
            [
                merged.schedule.wake_time,
                merged.schedule.sleep_time,
                merged.schedule.work_or_study_hours,
                merged.schedule.morning_routine,
                merged.schedule.evening_routine,
            ]
        ):
            populated.append("schedule")
        if merged.people:
            populated.append("people")
        if any(
            [
                merged.preferences.favorite_drinks,
                merged.preferences.favorite_foods,
                merged.preferences.music_and_artists,
                merged.preferences.shows_and_movies,
                merged.preferences.hobbies_and_interests,
            ]
        ):
            populated.append("preferences")
        if merged.goals:
            populated.append("goals")
        if merged.devices:
            populated.append("devices")

        return ProfileImportSummary(
            populated_sections=populated,
            people_count=len(merged.people),
            goals_count=len(merged.goals),
            devices_count=len(merged.devices),
            remaining_gaps=find_missing_profile_fields(merged),
        )

    def get_missing_gaps(self) -> list[dict[str, str]]:
        return find_missing_profile_fields(self._profile)

    def update_field(self, section: str, key: str, value: str) -> PersonalProfile:
        sec = section.strip().lower()
        k = key.strip()
        val = value.strip()
        profile = self._profile.model_copy(deep=True)

        if sec == "identity":
            if not hasattr(profile.identity, k):
                raise ValueError(f"Unknown identity field '{k}'")
            current = getattr(profile.identity, k)
            if isinstance(current, list):
                items = [x.strip() for x in val.split(",") if x.strip()]
                setattr(profile.identity, k, items)
            else:
                setattr(profile.identity, k, val)
        elif sec == "schedule":
            if not hasattr(profile.schedule, k):
                raise ValueError(f"Unknown schedule field '{k}'")
            setattr(profile.schedule, k, val)
        elif sec == "preferences":
            if not hasattr(profile.preferences, k):
                raise ValueError(f"Unknown preferences field '{k}'")
            current = getattr(profile.preferences, k)
            if isinstance(current, list):
                items = [x.strip() for x in val.split(",") if x.strip()]
                setattr(profile.preferences, k, items)
            else:
                setattr(profile.preferences, k, val)
        elif sec == "extra_notes":
            profile.extra_notes[k] = val
        elif sec == "private_local_notes":
            profile.private_local_notes[k] = val
        else:
            raise ValueError(
                f"Unsupported section '{section}'. Use identity, schedule, preferences, extra_notes, or private_local_notes."
            )

        return self.save_profile(profile)

    def add_person(
        self,
        name: str,
        *,
        relationship: str = "contact",
        nickname: str | None = None,
        phone_number: str | None = None,
        notes: str | None = None,
        sensitivity: SensitivityLevel = "normal",
    ) -> PersonalProfile:
        cleaned_name = name.strip()
        if not cleaned_name:
            raise ValueError("Person name cannot be empty")
        profile = self._profile.model_copy(deep=True)
        people_map = {p.name.lower(): p for p in profile.people}
        existing = people_map.get(cleaned_name.lower())
        people_map[cleaned_name.lower()] = PersonContact(
            name=cleaned_name,
            relationship=relationship.strip() or (existing.relationship if existing else "contact"),
            nickname=nickname.strip() if nickname else (existing.nickname if existing else None),
            phone_number=(
                phone_number.strip()
                if phone_number and phone_number.strip()
                else (existing.phone_number if existing else None)
            ),
            notes=notes.strip() if notes else (existing.notes if existing else None),
            sensitivity=sensitivity,
        )
        profile.people = list(people_map.values())
        return self.save_profile(profile)

    def add_goal(
        self,
        title: str,
        *,
        category: str = "personal",
        details: str | None = None,
        sensitivity: SensitivityLevel = "normal",
    ) -> PersonalProfile:
        cleaned_title = title.strip()
        if not cleaned_title:
            raise ValueError("Goal title cannot be empty")
        profile = self._profile.model_copy(deep=True)
        goals_map = {g.title.lower(): g for g in profile.goals}
        goals_map[cleaned_title.lower()] = GoalEntry(
            title=cleaned_title,
            category=category.strip() or "personal",
            details=details.strip() if details else None,
            sensitivity=sensitivity,
        )
        profile.goals = list(goals_map.values())
        return self.save_profile(profile)

    def add_device(
        self,
        device_name: str,
        device_type: str,
        *,
        room: str | None = None,
        notes: str | None = None,
        sensitivity: SensitivityLevel = "normal",
    ) -> PersonalProfile:
        cleaned_name = device_name.strip()
        if not cleaned_name:
            raise ValueError("Device name cannot be empty")
        profile = self._profile.model_copy(deep=True)
        dev_map = {d.device_name.lower(): d for d in profile.devices}
        dev_map[cleaned_name.lower()] = DeviceRoomEntry(
            device_name=cleaned_name,
            device_type=device_type.strip(),
            room=room.strip() if room else None,
            notes=notes.strip() if notes else None,
            sensitivity=sensitivity,
        )
        profile.devices = list(dev_map.values())
        return self.save_profile(profile)

    def add_boundary(
        self,
        rule: str,
        *,
        sensitivity: SensitivityLevel = "local_only",
    ) -> PersonalProfile:
        cleaned = rule.strip()
        if not cleaned:
            raise ValueError("Boundary rule cannot be empty")
        profile = self._profile.model_copy(deep=True)
        b_map = {b.rule.lower(): b for b in profile.boundaries}
        b_map[cleaned.lower()] = BoundaryRule(rule=cleaned, sensitivity=sensitivity)
        profile.boundaries = list(b_map.values())
        return self.save_profile(profile)

    def export_json(self, *, indent: int = 2) -> str:
        return self._profile.model_dump_json(indent=indent)

    def wipe_profile(self) -> PersonalProfile:
        return self.save_profile(PersonalProfile())

    def select_cloud_context(self, user_text: str) -> str | None:
        return self.selector.select_context(self._profile, user_text)

    def answer_local_lookup(self, user_text: str, honorific: str) -> str | None:
        """Answer simple personal-profile lookups locally at zero API cost."""
        p = self._profile

        if _WHO_AM_I_RE.match(user_text):
            parts: list[str] = []
            name = p.identity.preferred_name or p.identity.full_name
            if name:
                parts.append(f"Name: {name}")
            if p.identity.location:
                parts.append(f"Location: {p.identity.location}")
            if p.identity.timezone:
                parts.append(f"Timezone: {p.identity.timezone}")
            if p.identity.occupation_or_role:
                parts.append(f"Role: {p.identity.occupation_or_role}")
            if p.preferences.favorite_drinks:
                parts.append("Favorite drinks: " + ", ".join(p.preferences.favorite_drinks))
            if p.goals:
                parts.append(f"Goals tracked: {len(p.goals)}")
            if p.people:
                parts.append(f"Important people saved: {len(p.people)}")
            if p.devices:
                parts.append(f"Devices mapped: {len(p.devices)}")
            if not parts:
                return (
                    f"I don't know much about you yet, {honorific}! "
                    "Run `/profile gemini-prompt` or `/profile onboard` so you can teach me everything about yourself."
                )
            return f"Here's what I know about you, {honorific}:\n• " + "\n• ".join(parts)

        if _MY_NAME_RE.match(user_text):
            name = p.identity.full_name or p.identity.preferred_name
            if name:
                return f"You're {name}, {honorific}."
            return f"I only have '{honorific}' right now—tell me your name anytime or run `/profile onboard`."

        if _MY_LOCATION_RE.match(user_text):
            loc = p.identity.location
            tz = p.identity.timezone
            if loc or tz:
                details = ", ".join(x for x in (loc, tz) if x)
                return f"I have you down as {details}, {honorific}."
            return f"I don't have your location or timezone saved yet, {honorific}."

        if _MY_SCHEDULE_RE.match(user_text):
            s = p.schedule
            sched_items = [
                f"Wake: {s.wake_time}" if s.wake_time else None,
                f"Sleep: {s.sleep_time}" if s.sleep_time else None,
                f"Work/Study: {s.work_or_study_hours}" if s.work_or_study_hours else None,
                f"Briefing: {s.preferred_briefing_time}" if s.preferred_briefing_time else None,
            ]
            clean_items = [x for x in sched_items if x]
            if clean_items:
                return f"Your schedule, {honorific}: " + " | ".join(clean_items)
            return f"I don't have your daily schedule saved yet, {honorific}."

        if _MY_GOALS_RE.match(user_text):
            if not p.goals:
                return f"No goals saved yet, {honorific}."
            lines = [f"• {g.title} [{g.category}]" + (f" — {g.details}" if g.details else "") for g in p.goals]
            return f"Your active goals, {honorific}:\n" + "\n".join(lines)

        if _MY_DEVICES_RE.match(user_text):
            if not p.devices:
                return f"No devices mapped yet, {honorific}."
            lines = [
                f"• {d.device_name} ({d.device_type})" + (f" in {d.room}" if d.room else "")
                for d in p.devices
            ]
            return f"Your mapped devices, {honorific}:\n" + "\n".join(lines)

        if person_match := _WHO_IS_PERSON_RE.match(user_text):
            target = person_match.group(1).strip().lower()
            for person in p.people:
                if person.name.lower() == target or (
                    person.nickname and person.nickname.lower() == target
                ):
                    extra = f" — {person.notes}" if person.notes else ""
                    return f"{person.name} is your {person.relationship}{extra}, {honorific}."

        return None
