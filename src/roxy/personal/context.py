"""Token-efficient, privacy-enforcing personal context selector."""

import re

from roxy.personal.schema import PersonalProfile

_SCHEDULE_SIGNAL = re.compile(
    r"\b(morning|evening|night|wake|sleep|schedule|schedules|routine|routines|briefing|today|tomorrow|busy|work|study|alarm|alarms|time)\b",
    re.IGNORECASE,
)
_PEOPLE_SIGNAL = re.compile(
    r"\b(who|people|person|contact|contacts|friend|friends|family|mom|mother|dad|father|brother|sister|partner|girlfriend|wife|colleague|colleagues|boss|text|call|email|message|birthday|gift)\b",
    re.IGNORECASE,
)
_PREF_SIGNAL = re.compile(
    r"\b(drink|drinks|coffee|tea|food|foods|eat|hungry|dinner|lunch|breakfast|snack|music|song|songs|playlist|artist|artists|movie|movies|show|shows|watch|tv|hobby|hobbies|like|love|hate|dislike|recommend|suggest|favorite|favorites)\b",
    re.IGNORECASE,
)
_GOALS_SIGNAL = re.compile(
    r"\b(goal|goals|habit|habits|workout|workouts|gym|fitness|study|learn|career|project|projects|focus|progress|motivate)\b",
    re.IGNORECASE,
)
_DEVICE_SIGNAL = re.compile(
    r"\b(device|devices|laptop|pc|phone|samsung|s26|tv|android tv|echo|alexa|meta|glasses|ray-ban|room|rooms|bedroom|living)\b",
    re.IGNORECASE,
)


class PersonalContextSelector:
    """Selects minimal cloud-safe personal context slices relevant to a turn.

    Strictly filters out any item marked `sensitivity == 'local_only'` and
    never emits `private_local_notes` into cloud prompts.
    """

    def select_context(self, profile: PersonalProfile, user_text: str) -> str | None:
        lines: list[str] = []

        # 1. Compact Core Identity Anchor (always tiny, cloud-safe only)
        if profile.identity.sensitivity == "normal":
            anchor_parts: list[str] = []
            name = profile.identity.preferred_name or profile.identity.full_name
            if name:
                anchor_parts.append(f"Name={name}")
            if profile.identity.location:
                anchor_parts.append(f"Location={profile.identity.location}")
            if profile.identity.timezone:
                anchor_parts.append(f"TZ={profile.identity.timezone}")
            if profile.identity.occupation_or_role:
                anchor_parts.append(f"Role={profile.identity.occupation_or_role}")
            if anchor_parts:
                lines.append("User: " + " | ".join(anchor_parts))

        # 2. Schedule slice
        if profile.schedule.sensitivity == "normal" and _SCHEDULE_SIGNAL.search(user_text):
            sched_parts: list[str] = []
            if profile.schedule.wake_time:
                sched_parts.append(f"Wake={profile.schedule.wake_time}")
            if profile.schedule.sleep_time:
                sched_parts.append(f"Sleep={profile.schedule.sleep_time}")
            if profile.schedule.work_or_study_hours:
                sched_parts.append(f"Hours={profile.schedule.work_or_study_hours}")
            if profile.schedule.morning_routine:
                sched_parts.append(f"Morning={profile.schedule.morning_routine}")
            if profile.schedule.evening_routine:
                sched_parts.append(f"Evening={profile.schedule.evening_routine}")
            if sched_parts:
                lines.append("Schedule: " + "; ".join(sched_parts))

        # 3. People slice (match either explicit name/nickname or people/communication intent)
        lowered = user_text.lower()
        cloud_people = [p for p in profile.people if p.sensitivity == "normal"]
        matched_people = [
            p
            for p in cloud_people
            if p.name.lower() in lowered
            or (p.nickname and p.nickname.lower() in lowered)
        ]
        if matched_people:
            p_strs = [
                f"{p.name} ({p.relationship}" + (f", {p.notes}" if p.notes else "") + ")"
                for p in matched_people[:4]
            ]
            lines.append("People: " + "; ".join(p_strs))
        elif cloud_people and _PEOPLE_SIGNAL.search(user_text):
            p_strs = [f"{p.name} ({p.relationship})" for p in cloud_people[:5]]
            lines.append("Key People: " + "; ".join(p_strs))

        # 4. Preferences slice
        if profile.preferences.sensitivity == "normal" and _PREF_SIGNAL.search(user_text):
            pref_parts: list[str] = []
            if profile.preferences.favorite_drinks:
                pref_parts.append("Drinks=" + ", ".join(profile.preferences.favorite_drinks[:4]))
            if profile.preferences.favorite_foods:
                pref_parts.append("Foods=" + ", ".join(profile.preferences.favorite_foods[:4]))
            if profile.preferences.music_and_artists:
                pref_parts.append("Music=" + ", ".join(profile.preferences.music_and_artists[:4]))
            if profile.preferences.shows_and_movies:
                pref_parts.append("Shows=" + ", ".join(profile.preferences.shows_and_movies[:4]))
            if profile.preferences.hobbies_and_interests:
                pref_parts.append(
                    "Hobbies=" + ", ".join(profile.preferences.hobbies_and_interests[:4])
                )
            if profile.preferences.dislikes:
                pref_parts.append("Dislikes=" + ", ".join(profile.preferences.dislikes[:4]))
            if pref_parts:
                lines.append("Preferences: " + " | ".join(pref_parts))

        # 5. Goals slice
        cloud_goals = [g for g in profile.goals if g.sensitivity == "normal"]
        if cloud_goals and _GOALS_SIGNAL.search(user_text):
            g_strs = [
                f"{g.title} [{g.category}]" + (f": {g.details}" if g.details else "")
                for g in cloud_goals[:4]
            ]
            lines.append("Goals: " + "; ".join(g_strs))

        # 6. Devices/Rooms slice
        cloud_devices = [d for d in profile.devices if d.sensitivity == "normal"]
        if cloud_devices and _DEVICE_SIGNAL.search(user_text):
            d_strs = [
                f"{d.device_name}" + (f" ({d.room})" if d.room else "")
                for d in cloud_devices[:6]
            ]
            lines.append("Devices: " + ", ".join(d_strs))

        # 7. Normal-sensitivity behavioral boundaries only (never local_only!)
        cloud_boundaries = [b for b in profile.boundaries if b.sensitivity == "normal"]
        if cloud_boundaries:
            lines.append("Boundaries: " + "; ".join(b.rule for b in cloud_boundaries[:3]))

        if not lines:
            return None
        return "[Personal Profile Context]\n" + "\n".join(lines)
