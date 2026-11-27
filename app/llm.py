"""LLM client dùng chuẩn API tương thích OpenAI.

Một client dùng được cho nhiều nhà cung cấp, chỉ cần đổi LLM_BASE_URL và LLM_MODEL:
OpenAI, Google Gemini (endpoint OpenAI-compatible), Groq, OpenRouter, Ollama chạy local...
"""
from __future__ import annotations

import json
import re
from typing import Any

from .config import settings
from .observability import Trace


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self) -> None:
        self.model = settings.llm_model
        self._client = None
        if settings.llm_configured:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=settings.llm_api_key or "ollama",
                base_url=settings.llm_base_url,
                timeout=settings.llm_timeout_s,
                max_retries=1,
            )

    @property
    def enabled(self) -> bool:
        return self._client is not None

    def chat(self, messages: list[dict], trace: Trace, name: str, tools: list[dict] | None = None,
             temperature: float = 0.2) -> Any:
        if not self.enabled:
            raise LLMError("LLM chưa được cấu hình")
        with trace.span(name, "llm", {"model": self.model, "n_messages": len(messages),
                                      "last": messages[-1].get("content") if messages else None}) as sp:
            kwargs: dict = {"model": self.model, "messages": messages, "temperature": temperature}
            if tools:
                kwargs["tools"] = tools
                kwargs["tool_choice"] = "auto"
            try:
                resp = self._client.chat.completions.create(**kwargs)
            except Exception as exc:  # lỗi mạng, hết quota, sai model...
                raise LLMError(str(exc)) from exc
            msg = resp.choices[0].message
            usage = getattr(resp, "usage", None)
            sp.attrs.update({
                "model": self.model,
                "finish_reason": resp.choices[0].finish_reason,
                "prompt_tokens": getattr(usage, "prompt_tokens", None),
                "completion_tokens": getattr(usage, "completion_tokens", None),
                "total_tokens": getattr(usage, "total_tokens", None),
                "tool_calls": [tc.function.name for tc in (msg.tool_calls or [])],
            })
            sp.set_output(msg.content)
            return msg

    def json_call(self, messages: list[dict], trace: Trace, name: str) -> dict:
        msg = self.chat(messages, trace, name, temperature=0)
        return parse_json(msg.content or "")


def parse_json(text: str) -> dict:
    """Lấy object JSON đầu tiên trong câu trả lời (chịu được ```json ... ``` và lời dẫn thừa)."""
    text = re.sub(r"```(?:json)?", "", text).strip()
    start = text.find("{")
    if start < 0:
        raise LLMError("LLM không trả về JSON")
    depth = 0
    for i, ch in enumerate(text[start:], start):
        depth += ch == "{"
        depth -= ch == "}"
        if depth == 0:
            return json.loads(text[start:i + 1])
    raise LLMError("JSON không đầy đủ")
