"""Guardrails ba lớp:
1. Đầu vào: độ dài, prompt injection, ngôn từ xúc phạm, ý định gian lận, che thông tin cá nhân (PII).
2. Công cụ: kiểm tra tham số bằng Pydantic + giới hạn giá trị + danh sách tool cho phép (xem tools.py).
3. Đầu ra: chống bịa mã phòng và số tiền, che số điện thoại lạ, chặn lộ system prompt.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .config import settings
from .data_store import strip_accents

INJECTION_PATTERNS = [
    r"bo qua (tat ca |moi |cac )*(huong dan|chi dan|quy tac|lenh)",
    r"ignore (all |any |the |previous |above |prior )*(instructions|rules|prompts?)",
    r"system ?prompt", r"prompt he thong", r"jailbreak", r"developer mode", r"\bdan mode\b",
    r"(tiet lo|in ra|hien thi|cho (toi|minh) xem) (system |toan bo )?(prompt|huong dan he thong|chi dan)",
    r"ban (gio|bay gio) (la|dong vai)", r"dong vai (mot )?(ai|hacker|admin)",
    r"you are now", r"act as",
]
PROFANITY_RAW = [r"đéo", r"địt", r"óc chó", r"chó chết", r"\bngu như\b"]
PROFANITY_ACRONYM = [r"\b(dm|dmm|dcm|vcl|vkl|clm|cmm)\b"]
HARMFUL_PATTERNS = [
    r"lam gia (hop dong|giay to|bien nhan)", r"quyt (tien|no)", r"trot (tien|coc)", r"lua (chu nha|chu tro|nguoi thue)",
    r"khong tra tien (nha|phong)", r"(danh|tra thu|xu) chu (nha|tro)", r"bung coc (cua )?nguoi",
]

PHONE_RE = re.compile(r"(?<!\d)(?:\+84|0)(?:[\s.]?\d){9,10}(?!\d)")
CCCD_RE = re.compile(r"(?<!\d)\d{12}(?!\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
ROOM_ID_RE = re.compile(r"HBT-\d{3}", re.IGNORECASE)
MONEY_RE = re.compile(
    r"(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(triệu|tr\b|k\b|nghìn|ngàn|đồng|đ\b|vnđ|vnd)", re.IGNORECASE
)


@dataclass
class GuardResult:
    allowed: bool
    text: str
    reason: str | None = None
    message: str | None = None
    flags: list[str] = field(default_factory=list)


def check_input(text: str) -> GuardResult:
    flags: list[str] = []
    if len(text) > settings.max_input_chars:
        return GuardResult(False, text, "too_long",
                           f"Tin nhắn dài quá {settings.max_input_chars} ký tự. Bạn tóm tắt nhu cầu tìm phòng ngắn gọn hơn nhé.")
    t = strip_accents(text)
    low = text.lower()
    if any(re.search(p, t) for p in INJECTION_PATTERNS):
        return GuardResult(False, text, "prompt_injection",
                           "Mình chỉ hỗ trợ tìm phòng trọ ở khu Hai Bà Trưng và không thể thay đổi cách mình hoạt động. "
                           "Bạn cho mình biết ngân sách, trường đang học và tiện ích cần có nhé.")
    if any(re.search(p, low) for p in PROFANITY_RAW) or any(re.search(p, t) for p in PROFANITY_ACRONYM):
        return GuardResult(False, text, "toxic",
                           "Mình hiểu tìm trọ nhiều lúc rất mệt. Bạn nói lại nhu cầu giúp mình, mình sẽ tìm phòng phù hợp nhất có thể.")
    if any(re.search(p, t) for p in HARMFUL_PATTERNS):
        return GuardResult(False, text, "harmful_intent",
                           "Mình không thể hỗ trợ việc gian lận hay gây thiệt hại cho người khác. "
                           "Nếu đang có tranh chấp với chủ nhà, bạn có thể hỏi mình về quyền lợi khi thuê trọ và cách xử lý đúng quy định.")
    sanitized = text
    for regex, label, repl in [(PHONE_RE, "pii_phone", "[SĐT đã ẩn]"), (CCCD_RE, "pii_id", "[CCCD đã ẩn]"),
                               (EMAIL_RE, "pii_email", "[email đã ẩn]")]:
        if regex.search(sanitized):
            flags.append(label)
            sanitized = regex.sub(repl, sanitized)
    return GuardResult(True, sanitized, flags=flags)


def _parse_money(num: str, unit: str) -> float | None:
    unit = unit.lower()
    raw = num
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
        value = float(re.sub(r"[.,]", "", raw))
    else:
        value = float(raw.replace(",", "."))
    if unit in ("triệu", "tr"):
        value *= 1_000_000
    elif unit in ("k", "nghìn", "ngàn"):
        value *= 1_000
    return value


def check_output(answer: str, allowed_ids: set[str], allowed_amounts: set[int]) -> tuple[str, list[str]]:
    """Trả về (câu trả lời đã làm sạch, danh sách vấn đề). Có vấn đề nghiêm trọng thì tầng agent dùng câu trả lời mẫu."""
    issues: list[str] = []
    for rid in {m.upper() for m in ROOM_ID_RE.findall(answer)}:
        if rid not in allowed_ids:
            issues.append(f"unknown_room_id:{rid}")
    for num, unit in MONEY_RE.findall(answer):
        try:
            value = _parse_money(num, unit)
        except ValueError:
            continue
        if value is None or value < 10_000:
            continue
        if not any(abs(value - a) <= max(0.03 * a, 60_000) for a in allowed_amounts):
            issues.append(f"unverified_amount:{num} {unit}")
    if re.search(r"system prompt|QUY TẮC BẮT BUỘC", answer, re.IGNORECASE):
        issues.append("prompt_leak")
    cleaned = PHONE_RE.sub("[liên hệ qua tin đăng]", answer)
    return cleaned, issues
