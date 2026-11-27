"""Bộ phân tích tiếng Việt dựa trên quy tắc.

Vai trò:
1. Chế độ không cần API key (AGENT_MODE=rule) để demo/eval offline.
2. Phương án dự phòng khi LLM lỗi, hết quota, hoặc trả JSON hỏng.
"""
from __future__ import annotations

import re

from .data_store import DataStore, strip_accents

AMENITY_SYNONYMS: dict[str, list[str]] = {
    "dieu_hoa": ["dieu hoa", "may lanh"],
    "nong_lanh": ["nong lanh", "nuoc nong"],
    "wc_rieng": ["wc rieng", "ve sinh rieng", "vs rieng", "toilet rieng", "khep kin"],
    "gac_xep": ["gac xep", "gac lung", "co gac"],
    "ban_cong": ["ban cong"],
    "bep": ["bep", "nau an", "nau com"],
    "may_giat": ["may giat"],
    "thang_may": ["thang may"],
    "cho_de_xe": ["de xe", "gui xe", "cho xe"],
    "wifi": ["wifi", "wi-fi", "internet", "mang"],
    "cua_so": ["cua so"],
    "noi_that": ["noi that", "full do", "day du do", "co san do"],
}

OTHER_AREAS = {
    "cau giay": "Cầu Giấy", "dong da": "Đống Đa", "thanh xuan": "Thanh Xuân", "ha dong": "Hà Đông",
    "nam tu liem": "Nam Từ Liêm", "bac tu liem": "Bắc Từ Liêm", "hoang mai": "Hoàng Mai", "long bien": "Long Biên",
    "tay ho": "Tây Hồ", "ba dinh": "Ba Đình", "hoan kiem": "Hoàn Kiếm", "gia lam": "Gia Lâm", "my dinh": "Mỹ Đình",
    "xuan thuy": "Xuân Thủy", "ho chi minh": "TP Hồ Chí Minh", "tp hcm": "TP Hồ Chí Minh", "hcm": "TP Hồ Chí Minh",
    "sai gon": "Sài Gòn", "da nang": "Đà Nẵng", "hai phong": "Hải Phòng", "can tho": "Cần Thơ", "thu duc": "Thủ Đức",
}

SOFT_MARKERS = ["thi tot", "cang tot", "uu tien co", "neu duoc", "neu co thi", "khong bat buoc", "co cung duoc", "co thi hay"]
REMOVE_MARKERS = ["khong can", "bo yeu cau", "bo tieu chi", "bo dieu kien", "khong quan trong"]
KNOWLEDGE_KEYWORDS = [
    "kinh nghiem", "luu y", "lua dao", "hop dong", "dat coc", "tien coc", "tam tru", "checklist",
    "can hoi", "nen hoi", "kiem tra gi", "gia dien", "tien dien", "dien nuoc tinh", "quy dinh",
    "can chuan bi", "meo hay", "bi lua", "o ghep the nao", "de tranh", "tranh bi", "dau hieu",
    "kiem tra nhung gi", "nhung gi", "chia tien", "chia chi phi", "co phai", "phuong gi", "bay gio la", "hop ly", "co nen",
]
INFO_QUESTION = r"(\?\s*$|nhu the nao|the nao|la gi|phuong gi|nhung gi|co phai|bao nhieu la|co nen|(thi|lam|ra) sao)"
SEARCH_VERBS = r"\b(tim|kiem phong|thue phong|can phong|goi y|co phong)\b"
SEARCH_KEYWORDS = ["tim", "phong", "tro", "thue", "goi y", "co cho nao", "o dau", "can o"]

# Tín hiệu cho biết tin nhắn liên quan tới thuê trọ (viết chữ thường, không dấu).
# Tránh từ quá chung: "gia" (giá vàng), "dien" (điện thoại), "nuoc" (nước Pháp), "truong" (trường hợp).
DOMAIN_KEYWORDS = [
    "phong", "tro", "thue", "chu nha", "chu tro", "coc", "hop dong", "tam tru", "o ghep", "ban cung phong",
    "tien nha", "tien phong", "gia phong", "gia thue", "tien dien", "gia dien", "so dien", "cong to",
    "tien nuoc", "dien nuoc", "khu vuc", "phuong", "ngo", "hai ba trung", "an ninh", "pccc", "chua chay",
    "phong chay", "lua dao", "ky tuc", "chung cu mini", "ccmn", "don phong", "chuyen nha", "noi o", "cho o",
]
# Chủ đề lạc đề thường gặp -> tên hiển thị trong câu từ chối
OFF_TOPICS = {
    r"thoi tiet|du bao|troi (mua|nang|lanh)|nhiet do": "thời tiết",
    r"bong da|da bong|\bda voi\b|world cup|ngoai hang|cau thu|tran dau|\bmu\b|chelsea|real madrid|barca|ty so": "bóng đá, thể thao",
    r"\bphim\b|xem gi|netflix": "phim ảnh",
    r"\bgame\b|choi gi|lien quan mobile|lien minh": "game",
    r"cach nau|cong thuc nau|mon an ngon": "nấu ăn",
    r"chung khoan|co phieu|bitcoin|crypto|gia vang|ty gia": "tài chính, đầu tư",
    r"lap trinh|viet code|\bcode\b|python|javascript|sql": "lập trình",
    r"bai tap|giai toan|phuong trinh|dao ham|tich phan|lam van": "bài tập, học tập",
    r"chinh tri|bau cu|tong thong": "chính trị",
    r"bai hat|ca si|am nhac|nghe nhac": "âm nhạc",
    r"nguoi yeu|tinh yeu|crush|that tinh": "chuyện tình cảm",
    r"thu do|dan so|lich su|dia ly": "kiến thức chung",
    r"chuyen cuoi|ke chuyen|lam tho|viet tho": "giải trí",
}
HELP_ASK = (r"^(xin )?chao|hello|\bhi\b|cam on|thanks|ban la ai|ban (lam|giup) (duoc )?(nhung )?(gi|viec gi)"
            r"|ban co the (lam|giup)|giup (duoc )?(nhung )?gi|huong dan|su dung the nao|dung the nao")

_UNIT = r"(trieu|tr|cu|k|nghin|ngan)"
_NOT_MONEY = r"(?!\s*(km|ki ?lo|cay so|m2|m²|met|m\b|phut|nguoi|tang|thang|nam\b))"
_AMT = rf"(\d+(?:[.,]\d+)?)\s*{_UNIT}?\s*(\d)?{_NOT_MONEY}"


def _to_vnd(num: str, unit: str | None, tail: str | None, assume_million: bool) -> int | None:
    value = float(num.replace(",", "."))
    if unit in ("trieu", "tr", "cu"):
        value *= 1_000_000
        if tail:  # "3tr5" -> 3.5 triệu
            value += int(tail) * 100_000
    elif unit in ("k", "nghin", "ngan"):
        value *= 1_000
    elif value >= 100_000:
        pass  # đã là VND
    elif assume_million and 0 < value <= 30:
        value *= 1_000_000
    else:
        return None
    return int(round(value / 50_000) * 50_000)


def parse_budget(t: str) -> dict:
    """t là văn bản đã bỏ dấu. Trả về {max_price?, min_price?}."""
    out: dict = {}
    t = re.sub(r"(\d{1,3})(?:\.(\d{3})){2}", lambda m: m.group(0).replace(".", ""), t)  # 1.500.000 -> 1500000
    t = re.sub(r"(\d+)\s*(trieu|tr|cu)\s*ruoi\b", r"\1\g<2>5", t)  # "3 triệu rưỡi" -> "3trieu5" = 3,5 triệu
    rng = re.search(rf"(?:tu\s*)?{_AMT}\s*(?:den|-|toi|~)\s*{_AMT}", t)
    if rng:
        lo = _to_vnd(rng.group(1), rng.group(2) or rng.group(6), rng.group(3), True)
        hi = _to_vnd(rng.group(5), rng.group(6), rng.group(7), True)
        if lo and hi and lo < hi:
            return {"min_price": lo, "max_price": hi}
    m = re.search(rf"(duoi|toi da|khong qua|max|<=?|it hon|ngan sach|budget|chi co|tam|khoang|loanh quanh|gia)\s*(?:la\s*|tam\s*|khoang\s*)?{_AMT}", t)
    if m:
        v = _to_vnd(m.group(2), m.group(3), m.group(4), True)
        if v:
            out["max_price"] = v + (300_000 if m.group(1) in ("tam", "khoang", "loanh quanh") else 0)
            return out
    m = re.search(rf"{_AMT}\s*(tro xuong|tro lai|do lai|do xuong)", t)
    if m:
        v = _to_vnd(m.group(1), m.group(2), m.group(3), True)
        if v:
            return {"max_price": v}
    m = re.search(rf"(tren|hon)\s*{_AMT}", t)
    if m and m.group(3) in ("trieu", "tr", "cu", "k", "nghin", "ngan"):
        v = _to_vnd(m.group(2), m.group(3), m.group(4), False)
        if v:
            return {"min_price": v}
    # "phòng 3 triệu" / "1500k" / "2000000" không kèm từ khoá: coi là mức tối đa
    for m in re.finditer(rf"{_AMT}", t):
        v = _to_vnd(m.group(1), m.group(2), m.group(3), False)
        if v and v >= 500_000:
            out["max_price"] = v
            break
    return out


def parse_distance(t: str) -> float | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(km|ki lo met|cay so|m\b|met)", t)
    if m:
        v = float(m.group(1).replace(",", "."))
        km = v / 1000 if m.group(2) in ("m", "met") else v
        if 0 < km <= 10:
            return round(km, 2)
    if re.search(r"di bo (duoc|toi|den|ra)|di bo", t):
        return 1.0
    return None


def _segments(t: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<!\d)[,.](?!\d)|[;\n]| va | nhung | voi lai ", t) if s.strip()]


def parse_amenities(t: str) -> tuple[list[str], list[str], list[str]]:
    required, nice, removed = [], [], []
    for seg in _segments(t):
        for key, syns in AMENITY_SYNONYMS.items():
            if not any(re.search(rf"(?<![a-z]){re.escape(s)}(?![a-z])", seg) for s in syns):
                continue
            if key == "wifi" and "mang" in seg and not re.search(r"(co|can|lap) mang|mang (internet|wifi)", seg):
                continue  # "mạng" quá mơ hồ khi đứng một mình
            if any(r in seg for r in REMOVE_MARKERS):
                removed.append(key)
            elif any(s in seg for s in SOFT_MARKERS):
                nice.append(key)
            else:
                required.append(key)
    return list(dict.fromkeys(required)), list(dict.fromkeys(nice)), list(dict.fromkeys(removed))


def parse_gender(raw: str) -> str | None:
    low = raw.lower()
    if re.search(r"\b(là|cho|sinh viên|sv|bạn|em|mình)\s+nữ\b|\bnữ sinh\b|\bcon gái\b", low):
        return "nu"
    if re.search(r"\b(là|cho|sinh viên|sv|bạn|em|mình)\s+nam\b|\bnam sinh\b|\bcon trai\b", low):
        return "nam"
    t = strip_accents(raw)
    if re.search(r"\bcon gai\b|\bsinh vien nu\b", t):
        return "nu"
    if re.search(r"\bcon trai\b", t):
        return "nam"
    return None


def parse_occupants(t: str) -> int | None:
    words = {"hai": 2, "ba": 3, "bon": 4}
    m = re.search(r"(\d|hai|ba|bon)\s*(nguoi|dua|ban)\b", t)
    if m and ("o" in t.split() or "ghep" in t or "cung" in t or "nguoi" in m.group(2)):
        n = int(m.group(1)) if m.group(1).isdigit() else words[m.group(1)]
        if 1 <= n <= 6:
            return n
    if "o ghep" in t or "o cung ban" in t:
        return 2
    if "o mot minh" in t or "1 minh" in t:
        return 1
    return None


def detect_out_of_scope(t: str) -> list[str]:
    found = [OTHER_AREAS[a] for a in OTHER_AREAS if re.search(rf"(?<![a-z]){a}(?![a-z])", t)]
    return list(dict.fromkeys(found))


def extract(raw: str, store: DataStore) -> dict:
    """Phân tích một tin nhắn -> {intents, update, remove, out_of_scope, room_ids, location}."""
    t = strip_accents(raw)
    update: dict = {}
    remove: list[str] = []

    loc = store.normalize_location(raw)
    if loc["campus_ids"]:
        update["campus_id"] = loc["campus_ids"][0]
    if loc["wards"]:
        update["wards"] = loc["wards"]

    update.update(parse_budget(t))
    dist = parse_distance(t)
    if dist:
        update["max_distance_km"] = dist
    elif ("gan truong" in t or "gan " in t) and loc["campus_ids"]:
        update["max_distance_km"] = 1.5

    req, nice, removed = parse_amenities(t)
    if req:
        update["required_amenities"] = req
    if nice:
        update["nice_to_have"] = nice
    remove += [f"amenity:{a}" for a in removed]

    if "khep kin" in t and not any(r in t for r in REMOVE_MARKERS):
        update["khep_kin"] = True
    if re.search(r"khong (o )?chung chu|rieng chu|khong chung voi chu", t):
        update["no_shared_owner"] = True
    if re.search(r"gio giac tu do|tu do gio giac|khong (gio )?gioi nghiem|ve muon", t):
        update["free_hours"] = True
    if re.search(r"nuoi (meo|cho|pet|thu cung)|co (meo|cho|pet|thu cung)|mang (meo|cho)", t):
        update["has_pet"] = True
    gender = parse_gender(raw)
    if gender:
        update["gender"] = gender
    occ = parse_occupants(t)
    if occ:
        update["occupants"] = occ
    area = re.search(r"(tren|tu|it nhat|toi thieu|>=?|rong)\s*(\d{2})\s*(m2|m²|m\b|met vuong)", t)
    if area:
        update["min_area"] = float(area.group(2))
    if re.search(r"(tinh|bao gom|gom|ke ca) (ca )?dien nuoc|tong chi phi|ca dien nuoc", t):
        update["budget_includes_utilities"] = True
    if re.search(r"cang gan|uu tien gan|gan nhat", t):
        update["priority"] = "gan_truong"
    elif re.search(r"cang re|uu tien (gia )?re|gia re|re nhat|tiet kiem", t):
        update["priority"] = "gia_re"
    elif re.search(r"cang rong|rong rai|uu tien rong", t):
        update["priority"] = "rong_rai"

    room_ids = [x.upper() for x in re.findall(r"hbt-\d{3}", t)]
    intents: list[str] = []
    if "so sanh" in t and len(room_ids) >= 2:
        intents.append("compare")
    elif room_ids:
        intents.append("room_detail")
    if any(k in t for k in KNOWLEDGE_KEYWORDS):
        intents.append("knowledge")
    # Câu hỏi thông tin thuần ("Phường Bách Khoa cũ giờ là phường gì?") -> không đổi hồ sơ, không tìm phòng
    if "knowledge" in intents and re.search(INFO_QUESTION, t) and not re.search(SEARCH_VERBS, t) \
            and not (set(update) - {"campus_id", "wards", "max_distance_km"}):
        update = {}
    profile_keys = set(update) - {"budget_includes_utilities"}
    if profile_keys or remove or (any(k in t for k in SEARCH_KEYWORDS) and "knowledge" not in intents and not room_ids):
        intents.append("search")
    # Câu hỏi dạng "... thế nào?", "... là gì?" mà không kèm tiêu chí tìm phòng -> hỏi kiến thức (RAG).
    # Nhờ vậy thêm tài liệu mới vào data/knowledge/ là tra cứu được, không cần thêm từ khoá.
    if not profile_keys and not remove and not room_ids and re.search(INFO_QUESTION, t) and "knowledge" not in intents:
        intents = ["knowledge"]
    if not intents:
        intents.append("smalltalk" if re.search(HELP_ASK, t) else "unknown")

    # Guardrail chủ đề: tin nhắn không có tín hiệu nào về thuê trọ thì coi là lạc đề.
    # Câu chào / hỏi "bạn là ai" vẫn được trả lời bằng lời giới thiệu.
    domain_signal = bool(profile_keys or remove or room_ids or loc["campus_ids"] or loc["wards"]
                         or any(re.search(rf"(?<![a-z]){k}(?![a-z])", t) for k in DOMAIN_KEYWORDS))
    off_label = next((label for pat, label in OFF_TOPICS.items() if re.search(pat, t)), None)
    if not domain_signal:
        if re.search(HELP_ASK, t) and not off_label:
            intents = ["smalltalk"]
        elif off_label or intents in (["unknown"], ["knowledge"]):
            intents = ["off_topic"]

    out_scope = detect_out_of_scope(t)
    # Chỉ coi là ngoài phạm vi khi không nhắc tới thực thể nào ở Hai Bà Trưng
    if out_scope and (loc["campus_ids"] or loc["wards"] or "hai ba trung" in t):
        out_scope = []

    return {
        "intents": intents,
        "update": update,
        "remove": remove,
        "out_of_scope": out_scope,
        "room_ids": room_ids,
        "location": loc,
        "domain_signal": domain_signal,
        "off_topic_label": off_label,
    }


# ---------- Lệnh chuyển trang kết quả ----------
# Chỉ nhận câu NGẮN chỉ gồm lệnh chuyển trang; câu có thêm tiêu chí ("xem thêm phòng có điều hoà")
# không khớp và vẫn đi qua luồng tìm kiếm bình thường.
_PG_HEAD = r"(?:(?:cho|de|giup) (?:minh|toi|em|to|tui|anh|chi|mk|t) )?(?:(?:ban|hay|vui long|xin) )*"
_PG_TAIL = r"(?: (?:di|nhe|nha|voi|nao|a|ha|giup|duoc khong|dc khong|dc ko|duoc ko|ko|khong|nua|xem))*"
_PG_NEXT = re.compile(
    rf"^{_PG_HEAD}(?:(?:xem|hien|hien thi|chuyen|sang|qua|toi|den|mo) )?"
    r"(?:(?:them|tiep|tiep theo)(?: (?:phong|ket qua|cac phong|vai phong))?"
    r"|(?:trang|page) (?:sau|tiep|tiep theo|ke|ke tiep|ke tiep theo|next)"
    r"|next(?: page)?"
    r"|con (?:phong|ket qua|lua chon)(?: nao)? (?:nua|khac))"
    rf"{_PG_TAIL}$")
_PG_PREV = re.compile(
    rf"^{_PG_HEAD}(?:(?:xem|quay lai|quay ve|ve|lui ve|tro lai|tro ve|lui) )?"
    r"(?:(?:trang|page) (?:truoc|lui|truoc do)|prev|previous|previous page)"
    rf"{_PG_TAIL}$")
_PG_NUM = re.compile(
    rf"^{_PG_HEAD}(?:(?:xem|chuyen|sang|qua|toi|den|mo|nhay|nhay sang|chuyen sang|chuyen toi|quay lai|ve) )?"
    r"(?:(?:sang|toi|den) )?(?:trang|page|tr) (?:so )?(\d{1,3})"
    rf"{_PG_TAIL}$")


def parse_page_command(raw: str) -> str | int | None:
    """'xem thêm' -> 'next', 'trang trước' -> 'prev', 'trang 3' -> 3; câu khác -> None."""
    t = re.sub(r"[^a-z0-9 ]", " ", strip_accents(raw))
    t = re.sub(r"\s+", " ", t).strip()
    if not t or len(t) > 60:
        return None
    if m := _PG_NUM.match(t):
        return int(m.group(1))
    if _PG_PREV.match(t):
        return "prev"
    if _PG_NEXT.match(t):
        return "next"
    return None
