"""Hybrid LLM router for selecting between local, cached, fast, and reasoning tiers."""

import re
from dataclasses import dataclass
from enum import StrEnum


class RouteTier(StrEnum):
    """Execution tier chosen by the hybrid router."""

    LOCAL = "local"
    CACHE = "cache"
    FAST = "fast"
    REASONING = "reasoning"


@dataclass(frozen=True)
class RouteDecision:
    """Result of routing a user request to an execution tier."""

    tier: RouteTier
    model_name: str
    reason: str
    forced: bool = False


_REASONING_KEYWORDS = re.compile(
    r"\b("
    r"architect|architecture|analyze|analysis|compare|comparison|debug|diagnose|"
    r"evaluate|explain why|implement|optimize|refactor|review|"
    r"roadmap|strategy|tradeoff|trade-offs|troubleshoot|write code|"
    r"step by step|deep dive|"
    r"(?:design|plan)\s+(?:a|an|the|how|out)\s+(?:system|architecture|api|app|database|schema|module|gateway|workflow|migration)"
    r")\b",
    re.IGNORECASE,
)

_CODE_SIGNAL = re.compile(r"```|\b(def |class |import |SELECT |async def )\b")

_DENSE_VISION_SIGNAL = re.compile(
    r"\b(?:read|transcribe|menu|ingredients|receipt|nutrition|nutritional|label|serial|error code|fine print|document|price|calories)\b",
    re.IGNORECASE,
)

_QUICK_COMMAND_SIGNAL = re.compile(
    r"^\s*("
    r"hi|hey|hello|good morning|good evening|good night|thanks|thank you|"
    r"what time|time is it|status|call me|turn on|turn off|pause|play|stop|"
    r"mute|unmute|volume|set timer|remind me|yes|no|confirm|cancel"
    r")\b",
    re.IGNORECASE,
)

_TOOL_INTENT_SIGNAL = re.compile(
    r"\b("
    r"time|clock|date|today|status|online|model|honorific|"
    r"call me|address me|text|message|sms|whatsapp|email|send|tell|notify|"
    r"remember|recall|memory|memories|forget|note|save this chat|bookmark|archive|"
    r"profile|about me|my name|my goal|my schedule|my device|"
    r"alarm|alarms|reminder|reminders|remind|timer|timers|calendar|event|events|briefing|"
    r"tv|television|roku|streamer|call|phone|tablet|tab|s26|mobile|laptop|omen|dial|search|look up|lookup|web|"
    r"bluetooth|bt|headphone|headphones|earbud|earbuds|buds|xm5|sony|pixel|galaxy|connect|disconnect|pair|"
    r"volume|mute|unmute|sound|audio|loud|louder|quiet|quieter|softer|"
    r"brightness|bright|brighter|dim|dimmer|screen|flashlight|torch|light|dnd|disturb|silent|"
    r"open|launch|start|close|app|settings|spotify|youtube|whatsapp|instagram|netflix|chrome|gmail|maps|camera|"
    r"pause|play|resume|stop|next|previous|skip|rewind|fast|music|song|track|media|video|movie|series|watch|stream|"
    r"turn|switch|reduce|lower|decrease|increase|raise|set|adjust|control|wake|enable|disable|"
    r"deal|deals|offer|offers|discount|coupon|marketplace|auction|cheap|cheapest|price|compare|watch"
    r")\b",
    re.IGNORECASE,
)


class HybridRouter:
    """Routes requests across Fast and Reasoning cloud tiers with tool-schema pruning."""

    def __init__(self, fast_model: str, reasoning_model: str) -> None:
        self.fast_model = fast_model
        self.reasoning_model = reasoning_model

    @staticmethod
    def needs_tools(user_text: str) -> bool:
        """Return True only when the message likely needs tool declarations."""
        return _TOOL_INTENT_SIGNAL.search(user_text) is not None

    def route(
        self,
        user_text: str,
        *,
        force_tier: RouteTier | None = None,
        has_pending_confirmation: bool = False,
        has_image: bool = False,
        vision_profile: str | None = None,
    ) -> RouteDecision:
        """Choose the optimal cloud model tier and model identifier for `user_text`."""
        if force_tier in (RouteTier.FAST, RouteTier.REASONING):
            model = self.fast_model if force_tier == RouteTier.FAST else self.reasoning_model
            return RouteDecision(
                tier=force_tier,
                model_name=model,
                reason=f"Explicitly overridden to {force_tier.value} tier",
                forced=True,
            )

        cleaned = user_text.strip()
        if has_pending_confirmation and len(cleaned.split()) <= 5:
            return RouteDecision(
                tier=RouteTier.FAST,
                model_name=self.fast_model,
                reason="Short confirmation response routed to fast tier",
            )

        if _CODE_SIGNAL.search(cleaned):
            return RouteDecision(
                tier=RouteTier.REASONING,
                model_name=self.reasoning_model,
                reason="Code snippet or technical syntax detected",
            )

        if has_image and (vision_profile == "1280px@85%" or _DENSE_VISION_SIGNAL.search(cleaned)):
            return RouteDecision(
                tier=RouteTier.REASONING,
                model_name=self.reasoning_model,
                reason="Dense OCR or high-detail vision query routed to reasoning tier",
            )

        if _REASONING_KEYWORDS.search(cleaned):
            return RouteDecision(
                tier=RouteTier.REASONING,
                model_name=self.reasoning_model,
                reason="Complex planning, analysis, or engineering intent detected",
            )

        if _QUICK_COMMAND_SIGNAL.search(cleaned) and len(cleaned.split()) <= 16:
            return RouteDecision(
                tier=RouteTier.FAST,
                model_name=self.fast_model,
                reason="Quick greeting, status check, or device command",
            )

        word_count = len(cleaned.split())
        question_marks = cleaned.count("?")
        if word_count >= 35 or question_marks >= 2:
            return RouteDecision(
                tier=RouteTier.REASONING,
                model_name=self.reasoning_model,
                reason="Long or multi-part prompt routed to reasoning tier",
            )

        return RouteDecision(
            tier=RouteTier.FAST,
            model_name=self.fast_model,
            reason="Standard conversational turn routed to fast tier",
        )
