"""Unit tests for the ROXY Persona Engine."""

from roxy.brain.persona import PersonaProfile, build_system_prompt


def test_build_system_prompt_includes_honorific_and_honesty_guardrails() -> None:
    profile = PersonaProfile(honorific="Sir", flirt_level="playful", response_mode="conversational")
    prompt = build_system_prompt(profile, device_type="samsung-s26-ultra", room="bedroom")

    assert 'Address the user as "Sir"' in prompt
    assert "samsung-s26-ultra" in prompt
    assert "bedroom" in prompt
    assert "Never be sycophantic" in prompt
    assert "Never fabricate tool results" in prompt


def test_build_system_prompt_respects_custom_honorific_and_concise_mode() -> None:
    profile = PersonaProfile(honorific="Boss", flirt_level="off", response_mode="concise")
    prompt = build_system_prompt(profile)

    assert 'Address the user as "Boss"' in prompt
    assert "1–3 short sentences" in prompt
    assert "without flirtatious remarks" in prompt
