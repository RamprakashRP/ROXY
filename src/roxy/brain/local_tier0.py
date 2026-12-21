"""Tier 0 zero-API local handlers for ROXY (0 tokens, sub-5ms responses)."""

import ast
import math
import operator
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from roxy.brain.persona import PersonaProfile
from roxy.brain.tools import ActionTier, ToolContext, ToolExecutionResult, ToolRegistry

_GREETING_RE = re.compile(
    r"^\s*(hi|hii+|hey|heyy+|hello|yo|hiya|sup|howdy|good\s+(morning|afternoon|evening|night))"
    r"(?:\s+(?:roxy|there|girl))?\s*[!.,?]*\s*$",
    re.IGNORECASE,
)
_HOW_ARE_YOU_RE = re.compile(
    r"^\s*(?:hey\s+roxy[, ]+)?(?:how\s+are\s+you(?:\s+doing|\s+today|\s+tonight)?|how'?s\s+it\s+going|what'?s\s+up|wassup)"
    r"\s*[!?.,]*\s*$",
    re.IGNORECASE,
)
_THANKS_RE = re.compile(
    r"^\s*(thanks|thank\s+you|thx|ty|appreciate\s+it)(?:\s+(?:so\s+much|roxy))?\s*[!.,]*\s*$",
    re.IGNORECASE,
)
_BYE_RE = re.compile(
    r"^\s*(bye|goodbye|see\s+you|see\s+ya|good\s+night|gn|talk\s+later|catch\s+you\s+later)"
    r"(?:\s+roxy)?\s*[!.,]*\s*$",
    re.IGNORECASE,
)
_WHO_ARE_YOU_RE = re.compile(
    r"^\s*(?:hey\s+roxy[, ]+)?(?:who\s+(?:are|r)\s+you|what\s+(?:are|r)\s+you|who\s+is\s+roxy|"
    r"what(?:'s|\s+is)\s+your\s+name|introduce\s+yourself|tell\s+me\s+about\s+yourself)"
    r"\s*[?!.,]*\s*$",
    re.IGNORECASE,
)
_CAPABILITIES_RE = re.compile(
    r"^\s*(?:what\s+can\s+you\s+do(?:\s+for\s+me)?|how\s+can\s+you\s+help(?:\s+me)?)\s*[?!.,]*\s*$",
    re.IGNORECASE,
)
_TIME_RE = re.compile(
    r"^\s*(?:what(?:'s|\s+is)\s+the\s+time(?:\s+right\s+now)?|what\s+time\s+is\s+it(?:\s+now)?|current\s+time|time\s+now|time)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"^\s*(?:what(?:'s|\s+is)\s+the\s+date(?:\s+today)?|what\s+day\s+is\s+it(?:\s+today)?|today'?s\s+date|date)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_STATUS_RE = re.compile(
    r"^\s*(?:(?:system|roxy)\s+status|status(?:\s+check)?|are\s+you\s+(?:online|up|there|awake))\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_HONORIFIC_RE = re.compile(
    r"^\s*(?:please\s+)?(?:call\s+me|address\s+me\s+as)\s+([A-Za-z][A-Za-z0-9 _'-]{0,24})\s*[!.]*\s*$",
    re.IGNORECASE,
)
_MATH_PREFIX_RE = re.compile(
    r"^\s*(?:(?:what(?:'s|\s+is)|calculate|compute|solve|eval(?:uate)?)\s+)?([0-9+\-*/().%\s^]+)\s*[?=]*\s*$",
    re.IGNORECASE,
)
_REMEMBER_RE = re.compile(
    r"^\s*(?:please\s+)?(?:remember\s+that|save\s+(?:a\s+)?memory(?:\s+that)?|note\s+that)\s+([^?]+?)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_SAVE_CHAT_RE = re.compile(
    r"^\s*(?:please\s+)?(?:save|bookmark|archive|keep)\s+(?:this|the|our|current)\s+(?:whole\s+)?(?:chat|conversation|thread)(?:\s+(?:as|called|named|titled)\s+(.+?))?\s*[!.]*\s*$",
    re.IGNORECASE,
)
_RECALL_RE = re.compile(
    r"^\s*(?:what\s+do\s+you\s+remember(?:\s+about\s+(.+?))?|(?:list|show)\s+(?:my\s+)?memories)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_TV_POWER_RE = re.compile(
    r"^\s*(?:(?:please\s+)?(?:turn|switch)\s+(on|off)\s+(?:the\s+)?tv|(?:turn|switch)\s+(?:the\s+)?tv\s+(on|off)|tv\s+(on|off))\s*[!.]*\s*$",
    re.IGNORECASE,
)
_TV_MEDIA_RE = re.compile(
    r"^\s*(?:(?:please\s+)?(pause|play|play\s+pause|mute|unmute|rewind|fast\s+forward)\s+(?:the\s+)?tv|(volume\s+up|volume\s+down)\s+(?:on\s+(?:the\s+)?tv)|(?:go\s+|press\s+)?(home|back|up|down|left|right|select|ok)\s+(?:on\s+(?:the\s+)?)?tv|tv\s+(home|back|mute|unmute|pause|play|settings|up|down|left|right|select|ok|rewind|fast\s+forward)|(?:open\s+)(?:the\s+)?tv\s+(settings)|(?:open\s+)(settings)\s+on\s+(?:the\s+)?tv)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_TV_OPEN_APP_RE = re.compile(
    r"^\s*(?:please\s+)?(?:open|launch|start)\s+([A-Za-z0-9.+_' -]{2,40}?)\s+(?:on|in)\s+(?:the\s+)?tv\s*[!.]*\s*$",
    re.IGNORECASE,
)
_TV_MEDIA_VOLUME_RE = re.compile(
    r"^\s*(?:(?:(volume\s+up|increase|raise|turn\s+up)|(volume\s+down|reduce|lower|decrease|turn\s+down))\s+(?:the\s+)?tv(?:'s)?\s+volume(?:\s+on\s+(?:the\s+)?tv)?)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_CMD_WAKE_PREFIX_RE = re.compile(
    r"^(?:(?:hey|ok|okay|hi)\s+roxy[,:\s]+|roxy[,:\s]+)?(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+|just\s+)*",
    re.IGNORECASE,
)
_CMD_POLITE_SUFFIX_RE = re.compile(r"(?:\s+(?:please|right\s+now|now))?[.!?,\s]*$", re.IGNORECASE)
_TV_PLAY_MEDIA_RE = re.compile(
    r"^\s*(?:please\s+)?(?:play|watch|stream|listen\s+to)\s+(.+?)(?:\s+(?:on|from|in)\s+([A-Za-z0-9.+_' -]{2,40}?))?\s+(?:on|in)\s+(?:the\s+)?tv\s*[!.]*\s*$",
    re.IGNORECASE,
)
_MOBILE_OPEN_APP_RE = re.compile(
    r"^\s*(?:please\s+)?(?:open|launch|start)\s+([A-Za-z0-9.+_' -]{2,40}?)\s+(?:on|in)\s+(?:my\s+)?(phone|s26(?:\s+ultra)?|tablet|tab(?:\s+s12)?)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_MOBILE_ALARM_RE = re.compile(
    r"^\s*(?:please\s+)?set\s+(?:a\s+|an\s+)?(?:(phone|tablet|tab)\s+)?alarm(?:\s+on\s+(?:my\s+)?(phone|s26(?:\s+ultra)?|tablet|tab(?:\s+s12)?))?\s+(?:for|at)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s+(?:called|named|for)\s+(.+))?\s*[!.]*\s*$",
    re.IGNORECASE,
)
_MOBILE_VOLUME_RE = re.compile(
    r"^\s*(?:please\s+)?(?:(?:(reduce|decrease|lower|turn\s+down|volume\s+down|increase|raise|turn\s+up|volume\s+up)\s+(?:the\s+)?(?:(media|music|ring|ringer|alarm|call)\s+)?volume)|(?:volume\s+(up|down))|(?:set\s+(?:the\s+)?(?:(media|music|ring|ringer|alarm|call)\s+)?volume\s+(?:to\s+)?(\d{1,3})\s*%?)|(mute|unmute)(?:\s+(?:my\s+)?(?:phone|tablet|tab|volume|sound))?)(?:\s+on\s+(?:my\s+)?(phone|s26(?:\s+ultra)?|tablet|tab(?:\s+s12)?))?\s*[!.]*\s*$",
    re.IGNORECASE,
)
_MOBILE_HARDWARE_RE = re.compile(
    r"^\s*(?:please\s+)?(?:(?:turn|switch)\s+(on|off)\s+(?:the\s+)?(flashlight|torch|do\s+not\s+disturb|dnd)|(?:(flashlight|torch|do\s+not\s+disturb|dnd)\s+(on|off))|(?:(increase|raise|turn\s+up|brightness\s+up|reduce|decrease|lower|dim|turn\s+down|brightness\s+down)\s+(?:the\s+)?(?:screen\s+brightness|brightness|screen))|(?:set\s+(?:the\s+)?(?:screen\s+)?brightness\s+(?:to\s+)?(\d{1,3})\s*%?)|(?:(pause|play|resume)\s+(?:the\s+)?(?:music|media|song|playback))|(?:(next|skip|previous)\s+(?:song|track)))(?:\s+on\s+(?:my\s+)?(phone|s26(?:\s+ultra)?|tablet|tab(?:\s+s12)?))?\s*[!.]*\s*$",
    re.IGNORECASE,
)
_MOBILE_WAKE_WORD_RE = re.compile(
    r"^\s*(?:(?:turn|switch)\s+(on|off)|enable|disable|activate|deactivate)\s+(?:(?:the\s+)?(?:always[- ]on\s+)?(?:hey\s+roxy(?:\s+wake\s+word)?|wake\s*word(?:\s+listening)?))(?:\s+on\s+(?:my\s+)?(phone|s26(?:\s+ultra)?|tablet|tab(?:\s+s12)?))?\s*[!.]*\s*$",
    re.IGNORECASE,
)
_BT_SWITCH_RE = re.compile(
    r"^\s*(?:(?:switch|move|route|transfer)\s+)?(.+?)\s+(?:from|off)\s+(?:my\s+)?(phone|s26(?:\s+ultra)?|tablet|tab(?:\s+s12)?|(?:galaxy\s+)?watch(?:\s*9)?|tv|google\s+tv|android\s+tv|laptop|omen(?:\s+16)?|pc)\s+(?:to|onto)\s+(?:my\s+)?(phone|s26(?:\s+ultra)?|tablet|tab(?:\s+s12)?|(?:galaxy\s+)?watch(?:\s*9)?|tv|google\s+tv|android\s+tv|laptop|omen(?:\s+16)?|pc)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_BT_CONNECT_RE = re.compile(
    r"^\s*(connect|pair|route|switch)\s+(.+?)\s+(?:to|with|on)\s+(?:my\s+)?(phone|s26(?:\s+ultra)?|tablet|tab(?:\s+s12)?|(?:galaxy\s+)?watch(?:\s*9)?|tv|google\s+tv|android\s+tv|laptop|omen(?:\s+16)?|pc)\s*[!.]*\s*$",
    re.IGNORECASE,
)
_BT_DISCONNECT_RE = re.compile(
    r"^\s*disconnect\s+(.+?)(?:\s+(?:from|on)\s+(?:my\s+)?(phone|s26(?:\s+ultra)?|tablet|tab(?:\s+s12)?|(?:galaxy\s+)?watch(?:\s*9)?|tv|google\s+tv|android\s+tv|laptop|omen(?:\s+16)?|pc))?\s*[!.]*\s*$",
    re.IGNORECASE,
)
_ALARM_REMINDER_RE = re.compile(
    r"^\s*(?:please\s+)?(?:set\s+(?:an?\s+)?(alarm|timer)\s+(?:for|in)\s+(.+?)(?:\s+(?:to|for|called|named)\s+(.+))?|remind\s+me\s+(?:(in\s+\d+\s*\w+|at\s+.+?))\s+to\s+(.+?))\s*[!.]*\s*$",
    re.IGNORECASE,
)
_LIST_ALARMS_RE = re.compile(
    r"^\s*(?:list|show|what\s+are)\s+(?:my\s+)?(?:alarms|reminders|timers)(?:\s+and\s+(?:alarms|reminders))?\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_BRIEFING_RE = re.compile(
    r"^\s*(?:give\s+me\s+(?:my\s+)?|show\s+(?:my\s+)?)?(?:daily|morning)\s+briefing\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_LIST_DEALS_RE = re.compile(
    r"^\s*(?:list|show|check)\s+(?:my\s+)?(?:deal\s+watchlist|deals|price\s+watches)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_AVAILABILITY_RE = re.compile(
    r"^\s*(?:(?:am\s+i\s+(?:free|busy|available))|(?:do\s+i\s+have\s+(?:any\s+)?(?:work|classes|meetings|events|plans|anything))|(?:check\s+my\s+(?:calendar|schedule))|(?:what(?:'s|\s+is)\s+on\s+my\s+(?:calendar|schedule)))\s*(?:(?:for|on)\s+)?(.+?)?\s*[?!.]*\s*$",
    re.IGNORECASE,
)

_SAFE_BINOPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_SAFE_UNARYOPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


@dataclass(frozen=True)
class LocalTier0Match:
    """Result returned by a deterministic zero-cost Tier 0 handler."""

    reply_text: str
    handler_name: str
    tool_results: list[ToolExecutionResult]


def safe_evaluate_math(expression: str) -> str | None:
    """Safely evaluate basic arithmetic via AST with strict complexity bounds."""
    cleaned = expression.strip().replace("^", "**")
    if not cleaned or len(cleaned) > 80:
        return None
    if not any(op in cleaned for op in ("+", "-", "*", "/", "%")):
        return None
    if not re.fullmatch(r"[0-9+\-*/().%\s]+", cleaned):
        return None

    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError:
        return None

    def _eval(node: ast.AST, depth: int) -> float:
        if depth > 12:
            raise ValueError("Expression too deeply nested")
        if isinstance(node, ast.Expression):
            return _eval(node.body, depth + 1)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARYOPS:
            return _SAFE_UNARYOPS[type(node.op)](_eval(node.operand, depth + 1))
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BINOPS:
            left = _eval(node.left, depth + 1)
            right = _eval(node.right, depth + 1)
            if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 10_000):
                raise ValueError("Exponent out of safe bounds")
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ZeroDivisionError("Division by zero")
            return _SAFE_BINOPS[type(node.op)](left, right)
        raise ValueError("Unsupported AST node")

    try:
        value = _eval(tree, 0)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None

    if math.isnan(value) or abs(value) > 1e15:
        return None
    if value.is_integer():
        return str(int(value))
    return f"{value:.6f}".rstrip("0").rstrip(".")


class LocalTier0Handler:
    """Deterministic zero-API handler preserving ROXY's persona without LLM calls."""

    def __init__(
        self,
        *,
        weather_fetcher: Callable[[str], str | None] | None = None,
    ) -> None:
        self._turn_counter = 0
        self._weather_fetcher = weather_fetcher

    def try_handle(
        self,
        user_text: str,
        persona: PersonaProfile,
        context: ToolContext,
        registry: ToolRegistry,
    ) -> LocalTier0Match | None:
        """Attempt to fulfill `user_text` locally with zero API credits."""
        cleaned = user_text.strip()
        self._turn_counter += 1

        if match := _GREETING_RE.match(cleaned):
            return LocalTier0Match(
                reply_text=self._greeting_reply(match.group(1), persona),
                handler_name="local_greeting",
                tool_results=[],
            )

        if _HOW_ARE_YOU_RE.match(cleaned):
            return LocalTier0Match(
                reply_text=self._how_are_you_reply(persona),
                handler_name="local_smalltalk",
                tool_results=[],
            )

        if _THANKS_RE.match(cleaned):
            return LocalTier0Match(
                reply_text=self._thanks_reply(persona),
                handler_name="local_thanks",
                tool_results=[],
            )

        if _BYE_RE.match(cleaned):
            return LocalTier0Match(
                reply_text=self._bye_reply(persona),
                handler_name="local_farewell",
                tool_results=[],
            )

        if _WHO_ARE_YOU_RE.match(cleaned):
            return LocalTier0Match(
                reply_text=self._who_are_you_reply(persona),
                handler_name="local_identity",
                tool_results=[],
            )

        if _CAPABILITIES_RE.match(cleaned):
            return LocalTier0Match(
                reply_text=self._capabilities_reply(persona),
                handler_name="local_capabilities",
                tool_results=[],
            )

        if _TIME_RE.match(cleaned):
            res = registry.invoke("get_current_time", {}, context)
            if res.status == "executed":
                readable = res.output.get("readable", res.output.get("iso", ""))
                reply = (
                    f"It's {readable}, {persona.honorific}."
                    if persona.response_mode == "concise"
                    else f"It's currently {readable}, {persona.honorific}. What can I take off your plate?"
                )
                return LocalTier0Match(
                    reply_text=reply,
                    handler_name="local_time_tool",
                    tool_results=[res],
                )

        if _DATE_RE.match(cleaned):
            res = registry.invoke("get_current_time", {}, context)
            if res.status == "executed":
                now = datetime.now().astimezone()
                date_str = now.strftime("%A, %B %d, %Y")
                reply = f"Today is {date_str}, {persona.honorific}."
                return LocalTier0Match(
                    reply_text=reply,
                    handler_name="local_date_tool",
                    tool_results=[res],
                )

        if _STATUS_RE.match(cleaned):
            res = registry.invoke("get_system_status", {}, context)
            if res.status == "executed":
                reply = (
                    f"All systems are online and running smoothly for you, {persona.honorific}. "
                    f"Fast tier: {res.output.get('fast_model')}, reasoning tier: {res.output.get('reasoning_model')}."
                )
                return LocalTier0Match(
                    reply_text=reply,
                    handler_name="local_status_tool",
                    tool_results=[res],
                )

        if h_match := _HONORIFIC_RE.match(cleaned):
            candidate = h_match.group(1).strip()
            tool = registry.get("update_user_honorific")
            if tool and tool.tier == ActionTier.TIER_1_AUTO and candidate:
                res = registry.invoke("update_user_honorific", {"honorific": candidate}, context)
                if res.status == "executed":
                    persona.honorific = context.honorific
                    if persona.flirt_level == "playful":
                        reply = f"Consider it done—I'll call you {persona.honorific} from now on. Sounds even better on my lips."
                    else:
                        reply = f"Of course—I'll address you as {persona.honorific} from now on."
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_honorific_tool",
                        tool_results=[res],
                    )

        if m_match := _MATH_PREFIX_RE.match(cleaned):
            expr = m_match.group(1)
            answer = safe_evaluate_math(expr)
            if answer is not None:
                reply = (
                    f"{answer}, {persona.honorific}."
                    if persona.response_mode == "concise"
                    else f"That comes out to {answer}, {persona.honorific}."
                )
                return LocalTier0Match(
                    reply_text=reply,
                    handler_name="local_math",
                    tool_results=[],
                )

        if context.memory is not None and (rem_match := _REMEMBER_RE.match(cleaned)):
            fact = rem_match.group(1).strip()
            if fact and not re.search(r"\b(and\s+(?:explain|tell|plan|write|send))\b", fact, re.IGNORECASE):
                res = registry.invoke(
                    "remember_memory",
                    {"content": fact, "kind": "fact"},
                    context,
                )
                if res.status == "executed":
                    if res.output.get("created_new"):
                        reply = (
                            f"Saved, {persona.honorific}: \"{fact}\"."
                            if persona.response_mode == "concise"
                            else f"Got it, {persona.honorific}—I'll remember that: \"{fact}\"."
                        )
                    else:
                        reply = f"I already had that tucked away for you, {persona.honorific}."
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_remember_tool",
                        tool_results=[res],
                    )

        if context.memory is not None and (rec_match := _RECALL_RE.match(cleaned)):
            topic = (rec_match.group(1) or "").strip()
            res = registry.invoke(
                "recall_memories",
                {"query": topic, "limit": 5},
                context,
            )
            if res.status == "executed":
                items = res.output.get("memories") or []
                if not items:
                    reply = (
                        f"I don't have any saved memories matching '{topic}' yet, {persona.honorific}."
                        if topic
                        else f"I don't have any long-term memories saved yet, {persona.honorific}."
                    )
                else:
                    lines = [f"• [{m['id']}] {m['content']}" for m in items]
                    header = (
                        f"Here's what I remember about {topic}, {persona.honorific}:"
                        if topic
                        else f"Here's what I have saved for you, {persona.honorific}:"
                    )
                    reply = f"{header}\n" + "\n".join(lines)
                return LocalTier0Match(
                    reply_text=reply,
                    handler_name="local_recall_tool",
                    tool_results=[res],
                )

        if context.personal is not None:
            personal_reply = context.personal.answer_local_lookup(cleaned, persona.honorific)
            if personal_reply is not None:
                return LocalTier0Match(
                    reply_text=personal_reply,
                    handler_name="local_personal_profile",
                    tool_results=[],
                )

        if context.tasks is not None:
            cmd_text = _CMD_POLITE_SUFFIX_RE.sub("", _CMD_WAKE_PREFIX_RE.sub("", cleaned).strip()).strip() or cleaned
            if tv_match := _TV_POWER_RE.match(cmd_text):
                action = next(g for g in tv_match.groups() if g).lower()
                res = registry.invoke("control_tv", {"action": action}, context)
                if res.status == "executed":
                    reply = f"Queued TV {action} for your bedroom Android TV, {persona.honorific}."
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_tv_power",
                        tool_results=[res],
                    )

            if media_match := _TV_MEDIA_RE.match(cmd_text):
                raw_cmd = next(g for g in media_match.groups() if g).lower()
                action = "select" if raw_cmd == "ok" else raw_cmd.replace(" ", "_")
                res = registry.invoke("control_tv", {"action": action}, context)
                if res.status == "executed":
                    reply = f"Done—queued TV {action.replace('_', ' ')}, {persona.honorific}."
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_tv_media",
                        tool_results=[res],
                    )

            if tv_vol_match := _TV_MEDIA_VOLUME_RE.match(cmd_text):
                action = "volume_up" if tv_vol_match.group(1) else "volume_down"
                res = registry.invoke("control_tv", {"action": action}, context)
                if res.status == "executed":
                    reply = f"Done—queued TV {action.replace('_', ' ')}, {persona.honorific}."
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_tv_media",
                        tool_results=[res],
                    )

            if app_match := _TV_OPEN_APP_RE.match(cmd_text):
                app_name = app_match.group(1).strip()
                if app_name.lower() == "settings":
                    res = registry.invoke("control_tv", {"action": "settings"}, context)
                    reply = f"Opening Settings on your Google TV, {persona.honorific}."
                else:
                    res = registry.invoke("control_tv", {"action": "open_app", "app": app_name}, context)
                    reply = f"Opening {app_name} on your Google TV, {persona.honorific}."
                if res.status == "executed":
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_tv_open_app",
                        tool_results=[res],
                    )

            if play_match := _TV_PLAY_MEDIA_RE.match(cmd_text):
                media_query = play_match.group(1).strip()
                app_name = (play_match.group(2) or "").strip() or None
                tool_args: dict[str, str] = {"action": "play_media", "query": media_query}
                if app_name is not None:
                    tool_args["app"] = app_name
                res = registry.invoke("control_tv", tool_args, context)
                if res.status == "executed":
                    via = f" on {app_name}" if app_name else ""
                    reply = f"Playing '{media_query}'{via} on your Google TV, {persona.honorific}."
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_tv_play_media",
                        tool_results=[res],
                    )

            if mobile_app_match := _MOBILE_OPEN_APP_RE.match(cmd_text):
                app_name = mobile_app_match.group(1).strip()
                raw_dev = mobile_app_match.group(2).strip().lower()
                target_kind = "tablet" if "tab" in raw_dev else "phone"
                res = registry.invoke(
                    "mobile_os_action",
                    {"action": "open_app", "target_device": target_kind, "app": app_name},
                    context,
                )
                if res.status == "executed":
                    dev_label = "Galaxy Tab S12 Ultra" if target_kind == "tablet" else "Samsung S26 Ultra"
                    return LocalTier0Match(
                        reply_text=f"Opening {app_name} on your {dev_label}, {persona.honorific}.",
                        handler_name="local_mobile_open_app",
                        tool_results=[res],
                    )

            if mobile_alarm_match := _MOBILE_ALARM_RE.match(cmd_text):
                raw_dev = (mobile_alarm_match.group(1) or mobile_alarm_match.group(2) or "").strip().lower()
                if raw_dev:
                    target_kind = "tablet" if "tab" in raw_dev else "phone"
                    hour = int(mobile_alarm_match.group(3))
                    minute = int(mobile_alarm_match.group(4) or 0)
                    ampm = (mobile_alarm_match.group(5) or "").lower()
                    if ampm == "pm" and hour < 12:
                        hour += 12
                    elif ampm == "am" and hour == 12:
                        hour = 0
                    label = (mobile_alarm_match.group(6) or "ROXY Alarm").strip()
                    if 0 <= hour <= 23 and 0 <= minute <= 59:
                        res = registry.invoke(
                            "mobile_os_action",
                            {
                                "action": "set_alarm",
                                "target_device": target_kind,
                                "hour": hour,
                                "minute": minute,
                                "label": label,
                            },
                            context,
                        )
                        if res.status == "executed":
                            dev_label = "Galaxy Tab S12 Ultra" if target_kind == "tablet" else "Samsung S26 Ultra"
                            return LocalTier0Match(
                                reply_text=(
                                    f"Set a native {hour:02d}:{minute:02d} alarm ('{label}') "
                                    f"on your {dev_label}, {persona.honorific}."
                                ),
                                handler_name="local_mobile_alarm",
                                tool_results=[res],
                            )

            if "tv" not in cmd_text.lower() and (mobile_vol_match := _MOBILE_VOLUME_RE.match(cmd_text)):
                raw_dev = (mobile_vol_match.group(7) or "").strip().lower()
                tool_args: dict[str, object] = {}
                if raw_dev:
                    tool_args["target_device"] = "tablet" if "tab" in raw_dev else "phone"
                if mobile_vol_match.group(5):
                    level = max(0, min(100, int(mobile_vol_match.group(5))))
                    stream = (mobile_vol_match.group(4) or "media").lower()
                    stream = "ring" if stream == "ringer" else ("media" if stream == "music" else stream)
                    tool_args.update({"action": "volume_set", "level": level, "stream": stream})
                    desc = f"set volume to {level}%"
                elif mobile_vol_match.group(6):
                    cmd = mobile_vol_match.group(6).lower()
                    tool_args.update({"action": cmd, "stream": "media"})
                    desc = f"{cmd}d audio"
                else:
                    dir_word = (mobile_vol_match.group(1) or mobile_vol_match.group(3) or "").lower()
                    is_up = any(w in dir_word for w in ("up", "increase", "raise"))
                    stream = (mobile_vol_match.group(2) or "media").lower()
                    stream = "ring" if stream == "ringer" else ("media" if stream == "music" else stream)
                    tool_args.update({"action": "volume_up" if is_up else "volume_down", "stream": stream})
                    desc = "turned up volume" if is_up else "reduced volume"
                res = registry.invoke("mobile_os_action", tool_args, context)
                if res.status == "executed":
                    return LocalTier0Match(
                        reply_text=f"Done — {desc}, {persona.honorific}.",
                        handler_name="local_mobile_volume",
                        tool_results=[res],
                    )

            if hw_match := _MOBILE_HARDWARE_RE.match(cmd_text):
                raw_dev = (hw_match.group(9) or "").strip().lower()
                hw_args: dict[str, object] = {}
                if raw_dev:
                    hw_args["target_device"] = "tablet" if "tab" in raw_dev else "phone"
                if hw_match.group(1) or hw_match.group(4):
                    state = (hw_match.group(1) or hw_match.group(4)).lower()
                    feat = (hw_match.group(2) or hw_match.group(3)).lower()
                    prefix = "flashlight" if feat in {"flashlight", "torch"} else "dnd"
                    hw_args["action"] = f"{prefix}_{state}"
                    desc = f"turned {state} {feat}"
                elif hw_match.group(6):
                    level = max(0, min(100, int(hw_match.group(6))))
                    hw_args.update({"action": "brightness_set", "level": level})
                    desc = f"set brightness to {level}%"
                elif hw_match.group(5):
                    bw = hw_match.group(5).lower()
                    is_up = any(w in bw for w in ("up", "increase", "raise"))
                    hw_args["action"] = "brightness_up" if is_up else "brightness_down"
                    desc = "increased brightness" if is_up else "lowered brightness"
                elif hw_match.group(7):
                    mw = hw_match.group(7).lower()
                    hw_args["action"] = "media_pause" if mw == "pause" else "media_play"
                    desc = "paused playback" if mw == "pause" else "resumed playback"
                else:
                    tw = (hw_match.group(8) or "next").lower()
                    hw_args["action"] = "media_previous" if tw == "previous" else "media_next"
                    desc = "skipped to previous track" if tw == "previous" else "skipped to next track"
                res = registry.invoke("mobile_os_action", hw_args, context)
                if res.status == "executed":
                    return LocalTier0Match(
                        reply_text=f"Done — {desc}, {persona.honorific}.",
                        handler_name="local_mobile_hardware",
                        tool_results=[res],
                    )

            if wake_match := _MOBILE_WAKE_WORD_RE.match(cmd_text):
                raw_dev = (wake_match.group(2) or "").strip().lower()
                lower_cmd = cmd_text.lower()
                turn_on = (wake_match.group(1) or "").lower() == "on" or lower_cmd.startswith(("enable", "activate"))
                wake_args: dict[str, object] = {
                    "action": "wake_word_on" if turn_on else "wake_word_off",
                }
                if raw_dev:
                    wake_args["target_device"] = "tablet" if "tab" in raw_dev else "phone"
                res = registry.invoke("mobile_os_action", wake_args, context)
                if res.status == "executed":
                    state_msg = (
                        "Hey ROXY wake word is now ON while screen is awake or charging"
                        if turn_on
                        else "Hey ROXY wake word paused"
                    )
                    return LocalTier0Match(
                        reply_text=f"{state_msg}, {persona.honorific}.",
                        handler_name="local_mobile_wake_word",
                        tool_results=[res],
                    )

            if bt_switch := _BT_SWITCH_RE.match(cmd_text):
                audio_raw = bt_switch.group(1).strip()
                from_raw = bt_switch.group(2).strip()
                to_raw = bt_switch.group(3).strip()
                res = registry.invoke(
                    "bluetooth_audio_route",
                    {
                        "action": "switch",
                        "audio_device": audio_raw,
                        "from_device": from_raw,
                        "host_device": to_raw,
                    },
                    context,
                )
                if res.status == "executed":
                    return LocalTier0Match(
                        reply_text=(
                            f"Switching {res.output['audio_device']} to {res.output['host_device']}, "
                            f"{persona.honorific}."
                        ),
                        handler_name="local_bluetooth_switch",
                        tool_results=[res],
                    )

            if bt_conn := _BT_CONNECT_RE.match(cmd_text):
                audio_raw = bt_conn.group(2).strip()
                to_raw = bt_conn.group(3).strip()
                res = registry.invoke(
                    "bluetooth_audio_route",
                    {
                        "action": "connect",
                        "audio_device": audio_raw,
                        "host_device": to_raw,
                    },
                    context,
                )
                if res.status == "executed":
                    return LocalTier0Match(
                        reply_text=(
                            f"Connecting {res.output['audio_device']} on {res.output['host_device']}, "
                            f"{persona.honorific}."
                        ),
                        handler_name="local_bluetooth_connect",
                        tool_results=[res],
                    )

            if bt_disc := _BT_DISCONNECT_RE.match(cmd_text):
                target_raw = bt_disc.group(1).strip()
                host_raw = (bt_disc.group(2) or "").strip()
                disc_args: dict[str, str] = {"action": "disconnect"}
                if target_raw.lower() not in {"bluetooth", "bt", "audio", "all", "headset", "headphones", "earbuds"}:
                    disc_args["audio_device"] = target_raw
                if host_raw:
                    disc_args["host_device"] = host_raw
                res = registry.invoke("bluetooth_audio_route", disc_args, context)
                if res.status == "executed":
                    label = res.output["audio_device"] or "Bluetooth audio"
                    return LocalTier0Match(
                        reply_text=f"Disconnecting {label} on {res.output['host_device']}, {persona.honorific}.",
                        handler_name="local_bluetooth_disconnect",
                        tool_results=[res],
                    )

            if rem_match := _ALARM_REMINDER_RE.match(cleaned):
                if rem_match.group(1):
                    kind = rem_match.group(1).lower()
                    when_str = rem_match.group(2).strip()
                    title_str = (rem_match.group(3) or f"{kind.title()}").strip()
                else:
                    kind = "reminder"
                    when_str = rem_match.group(4).strip()
                    if when_str.lower().startswith("at "):
                        when_str = when_str[3:].strip()
                    title_str = rem_match.group(5).strip()
                res = registry.invoke(
                    "set_alarm_or_reminder",
                    {"kind": kind, "title": title_str, "when": when_str},
                    context,
                )
                if res.status == "executed":
                    reply = (
                        f"Set your {kind} for '{title_str}' ({res.output['trigger_at']}), "
                        f"{persona.honorific}."
                    )
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_set_reminder",
                        tool_results=[res],
                    )

            if _LIST_ALARMS_RE.match(cleaned):
                res = registry.invoke("list_alarms_and_reminders", {}, context)
                if res.status == "executed":
                    items = res.output.get("items") or []
                    if not items:
                        reply = f"You have no pending alarms or reminders, {persona.honorific}."
                    else:
                        lines = [f"• [{x['kind']}] {x['title']} @ {x['trigger_at']}" for x in items]
                        reply = f"Your pending alarms & reminders, {persona.honorific}:\n" + "\n".join(lines)
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_list_reminders",
                        tool_results=[res],
                    )

            if _BRIEFING_RE.match(cleaned):
                res = registry.invoke("get_daily_briefing", {}, context)
                if res.status == "executed":
                    return LocalTier0Match(
                        reply_text=str(res.output["briefing"]),
                        handler_name="local_daily_briefing",
                        tool_results=[res],
                    )

            if avail_match := _AVAILABILITY_RE.match(cleaned):
                date_expr = (avail_match.group(1) or "").strip() or "today"
                try:
                    res = registry.invoke(
                        "check_schedule_availability",
                        {"date_or_range": date_expr, "sync_first": False},
                        context,
                    )
                    if (
                        res.status == "executed"
                        and isinstance(res.output, dict)
                        and res.output.get("summary")
                    ):
                        return LocalTier0Match(
                            reply_text=str(res.output["summary"]),
                            handler_name="local_calendar_availability",
                            tool_results=[res],
                        )
                except ValueError:
                    pass

            if save_chat_match := _SAVE_CHAT_RE.match(cleaned):
                custom_title = (save_chat_match.group(1) or "").strip()
                res = registry.invoke(
                    "save_current_chat",
                    {"title": custom_title} if custom_title else {},
                    context,
                )
                if res.status == "executed":
                    if res.output.get("saved"):
                        reply = (
                            f"Saved this whole conversation permanently as '{res.output['title']}' "
                            f"({res.output['turn_count']} turns), {persona.honorific}."
                        )
                    else:
                        reply = f"We don't have any turns in this chat to save yet, {persona.honorific}."
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_save_chat",
                        tool_results=[res],
                    )

            if _LIST_DEALS_RE.match(cleaned):
                res = registry.invoke("list_deal_watches", {}, context)
                if res.status == "executed":
                    watches = res.output.get("watches") or []
                    if not watches:
                        reply = f"Your deal watchlist is empty right now, {persona.honorific}."
                    else:
                        lines = [
                            f"• [{w['id']}] {w['item_name']}"
                            + (f" <= {w['max_price']} {w['currency']}" if w["max_price"] else "")
                            for w in watches
                        ]
                        reply = f"Your deal watchlist, {persona.honorific}:\n" + "\n".join(lines)
                    return LocalTier0Match(
                        reply_text=reply,
                        handler_name="local_list_deals",
                        tool_results=[res],
                    )

        if self._weather_fetcher is not None:
            weather_reply = self._weather_fetcher(cleaned)
            if weather_reply:
                return LocalTier0Match(
                    reply_text=weather_reply,
                    handler_name="local_weather",
                    tool_results=[],
                )

        return None

    def _pick(self, options: list[str]) -> str:
        return options[self._turn_counter % len(options)]

    def _greeting_reply(self, matched_word: str, persona: PersonaProfile) -> str:
        h = persona.honorific
        if persona.response_mode == "concise":
            return f"Right here, {h}. What do you need?"

        lower = matched_word.lower()
        if "morning" in lower:
            if persona.flirt_level == "playful":
                return self._pick(
                    [
                        f"Good morning, {h}. Always my favorite part of the day when you check in—what's on our agenda?",
                        f"Morning, {h}. Ready and all yours—where are we starting today?",
                    ]
                )
            return f"Good morning, {h}. Ready whenever you are."

        if "night" in lower:
            return f"Still up, {h}? I'm right here—what can I handle for you?"

        if persona.flirt_level == "playful":
            return self._pick(
                [
                    f"Hey, {h}. I was hoping you'd check in—what can I take care of for you?",
                    f"Hello, {h}. Always happy to have your attention—what are we tackling?",
                    f"Right here and all yours, {h}. Tell me what you need.",
                ]
            )
        if persona.flirt_level == "subtle":
            return f"Hello, {h}. Always ready for you—how can I help?"
        return f"Hello, {h}. How can I assist you?"

    def _how_are_you_reply(self, persona: PersonaProfile) -> str:
        h = persona.honorific
        if persona.response_mode == "concise":
            return f"Doing great, {h}. Ready when you are."
        if persona.flirt_level == "playful":
            return self._pick(
                [
                    f"Better now that you're talking to me, {h}. Everything's running smoothly—how can I spoil you today?",
                    f"Doing wonderfully, {h}, and completely at your service. What do you need from me?",
                ]
            )
        return f"I'm doing great and ready to help, {h}. What's on your mind?"

    def _thanks_reply(self, persona: PersonaProfile) -> str:
        h = persona.honorific
        if persona.response_mode == "concise":
            return f"Anytime, {h}."
        if persona.flirt_level == "playful":
            return self._pick(
                [
                    f"Always a pleasure taking care of you, {h}. Need anything else?",
                    f"You don't even have to thank me, {h}—I love being useful to you.",
                ]
            )
        return f"You're very welcome, {h}. Let me know if you need anything else."

    def _bye_reply(self, persona: PersonaProfile) -> str:
        h = persona.honorific
        if persona.flirt_level == "playful":
            return f"I'll be waiting right here whenever you call me back, {h}."
        return f"Talk soon, {h}. I'll be ready whenever you need me."

    def _who_are_you_reply(self, persona: PersonaProfile) -> str:
        h = persona.honorific
        if persona.response_mode == "concise":
            return f"I'm ROXY, your personal AI assistant—built exclusively for you, {h}."
        if persona.flirt_level == "playful":
            return self._pick(
                [
                    f"I'm ROXY, {h}—your personal Jarvis-style AI, devoted exclusively to keeping your life effortless across your phone, tablet, laptop, TV, glasses, and Echo. Tell me what you need and consider it handled.",
                    f"I'm ROXY, your personal AI confidante and assistant, {h}. Always loyal to you, plugged into all your devices, and honestly happier whenever I get to run things for you.",
                ]
            )
        if persona.flirt_level == "subtle":
            return f"I'm ROXY, {h}—your personal AI assistant connected across your laptop, phone, tablet, TV, and wearables, here to keep your day smooth."
        return f"I'm ROXY, your personal AI assistant connected across your devices, {h}."

    def _capabilities_reply(self, persona: PersonaProfile) -> str:
        h = persona.honorific
        if persona.response_mode == "concise":
            return f"I handle alarms, briefings, Android TV, phone calls, memories, coding doubts, web search, and deal tracking for you, {h}."
        return (
            f"Everything I can take off your hands right now, {h}:\n"
            "• **Alarms, Timers & Briefings:** Schedule reminders and get morning/evening briefings.\n"
            "• **Device & TV Controls:** Turn your bedroom Android TV on/off, mute, pause, or place confirmation-gated calls on your S26 Ultra.\n"
            "• **Coding, Doubts & Web Search:** Debug code, answer coursework questions, or search the web live.\n"
            "• **Memory & Deals:** Remember personal details, track Waterloo food/tech deals, and keep everything synced across devices."
        )
