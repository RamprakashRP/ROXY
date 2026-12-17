"""Pydantic schema for ROXY's Personal Customization & User Identity domains."""

from typing import Literal

from pydantic import BaseModel, Field

SensitivityLevel = Literal["normal", "local_only"]


class IdentityInfo(BaseModel):
    """Core user identity and background."""

    full_name: str | None = None
    preferred_name: str | None = None
    nicknames: list[str] = Field(default_factory=list)
    age_or_birthday: str | None = None
    location: str | None = None
    timezone: str | None = None
    occupation_or_role: str | None = None
    languages: list[str] = Field(default_factory=lambda: ["English"])
    bio_summary: str | None = None
    sensitivity: SensitivityLevel = "normal"


class ScheduleInfo(BaseModel):
    """Daily rhythm, sleep/wake schedule, and recurring routines."""

    wake_time: str | None = None
    sleep_time: str | None = None
    work_or_study_hours: str | None = None
    morning_routine: str | None = None
    evening_routine: str | None = None
    preferred_briefing_time: str | None = None
    sensitivity: SensitivityLevel = "normal"


class PersonContact(BaseModel):
    """Important person in the user's life."""

    name: str
    relationship: str = "contact"
    nickname: str | None = None
    phone_number: str | None = None
    notes: str | None = None
    sensitivity: SensitivityLevel = "normal"


class PreferencesInfo(BaseModel):
    """Personal tastes, favorites, dislikes, and communication preferences."""

    favorite_drinks: list[str] = Field(default_factory=list)
    favorite_foods: list[str] = Field(default_factory=list)
    music_and_artists: list[str] = Field(default_factory=list)
    shows_and_movies: list[str] = Field(default_factory=list)
    hobbies_and_interests: list[str] = Field(default_factory=list)
    dislikes: list[str] = Field(default_factory=list)
    communication_style: str | None = None
    sensitivity: SensitivityLevel = "normal"


class GoalEntry(BaseModel):
    """Personal goal, habit, or active focus area."""

    title: str
    category: str = "general"  # health | career | learning | finance | personal
    details: str | None = None
    sensitivity: SensitivityLevel = "normal"


class DeviceRoomEntry(BaseModel):
    """Device and room mapping in the user's ecosystem."""

    device_name: str
    device_type: str  # windows-laptop | samsung-s26-ultra | google-android-tv | echo-dot | rayban-meta
    room: str | None = None
    notes: str | None = None
    sensitivity: SensitivityLevel = "normal"


class BoundaryRule(BaseModel):
    """Privacy or behavioral boundary ROXY must respect."""

    rule: str
    sensitivity: SensitivityLevel = "local_only"


class PersonalProfile(BaseModel):
    """Complete structured personal knowledge profile exclusively for the user."""

    identity: IdentityInfo = Field(default_factory=IdentityInfo)
    schedule: ScheduleInfo = Field(default_factory=ScheduleInfo)
    people: list[PersonContact] = Field(default_factory=list)
    preferences: PreferencesInfo = Field(default_factory=PreferencesInfo)
    goals: list[GoalEntry] = Field(default_factory=list)
    devices: list[DeviceRoomEntry] = Field(default_factory=list)
    boundaries: list[BoundaryRule] = Field(default_factory=list)
    extra_notes: dict[str, str] = Field(default_factory=dict)
    private_local_notes: dict[str, str] = Field(
        default_factory=dict,
        description="Sensitive personal notes strictly blocked from cloud LLM prompts.",
    )
