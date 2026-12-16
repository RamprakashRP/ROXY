"""Google AI Studio (Gemini) client wrapper and LLM protocol."""

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from google import genai
from google.genai import types


@dataclass(frozen=True)
class ToolCallSpec:
    """Normalized function/tool call returned by an LLM."""

    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class TokenUsage:
    """Token accounting metadata for a single generation call."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


@dataclass(frozen=True)
class LLMResponse:
    """Normalized response from a single LLM generation call."""

    text: str
    tool_calls: list[ToolCallSpec] = field(default_factory=list)
    model_name: str = ""
    latency_ms: float = 0.0
    usage: TokenUsage = field(default_factory=TokenUsage)


@dataclass(frozen=True)
class ConversationMessage:
    """Normalized turn in ROXY's conversation history."""

    role: str  # "user" | "model"
    text: str


class LLMClientProtocol(Protocol):
    """Protocol implemented by live Gemini and offline test clients."""

    def generate(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list[ConversationMessage],
        temperature: float,
        tool_declarations: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        ...


class GeminiLLMClient:
    """Wrapper around the official `google-genai` SDK for Google AI Studio."""

    def __init__(self, api_key: str) -> None:
        self._client = genai.Client(api_key=api_key)

    def generate(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list[ConversationMessage],
        temperature: float,
        tool_declarations: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        contents = [
            types.Content(
                role=msg.role,
                parts=[types.Part.from_text(text=msg.text)],
            )
            for msg in messages
        ]

        tools = None
        if tool_declarations:
            declarations = [
                types.FunctionDeclaration(
                    name=decl["name"],
                    description=decl["description"],
                    parameters_json_schema=decl["parameters"],
                )
                for decl in tool_declarations
            ]
            tools = [types.Tool(function_declarations=declarations)]

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
            tools=tools,
            max_output_tokens=max_output_tokens,
        )

        started = time.perf_counter()
        response = self._client.models.generate_content(
            model=model_name,
            contents=contents,
            config=config,
        )
        latency_ms = (time.perf_counter() - started) * 1000.0

        tool_calls: list[ToolCallSpec] = []
        if response.function_calls:
            for fc in response.function_calls:
                tool_calls.append(
                    ToolCallSpec(
                        name=fc.name or "",
                        arguments=dict(fc.args or {}),
                    )
                )

        usage_meta = getattr(response, "usage_metadata", None)
        usage = TokenUsage(
            input_tokens=getattr(usage_meta, "prompt_token_count", 0) or 0,
            output_tokens=getattr(usage_meta, "candidates_token_count", 0) or 0,
            total_tokens=getattr(usage_meta, "total_token_count", 0) or 0,
        )

        text_chunks: list[str] = []
        candidates = getattr(response, "candidates", None) or []
        if candidates and getattr(candidates[0], "content", None):
            for part in getattr(candidates[0].content, "parts", None) or []:
                part_text = getattr(part, "text", None)
                if part_text:
                    text_chunks.append(part_text)
        text = "".join(text_chunks)

        return LLMResponse(
            text=text.strip(),
            tool_calls=tool_calls,
            model_name=model_name,
            latency_ms=round(latency_ms, 1),
            usage=usage,
        )
