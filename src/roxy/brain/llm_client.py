"""Google AI Studio (Gemini) client wrapper and LLM protocol."""

import base64
import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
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
class MediaAttachment:
    """Inline multimodal media attachment (e.g., Ray-Ban Meta camera frame)."""

    data_b64: str
    mime_type: str = "image/jpeg"


@dataclass(frozen=True)
class ConversationMessage:
    """Normalized turn in ROXY's conversation history."""

    role: str  # "user" | "model"
    text: str
    attachments: tuple[MediaAttachment, ...] = ()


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


def _build_thinking_config(
    model_name: str, thinking_level: str | None
) -> types.ThinkingConfig | None:
    """Build Gemini `ThinkingConfig` for fast/minimal vs automatic thinking tiers."""
    if not thinking_level:
        return None
    normalized = thinking_level.strip().upper()
    if not normalized or normalized == "AUTO":
        return None
    if "2.5" in (model_name or "").lower():
        budget_map = {"MINIMAL": 0, "LOW": 512, "MEDIUM": 2048, "HIGH": 8192}
        return types.ThinkingConfig(thinking_budget=budget_map.get(normalized, 0))
    try:
        return types.ThinkingConfig(thinking_level=types.ThinkingLevel(normalized))
    except ValueError:
        return None


class GeminiLLMClient:
    """Wrapper around the official `google-genai` SDK for Google AI Studio."""

    def __init__(self, api_key: str) -> None:
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=12_000,
                retry_options=types.HttpRetryOptions(
                    attempts=2,
                    initial_delay=0.3,
                    max_delay=1.2,
                ),
            ),
        )

    def generate(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list[ConversationMessage],
        temperature: float,
        tool_declarations: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
        thinking_level: str | None = None,
    ) -> LLMResponse:
        contents: list[types.Content] = []
        for msg in messages:
            parts: list[types.Part] = [types.Part.from_text(text=msg.text)]
            for att in msg.attachments:
                raw_bytes = base64.b64decode(att.data_b64, validate=True)
                parts.append(types.Part.from_bytes(data=raw_bytes, mime_type=att.mime_type))
            contents.append(types.Content(role=msg.role, parts=parts))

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
            thinking_config=_build_thinking_config(model_name, thinking_level),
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


class OpenAICompatibleLLMClient:
    """Optional free/open-weight cloud client (Groq, OpenRouter, Together, vLLM, etc.)."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        default_model: str,
        timeout_seconds: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.default_model = default_model
        self.timeout_seconds = timeout_seconds
        self._transport = transport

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
        chat_messages: list[dict[str, str]] = [
            {"role": "system", "content": system_instruction}
        ]
        for msg in messages:
            role = "assistant" if msg.role == "model" else "user"
            chat_messages.append({"role": role, "content": msg.text})

        payload: dict[str, Any] = {
            "model": self.default_model or model_name,
            "messages": chat_messages,
            "temperature": temperature,
        }
        if max_output_tokens is not None:
            payload["max_tokens"] = max_output_tokens
        if tool_declarations:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": decl["name"],
                        "description": decl["description"],
                        "parameters": decl["parameters"],
                    },
                }
                for decl in tool_declarations
            ]

        started = time.perf_counter()
        with httpx.Client(timeout=self.timeout_seconds, transport=self._transport) as client:
            resp = client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        latency_ms = (time.perf_counter() - started) * 1000.0

        choices = data.get("choices") or []
        message = choices[0].get("message", {}) if choices else {}
        text = str(message.get("content") or "").strip()

        tool_calls: list[ToolCallSpec] = []
        for tc in message.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                parsed_args = {}
            tool_calls.append(ToolCallSpec(name=str(fn.get("name", "")), arguments=parsed_args))

        usage_raw = data.get("usage") or {}
        usage = TokenUsage(
            input_tokens=int(usage_raw.get("prompt_tokens") or 0),
            output_tokens=int(usage_raw.get("completion_tokens") or 0),
            total_tokens=int(usage_raw.get("total_tokens") or 0),
        )
        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            model_name=str(data.get("model") or self.default_model),
            latency_ms=round(latency_ms, 1),
            usage=usage,
        )


class FallbackLLMClient:
    """Combines primary Gemini and optional free/open-weight cloud fallback."""

    def __init__(
        self,
        primary: LLMClientProtocol,
        secondary: LLMClientProtocol,
        *,
        prefer_secondary_models: set[str] | None = None,
    ) -> None:
        self.primary = primary
        self.secondary = secondary
        self.prefer_secondary_models = prefer_secondary_models or set()

    def generate(
        self,
        *,
        model_name: str,
        system_instruction: str,
        messages: list[ConversationMessage],
        temperature: float,
        tool_declarations: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
        thinking_level: str | None = None,
    ) -> LLMResponse:
        first, second = (
            (self.secondary, self.primary)
            if model_name in self.prefer_secondary_models
            else (self.primary, self.secondary)
        )

        def _invoke(client: LLMClientProtocol) -> LLMResponse:
            kwargs: dict[str, Any] = {
                "model_name": model_name,
                "system_instruction": system_instruction,
                "messages": messages,
                "temperature": temperature,
                "tool_declarations": tool_declarations,
                "max_output_tokens": max_output_tokens,
            }
            if thinking_level is not None:
                kwargs["thinking_level"] = thinking_level
            try:
                return client.generate(**kwargs)
            except TypeError:
                kwargs.pop("thinking_level", None)
                return client.generate(**kwargs)

        try:
            return _invoke(first)
        except Exception:  # noqa: BLE001
            return _invoke(second)
