"""Tool registry and Two-Tier (Auto vs. Confirm) safety gate for ROXY."""

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ActionTier(StrEnum):
    """Safety execution tier for ROXY tools."""

    TIER_1_AUTO = "tier_1_auto"
    TIER_2_CONFIRM = "tier_2_confirm"


@dataclass
class ToolContext:
    """Mutable runtime state accessible to built-in tools."""

    honorific: str = "Sir"
    device_type: str = "laptop"
    device_id: str | None = None
    room: str | None = None
    session_id: str = "global"
    fast_model: str = ""
    reasoning_model: str = ""
    flirt_level: str = "playful"
    response_mode: str = "conversational"
    memory: Any = None
    retention: Any = None
    personal: Any = None
    tasks: Any = None
    calendar_hub: Any = None
    web_search: Any = None
    deal_hunter: Any = None
    sent_messages: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class ToolDefinition:
    """Describes a callable tool and its safety tier."""

    name: str
    description: str
    parameters_schema: dict[str, Any]
    tier: ActionTier
    handler: Callable[[dict[str, Any], ToolContext], dict[str, Any]]
    confirmation_template: str | None = None

    def format_confirmation(self, args: dict[str, Any]) -> str:
        """Render a human-readable confirmation prompt for Tier 2 actions."""
        if self.confirmation_template:
            try:
                return self.confirmation_template.format(**args)
            except KeyError:
                pass
        return f"Execute sensitive action `{self.name}` with arguments {args}"


@dataclass(frozen=True)
class PendingConfirmation:
    """A Tier 2 tool invocation awaiting explicit user approval."""

    confirmation_id: str
    tool_name: str
    arguments: dict[str, Any]
    summary: str


@dataclass(frozen=True)
class ToolExecutionResult:
    """Outcome of executing or gating a tool call."""

    tool_name: str
    status: str  # "executed" | "pending_confirmation" | "rejected" | "error"
    output: dict[str, Any]
    pending_confirmation: PendingConfirmation | None = None


class ToolRegistry:
    """Holds registered tools and enforces Tier 1 / Tier 2 execution policy."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def list_tools(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def to_gemini_declarations(self) -> list[dict[str, Any]]:
        """Return JSON-schema function declarations compatible with Gemini tools."""
        return [
            {
                "name": tool.name,
                "description": f"[{tool.tier.value}] {tool.description}",
                "parameters": tool.parameters_schema,
            }
            for tool in self._tools.values()
        ]

    def invoke(
        self,
        name: str,
        arguments: dict[str, Any],
        context: ToolContext,
        *,
        confirmed: bool = False,
        confirmation_id: str | None = None,
    ) -> ToolExecutionResult:
        """Run a Tier 1 tool immediately, or gate a Tier 2 tool unless confirmed."""
        tool = self._tools.get(name)
        if tool is None:
            return ToolExecutionResult(
                tool_name=name,
                status="error",
                output={"error": f"Unknown tool '{name}'"},
            )

        if tool.tier == ActionTier.TIER_2_CONFIRM and not confirmed:
            pending = PendingConfirmation(
                confirmation_id=confirmation_id or "confirm-1",
                tool_name=tool.name,
                arguments=dict(arguments),
                summary=tool.format_confirmation(arguments),
            )
            return ToolExecutionResult(
                tool_name=tool.name,
                status="pending_confirmation",
                output={
                    "requires_confirmation": True,
                    "confirmation_id": pending.confirmation_id,
                    "summary": pending.summary,
                },
                pending_confirmation=pending,
            )

        try:
            result = tool.handler(arguments, context)
            return ToolExecutionResult(
                tool_name=tool.name,
                status="executed",
                output=result,
            )
        except Exception as exc:  # noqa: BLE001
            return ToolExecutionResult(
                tool_name=tool.name,
                status="error",
                output={"error": str(exc)},
            )
