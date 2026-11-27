"""Cấu hình đọc từ biến môi trường (.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # python-dotenv là tuỳ chọn
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"
LOG_DIR = ROOT_DIR / "logs"
STATIC_DIR = ROOT_DIR / "static"


@dataclass(frozen=True)
class Settings:
    # Bất kỳ nhà cung cấp nào có API tương thích OpenAI: OpenAI, Gemini, Groq, Ollama...
    llm_base_url: str | None = os.getenv("LLM_BASE_URL") or None
    llm_api_key: str | None = os.getenv("LLM_API_KEY") or None
    llm_model: str = os.getenv("LLM_MODEL", "gpt-4o-mini")
    llm_timeout_s: float = float(os.getenv("LLM_TIMEOUT_S", "30"))
    # auto: dùng LLM nếu có cấu hình, lỗi thì tự lùi về quy tắc. rule: luôn dùng quy tắc.
    agent_mode: str = os.getenv("AGENT_MODE", "auto").lower()
    max_tool_steps: int = int(os.getenv("MAX_TOOL_STEPS", "5"))
    max_input_chars: int = int(os.getenv("MAX_INPUT_CHARS", "1000"))
    # Số phòng mỗi trang kết quả trên giao diện (LLM vẫn chỉ nhận vài phòng đầu)
    results_page_size: int = int(os.getenv("RESULTS_PAGE_SIZE", "6"))
    trace_file: Path = LOG_DIR / "traces.jsonl"

    @property
    def llm_configured(self) -> bool:
        if self.agent_mode == "rule":
            return False
        # Ollama chạy local không cần API key
        return bool(self.llm_api_key or (self.llm_base_url and "localhost" in self.llm_base_url))


settings = Settings()
