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
_RECALL_RE = re.compile(
    r"^\s*(?:what\s+do\s+you\s+remember(?:\s+about\s+(.+?))?|(?:list|show)\s+(?:my\s+)?memories)\s*[?!.]*\s*$",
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

    def __init__(self) -> None:
        self._turn_counter = 0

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
