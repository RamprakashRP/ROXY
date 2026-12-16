"""Personal customization, user identity schema, Gemini import, and selective context injection."""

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
    IdentityInfo,
    PersonalProfile,
    PersonContact,
    PreferencesInfo,
    ScheduleInfo,
    SensitivityLevel,
)
from roxy.personal.service import PersonalProfileService

__all__ = [
    "BoundaryRule",
    "DeviceRoomEntry",
    "GoalEntry",
    "IdentityInfo",
    "PersonContact",
    "PersonalContextSelector",
    "PersonalProfile",
    "PersonalProfileService",
    "PreferencesInfo",
    "ScheduleInfo",
    "SensitivityLevel",
    "build_gemini_export_prompt",
    "extract_json_payload",
    "find_missing_profile_fields",
    "merge_personal_profiles",
]
