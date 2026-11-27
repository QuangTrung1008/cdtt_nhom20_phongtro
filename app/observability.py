"""Observability tối giản nhưng đầy đủ: trace -> span (node/tool/llm/guardrail).

- Mỗi request /api/chat sinh một trace, gồm nhiều span có thời gian, input, output, lỗi, token.
- Trace được ghi ra logs/traces.jsonl (mỗi dòng một trace) và trả về UI để hiển thị.
- /api/metrics tổng hợp: độ trễ p50/p95, số lần gọi tool, số lần guardrail chặn, token LLM, fallback.
Định dạng span tương tự OpenTelemetry nên có thể đẩy sang Langfuse/LangSmith sau này.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from collections import Counter, deque
from contextlib import contextmanager
from typing import Any

from .config import settings

_MAX_FIELD = 1500


def _truncate(value: Any) -> Any:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except TypeError:
        text = str(value)
    return value if len(text) <= _MAX_FIELD else text[:_MAX_FIELD] + "…(cắt bớt)"


class Span:
    def __init__(self, name: str, kind: str, input: Any = None) -> None:
        self.name, self.kind = name, kind
        self.input = _truncate(input)
        self.output: Any = None
        self.status = "ok"
        self.error: str | None = None
        self.attrs: dict = {}
        self.start = time.perf_counter()
        self.duration_ms = 0.0

    def set_output(self, output: Any) -> None:
        self.output = _truncate(output)

    def to_dict(self, t0: float) -> dict:
        return {
            "name": self.name, "kind": self.kind, "status": self.status, "error": self.error,
            "start_ms": round((self.start - t0) * 1000, 1), "duration_ms": round(self.duration_ms, 1),
            "input": self.input, "output": self.output, "attrs": self.attrs,
        }


class Trace:
    def __init__(self, session_id: str, user_message: str) -> None:
        self.trace_id = uuid.uuid4().hex[:12]
        self.session_id = session_id
        self.user_message = user_message
        self.t0 = time.perf_counter()
        self.started_at = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.spans: list[Span] = []
        self.tags: dict = {}

    @contextmanager
    def span(self, name: str, kind: str = "node", input: Any = None):
        sp = Span(name, kind, input)
        self.spans.append(sp)
        try:
            yield sp
        except Exception as exc:  # ghi lỗi rồi ném tiếp để tầng trên xử lý
            sp.status, sp.error = "error", f"{type(exc).__name__}: {exc}"
            raise
        finally:
            sp.duration_ms = (time.perf_counter() - sp.start) * 1000

    def to_dict(self) -> dict:
        return {
            "trace_id": self.trace_id, "session_id": self.session_id, "started_at": self.started_at,
            "user_message": self.user_message, "total_ms": round((time.perf_counter() - self.t0) * 1000, 1),
            "tags": self.tags, "spans": [s.to_dict(self.t0) for s in self.spans],
        }


class TraceStore:
    def __init__(self, maxlen: int = 500) -> None:
        self.recent: deque[dict] = deque(maxlen=maxlen)
        self.lock = threading.Lock()

    def save(self, trace: Trace) -> dict:
        data = trace.to_dict()
        with self.lock:
            self.recent.append(data)
            try:
                settings.trace_file.parent.mkdir(parents=True, exist_ok=True)
                with settings.trace_file.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(data, ensure_ascii=False, default=str) + "\n")
            except OSError:
                pass  # không để lỗi ghi log làm hỏng request
        return data

    def metrics(self) -> dict:
        traces = list(self.recent)
        if not traces:
            return {"requests": 0}
        lat = sorted(t["total_ms"] for t in traces)
        tools = Counter(s["name"] for t in traces for s in t["spans"] if s["kind"] == "tool")
        guard = Counter(s["name"] for t in traces for s in t["spans"]
                        if s["kind"] == "guardrail" and s["attrs"].get("triggered"))
        llm_spans = [s for t in traces for s in t["spans"] if s["kind"] == "llm"]
        return {
            "requests": len(traces),
            "latency_ms": {"p50": lat[len(lat) // 2], "p95": lat[min(len(lat) - 1, int(len(lat) * 0.95))], "max": lat[-1]},
            "tool_calls": dict(tools),
            "guardrail_triggers": dict(guard),
            "llm_calls": len(llm_spans),
            "llm_errors": sum(s["status"] == "error" for s in llm_spans),
            "llm_tokens": sum(s["attrs"].get("total_tokens", 0) or 0 for s in llm_spans),
            "fallbacks": sum(bool(t["tags"].get("fallback")) for t in traces),
            "modes": dict(Counter(t["tags"].get("mode", "?") for t in traces)),
        }


trace_store = TraceStore()
