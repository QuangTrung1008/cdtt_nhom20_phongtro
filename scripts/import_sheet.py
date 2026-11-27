"""Nhập dữ liệu phòng trọ thật từ file Excel tải về từ Google Sheet của nhóm -> data/rooms.json.

Cách dùng (xem hướng dẫn đầy đủ trong docs/CAP_NHAT_DU_LIEU.md):

    # 1. Google Sheet -> Tệp -> Tải xuống -> Microsoft Excel (.xlsx), lưu vào data/phong_tro.xlsx
    python scripts/import_sheet.py data/phong_tro.xlsx --dry-run     # xem trước, không ghi file
    python scripts/import_sheet.py data/phong_tro.xlsx               # ghi đè data/rooms.json (có sao lưu)
    python scripts/import_sheet.py data/phong_tro.xlsx --chi-hbt     # bỏ các phòng nằm ngoài Hai Bà Trưng

Script đọc MỌI trang tính có cột "Địa chỉ". Tên cột được nhận theo từ khoá (không cần đúng thứ tự), nên các
trang của từng thành viên có thể khác nhau đôi chút. Hai cột tuỳ chọn "Vĩ độ" và "Kinh độ" (hoặc một cột
"Toạ độ" dạng "21.0035, 105.8461") nếu có sẽ được dùng làm toạ độ đã kiểm chứng.

Nguyên tắc: không bịa dữ liệu. Thông tin tin đăng không ghi thì để trống (None) hoặc dùng giá trị ước tính
và ghi tên trường vào `unknown`, để giao diện nhắc sinh viên hỏi lại chủ nhà.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.data_store import strip_accents  # noqa: E402
from app.models import Room  # noqa: E402

DATA = ROOT / "data"

# ---------------------------------------------------------------- tuyến phố
# Toạ độ là ƯỚC LƯỢNG ở mức tuyến phố (location_confidence = "approximate"), sai số có thể vài trăm mét.
# Muốn chính xác: điền cột Vĩ độ/Kinh độ trong Google Sheet (chuột phải trên Google Maps -> chép toạ độ).
# (tên hiển thị, các cách viết, phường cũ, phường mới, vĩ độ, kinh độ)
HBT_STREETS = [
    ("Tân Lạc", ["tan lac"], "Đồng Tâm", "Bạch Mai", 20.9968, 105.8458),
    ("An Sơn", ["an son"], "Đồng Tâm", "Bạch Mai", 20.9960, 105.8470),
    ("Phố Vọng", ["pho vong"], "Đồng Tâm", "Bạch Mai", 20.9960, 105.8440),
    ("Trại Cá", ["trai ca"], "Trương Định", "Chưa xác định", 20.9945, 105.8478),
    ("Tạ Quang Bửu", ["ta quang buu"], "Bách Khoa", "Bạch Mai", 21.0021, 105.8478),
    ("Trần Đại Nghĩa", ["tran dai nghia"], "Bách Khoa", "Bạch Mai", 21.0003, 105.8456),
    ("Lê Thanh Nghị", ["le thanh nghi"], "Bách Khoa", "Bạch Mai", 21.0016, 105.8462),
    ("Đại Cồ Việt", ["dai co viet"], "Bách Khoa", "Bạch Mai", 21.0078, 105.8480),
    ("Đê Tô Hoàng", ["de to hoang"], "Cầu Dền", "Bạch Mai", 21.0090, 105.8492),
    ("Giếng Mứt", ["gieng mut"], "Bạch Mai", "Bạch Mai", 21.0000, 105.8508),
    ("Ngõ Quỳnh", ["ngo quynh"], "Thanh Nhàn", "Bạch Mai", 21.0030, 105.8540),
    ("Gốc Đề", ["goc de"], "Minh Khai", "Bạch Mai", 20.9975, 105.8545),
    ("Hòa Bình 7", ["hoa binh 7"], "Minh Khai", "Bạch Mai", 20.9968, 105.8625),
    ("Phố 8/3", ["pho 8/3", "8/3", "8 thang 3"], "Quỳnh Mai", "Bạch Mai", 21.0003, 105.8578),
    ("Bạch Mai", ["bach mai"], "Cầu Dền", "Bạch Mai", 21.0042, 105.8512),
    ("Hồng Mai", ["hong mai"], "Quỳnh Lôi", "Bạch Mai", 21.0009, 105.8531),
    ("Thanh Nhàn", ["thanh nhan"], "Thanh Nhàn", "Bạch Mai", 21.0046, 105.8561),
    ("Võ Thị Sáu", ["vo thi sau"], "Thanh Nhàn", "Bạch Mai", 21.0080, 105.8579),
    ("Trần Khát Chân", ["tran khat chan"], "Thanh Nhàn", "Bạch Mai", 21.0087, 105.8565),
    ("Kim Ngưu", ["kim nguu"], "Thanh Lương", "Vĩnh Tuy", 21.0052, 105.8612),
    ("Lạc Trung", ["lac trung"], "Minh Khai", "Bạch Mai", 21.0019, 105.8652),
    ("Minh Khai", ["minh khai"], "Minh Khai", "Bạch Mai", 20.9959, 105.8581),
    ("Đại La", ["dai la"], "Đồng Tâm", "Bạch Mai", 20.9963, 105.8472),
    ("Nguyễn Khoái", ["nguyen khoai"], "Thanh Lương", "Vĩnh Tuy", 21.0030, 105.8700),
    ("Dương Văn Bé", ["duong van be", "tan khai"], "Vĩnh Tuy", "Vĩnh Tuy", 20.9990, 105.8690),
    ("Mạc Thị Bưởi", ["mac thi buoi"], "Vĩnh Tuy", "Vĩnh Tuy", 20.9995, 105.8705),
    ("Yên Lạc", ["yen lac"], "Vĩnh Tuy", "Vĩnh Tuy", 20.9985, 105.8730),
    ("Tam Trinh", ["tam trinh"], "Mai Động", "Vĩnh Tuy", 20.9920, 105.8640),
    ("Đầm Trấu", ["dam trau"], "Bạch Đằng", "Chưa xác định", 21.0085, 105.8650),
    ("Lò Đúc", ["lo duc"], "Phạm Đình Hổ", "Hai Bà Trưng", 21.0139, 105.8581),
    ("Phố Huế", ["pho hue"], "Phố Huế", "Hai Bà Trưng", 21.0148, 105.8512),
    ("Phùng Khắc Khoan", ["phung khac khoan"], "Lê Đại Hành", "Hai Bà Trưng", 21.0122, 105.8488),
    ("Tô Hiến Thành", ["to hien thanh"], "Lê Đại Hành", "Hai Bà Trưng", 21.0135, 105.8478),
    ("Lê Đại Hành", ["le dai hanh"], "Lê Đại Hành", "Hai Bà Trưng", 21.0108, 105.8481),
]
# Giải Phóng: số nhà nhỏ (đoạn gần ĐH Xây dựng, Kinh tế Quốc dân) thuộc Đồng Tâm cũ; số lớn đã ra khỏi HBT
GIAI_PHONG_HBT = ("Giải Phóng", "Đồng Tâm", "Bạch Mai", 20.9978, 105.8414)
GIAI_PHONG_MAX_HBT_NUMBER = 500

# Tuyến phố ngoài Hai Bà Trưng: không gán toạ độ, phường ghi "Ngoài Hai Bà Trưng"
OUTSIDE_STREETS = [
    ("Trương Định", ["truong dinh"], "Trương Định (ranh giới HBT – Hoàng Mai)"),
    ("Tân Mai", ["tan mai"], "Hoàng Mai (cũ)"),
    ("Tương Mai", ["tuong mai"], "Hoàng Mai (cũ)"),
    ("Nguyễn An Ninh", ["nguyen an ninh"], "Hoàng Mai (cũ)"),
    ("Kim Đồng", ["kim dong"], "Hoàng Mai (cũ)"),
    ("Nguyễn Chính", ["nguyen chinh"], "Hoàng Mai (cũ)"),
    ("Thịnh Liệt", ["thinh liet"], "Hoàng Mai (cũ)"),
    ("Hoàng Mai", ["duong hoang mai", "ngo 197 duong hoang mai", "279 hoang mai", "37 duong hoang mai"], "Hoàng Mai (cũ)"),
    ("Phương Liệt", ["phuong liet"], "Thanh Xuân (cũ)"),
    ("Phan Đình Giót", ["phan dinh giot"], "Thanh Xuân (cũ)"),
    ("Bùi Xương Trạch", ["bui xuong trach"], "Thanh Xuân (cũ)"),
    ("Tô Vĩnh Diện", ["to vinh dien"], "Thanh Xuân (cũ)"),
    ("Vũ Tông Phan", ["vu tong phan"], "Thanh Xuân (cũ)"),
    ("Hồ Đắc Di", ["ho dac di"], "Đống Đa (cũ)"),
]
OUTSIDE_WARD = "Ngoài Hai Bà Trưng"
NEW_WARD_NAMES = {"Bạch Mai", "Hai Bà Trưng", "Vĩnh Tuy"}

# ---------------------------------------------------------------- cột
# khoá nội bộ -> các từ khoá (không dấu) xuất hiện trong tiêu đề cột
COLUMNS = {
    "address": ["dia chi"],
    "room_no": ["so phong"],
    "price": ["gia phong", "gia thue"],
    "area": ["dien tich"],
    "electricity": ["tien dien"],
    "water": ["tien nuoc"],
    "services": ["dich vu"],
    "furniture": ["noi that"],
    "notes": ["ghi chu", "luu y", "mo ta"],
    "parking": ["gui xe"],
    "deposit": ["coc"],
    "shared_owner": ["chung chu"],
    "available": ["thoi gian co phong"],
    "phone": ["sdt", "so dien thoai", "lien he"],
    "lat": ["vi do", "lat"],
    "lon": ["kinh do", "lon", "lng"],
    "coords": ["toa do"],
    "link": ["link", "nguon"],
}


def norm(text) -> str:
    return strip_accents(str(text or "")).strip()


def map_columns(header: list) -> dict[str, int]:
    out: dict[str, int] = {}
    for idx, cell in enumerate(header):
        h = norm(cell)
        if not h:
            continue
        for key, words in COLUMNS.items():
            if key in out and key != "notes":
                continue
            if any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", h) for w in words):
                # "Giá phòng" không được nhận nhầm là "Số phòng"
                if key == "room_no" and "gia" in h:
                    continue
                if key == "notes" and key in out:  # trang có nhiều cột ghi chú (VD "Mô tả khác" và "Ghi chú")
                    n = sum(k.startswith("notes") for k in out)
                    out[f"notes{n + 1}"] = idx
                else:
                    out[key] = idx
                break
    return out


# ---------------------------------------------------------------- số tiền
_AMOUNT = re.compile(
    r"(\d+(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(k\d?|nghin|ngan|trieu|tr|d(?![a-z]))?"
    r"(?:\s*/?\s*(?:1\s*)?(nguoi|ng|phong|p|thang|xe|khoi|m3|so|kwh)\b)?"
)


def _amount_value(num: str, unit: str | None) -> float:
    if re.fullmatch(r"\d+(?:[.,]\d{3})+", num):
        return float(re.sub(r"[.,]", "", num))
    value = float(num.replace(",", "."))
    unit = unit or ""
    if unit.startswith("k"):
        value = value * 1000 + (int(unit[1]) * 100 if len(unit) == 2 else 0)  # "4k2" = 4.200
    elif unit in ("nghin", "ngan"):
        value *= 1000
    elif unit in ("trieu", "tr"):
        value *= 1_000_000
    elif value < 1000:
        value *= 1000  # "35/khối" hiểu là 35.000
    return value


def first_amount(text: str) -> tuple[int, str] | None:
    """Trả về (số tiền, đơn vị tính) của số tiền đầu tiên trong chuỗi, hoặc None."""
    t = norm(text)
    m = _AMOUNT.search(t)
    if not m:
        return None
    return int(_amount_value(m.group(1), m.group(2))), (m.group(3) or "")


def parse_price(text) -> int | None:
    t = norm(text).replace(" ", "")
    if not t:
        return None
    if re.fullmatch(r"\d+(\.0+)?", t):  # ô số trong Excel
        v = float(t)
        v = v * 1_000_000 if v < 100 else v
        return int(v)
    found = first_amount(t)
    if not found:
        return None
    v = found[0]
    return v if 500_000 <= v <= 30_000_000 else None


def parse_area(text) -> float | None:
    m = re.search(r"\d+(?:[.,]\d+)?", norm(text))
    if not m:
        return None
    v = float(m.group(0).replace(",", "."))
    return v if 5 <= v <= 200 else None


def parse_electricity(text) -> int | None:
    t = norm(text)
    if not t or re.search(r"gia (dan|nha nuoc)", t):
        return None
    found = first_amount(t)
    if not found:
        return None
    v = found[0]
    return v if 1500 <= v <= 8000 else None


def parse_water(text) -> dict:
    """-> {per_person|per_m3|included|unknown}"""
    t = norm(text)
    if not t:
        return {"unknown": True}
    if re.search(r"(nam trong|tinh vao) dich vu", t):
        return {"included": True}
    if re.search(r"gia (dan|nha nuoc)", t):
        return {"unknown": True}
    found = first_amount(t)
    if not found:
        return {"unknown": True}
    v, unit = found
    if unit in ("khoi", "m3", "so") or "khoi" in t or "m3" in t:
        return {"per_m3": v} if 5_000 <= v <= 60_000 else {"unknown": True}
    return {"per_person": v} if 20_000 <= v <= 400_000 else {"unknown": True}


INTERNET_WORDS = re.compile(r"\b(mang|wifi|wi-fi|wf|internet)\b")


def parse_services(text) -> dict:
    """Tách 'Dịch vụ khác' thành internet theo phòng / các khoản theo đầu người / theo phòng."""
    t = norm(text)
    t = re.sub(r"\([^)]*\)", " ", t)  # phần trong ngoặc thường là liệt kê chi tiết của khoản đứng trước
    out = {"internet_room": 0, "per_person": 0, "per_room": 0}
    prev_end = 0
    for m in _AMOUNT.finditer(t):
        label = t[prev_end:m.start()]
        label = re.split(r"[\n;|•]", label)[-1]
        prev_end = m.end()
        if not m.group(2) and not m.group(3) and not re.fullmatch(r"\d+(?:[.,]\d{3})+", m.group(1)):
            continue  # số trơn như "1 tháng có người vệ sinh 3-4 lần"
        if re.search(r"\bxe\b", label) or m.group(3) == "xe":
            continue  # phí xe điện / xe thứ N chỉ áp dụng cho một số người
        value = int(_amount_value(m.group(1), m.group(2)))
        if not 10_000 <= value <= 1_000_000:
            continue
        scope = m.group(3) or ""
        if INTERNET_WORDS.search(label):
            if scope in ("nguoi", "ng"):
                out["per_person"] += value
            else:
                out["internet_room"] += value
        elif scope in ("phong", "p", "thang"):
            out["per_room"] += value
        else:
            out["per_person"] += value
    return out


def parse_parking(text) -> int:
    t = norm(text)
    if not t or re.search(r"free|mien phi", t):
        return 0
    m = re.search(r"(\d+)\s*k\s*/\s*(?:1\s*)?xe", t)
    if m and not re.search(r"xe dien|thu \d", t[: m.end()]):
        return int(m.group(1)) * 1000
    return 0


def parse_deposit(text) -> float | None:
    m = re.search(r"coc\s*(\d+(?:[.,]\d+)?)", norm(text))
    if not m:
        return None
    v = float(m.group(1).replace(",", "."))
    return v if 0 < v <= 6 else None


def parse_floor(room_no: str, address: str) -> int:
    for t in (norm(room_no), norm(address)):
        m = re.search(r"tang\s*(\d{1,2})", t)
        if m:
            return int(m.group(1))
    m = re.search(r"\b(\d{1,2})(\d{2})\b", norm(room_no))
    if m:
        return int(m.group(1))
    return 0


def normalize_phone(text) -> str:
    raw = str(text or "").strip()
    if not raw or norm(raw) in ("xem trong tin", "khong co"):
        return ""
    digits = re.sub(r"[\s.\-]", "", raw)
    m = re.search(r"\d{9,11}", digits)
    if not m:
        return raw
    num = m.group(0)
    if len(num) == 9 and num[0] in "35789":
        num = "0" + num  # Google Sheet làm mất số 0 đầu khi ô được định dạng số
    rest = re.sub(r"[\d\s.\-]+", " ", raw).strip(" ()")
    return f"{num} ({rest})" if rest else num


# ---------------------------------------------------------------- thuộc tính
def has(t: str, pattern: str) -> bool:
    return re.search(pattern, t) is not None


def tri_state(t: str, yes: str, no: str) -> bool | None:
    if has(t, no):
        return False
    if has(t, yes):
        return True
    return None


def detect_amenities(t: str, khep_kin: bool | None, parking_text: str) -> list[str]:
    def pos(pattern: str) -> bool:
        return has(t, pattern) and not has(t, r"khong (co )?(" + pattern + ")")

    a = []
    if pos(r"dieu hoa|\bdh\b|may lanh"):
        a.append("dieu_hoa")
    if pos(r"nong lanh|\bnl\b"):
        a.append("nong_lanh")
    if khep_kin or pos(r"wc rieng|ve sinh rieng|vskk|ve sinh khep kin|phu khep kin|\+ ?(1 )?wc\b"):
        a.append("wc_rieng")
    if pos(r"gac xep|gac lung|co gac\b"):
        a.append("gac_xep")
    if pos(r"ban cong"):
        a.append("ban_cong")
    if pos(r"\bbep\b") and not has(t, r"bep chung|bep o tang|bep (va wc )?o ngoai"):
        a.append("bep")
    if pos(r"may giat"):
        a.append("may_giat")
    if pos(r"thang may"):
        a.append("thang_may")
    if pos(r"de xe|gui xe|ham (de )?xe|xe may (free|mien phi)") or norm(parking_text):
        if not has(norm(parking_text), r"tu tra phi|gan nha"):
            a.append("cho_de_xe")
    if pos(r"wifi|wi-fi|\bwf\b|\bmang\b|internet"):
        a.append("wifi")
    if pos(r"cua so"):
        a.append("cua_so")
    if pos(r"giuong|tu quan ao|full do|du do|day du (do|noi that)|noi that|full co ban"):
        a.append("noi_that")
    return a


def detect_occupants(t: str) -> int | None:
    pats = [
        r"toi da\s*(\d)(?:\s*[-–]\s*(\d))?\s*(?:nguoi|ng)",
        r"gioi han\s*(\d)\s*(?:nguoi|ng)",
        r"g/han nguoi:?\s*(\d)(?:\s*[-–]\s*(\d))?",
        r"o duoc\s*(\d)(?:\s*[-–]\s*(\d))?\s*nguoi",
        r"\((\d)\s*nguoi\)",
        r"\b(\d)\s*nguoi\s*\d\s*xe",
        r"(?:^|\W)o\s*(\d)\s*nguoi(?!\s*tro len)",
        r"chi cho\s*(\d)",
        r"nhan khach o\s*(\d)",
    ]
    for p in pats:
        m = re.search(p, t)
        if m:
            nums = [int(g) for g in m.groups() if g]
            return max(nums)
    return None


def detect_gender(raw_text: str) -> str:
    t = raw_text.lower()
    if re.search(r"(chỉ cho|cho)\s*(\d\s*)?(sv\s*|sinh viên\s*)?nữ", t):
        return "nu"
    if re.search(r"(chỉ cho|cho)\s*(\d\s*)?(sv\s*|sinh viên\s*)?nam\b", t):
        return "nam"
    return "any"


def locate(address: str) -> dict:
    """Tìm tuyến phố xuất hiện SỚM NHẤT trong địa chỉ -> phường, toạ độ ước lượng."""
    t = " " + norm(address) + " "
    best = None  # (vị trí, kết quả)
    for name, aliases, old, new, lat, lon in HBT_STREETS:
        for a in aliases:
            i = t.find(" " + a)
            if i >= 0 and (best is None or i < best[0]):
                best = (i, {"street": name, "old_ward": old, "ward": new, "lat": lat, "lon": lon})
    i = t.find(" giai phong")
    if i >= 0 and (best is None or i < best[0]):
        nums = [int(n) for n in re.findall(r"\d+", t[: i + 12 + 10])]
        if nums and max(nums) > GIAI_PHONG_MAX_HBT_NUMBER:
            best = (i, {"street": "Giải Phóng", "old_ward": "Hoàng Mai (cũ)", "ward": OUTSIDE_WARD, "lat": None, "lon": None})
        else:
            name, old, new, lat, lon = GIAI_PHONG_HBT
            best = (i, {"street": name, "old_ward": old, "ward": new, "lat": lat, "lon": lon})
    for name, aliases, area in OUTSIDE_STREETS:
        for a in aliases:
            i = t.find(" " + a)
            if i >= 0 and (best is None or i < best[0]):
                best = (i, {"street": name, "old_ward": area, "ward": OUTSIDE_WARD, "lat": None, "lon": None})
    return best[1] if best else {"street": "", "old_ward": "", "ward": "Chưa xác định", "lat": None, "lon": None}


def parse_coords(row: dict) -> tuple[float, float] | None:
    lat, lon = row.get("lat"), row.get("lon")
    if (lat in (None, "") or lon in (None, "")) and row.get("coords"):
        nums = re.findall(r"\d+\.\d+", str(row["coords"]))
        if len(nums) >= 2:
            lat, lon = nums[0], nums[1]
    try:
        la, lo = float(str(lat).replace(",", ".")), float(str(lon).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return (la, lo) if 20.9 < la < 21.1 and 105.7 < lo < 105.95 else None


def clean(text) -> str:
    s = str(text or "").replace("•", " ").replace("\r", " ")
    s = re.sub(r"\s*\n+\s*", "; ", s)
    s = re.sub(r"\s+", " ", s).strip(" ;,-")
    return s


# ---------------------------------------------------------------- dựng một phòng
def build_room(row: dict, sheet: str, stt: str) -> tuple[dict | None, str]:
    address = clean(row.get("address"))
    if not address:
        return None, "thiếu địa chỉ"
    price = parse_price(row.get("price"))
    if price is None:
        return None, f"không đọc được giá '{row.get('price')}'"

    room_no = clean(row.get("room_no"))
    ward_hint = room_no if room_no in NEW_WARD_NAMES else None
    if ward_hint:
        room_no = ""
    loc = locate(address)
    if ward_hint and loc["ward"] != OUTSIDE_WARD and ward_hint != loc["ward"]:
        loc["ward"], loc["old_ward"] = ward_hint, ""  # người nhập ghi rõ phường mới: tin theo người nhập
    coords = parse_coords(row)

    notes = "; ".join(clean(v) for k, v in row.items() if k.startswith("notes") and clean(v))
    furniture, services = clean(row.get("furniture")), clean(row.get("services"))
    parking_text = clean(row.get("parking"))
    raw_all = " ; ".join(x for x in (address, room_no, furniture, notes, services, parking_text, clean(row.get("deposit"))) if x)
    t_all = norm(raw_all)
    t_desc = norm(" ; ".join((furniture, notes, address)))

    unknown: list[str] = []
    area = parse_area(row.get("area"))
    if area is None:
        unknown.append("area_m2")
    elec = parse_electricity(row.get("electricity"))
    if elec is None:
        unknown.append("electricity_price")
    water = parse_water(row.get("water"))
    if water.get("unknown"):
        unknown.append("water")
    svc = parse_services(services)
    deposit = parse_deposit(row.get("deposit"))
    if deposit is None:
        unknown.append("deposit_months")

    khep_kin = tri_state(
        t_desc, r"khep kin|vskk|wc rieng|\+ ?(1 )?wc\b|studio|2 ngu 1 phu|ve sinh rieng",
        r"tach biet voi phong|wc o ngoai|dung chung 1 wc|phong ve sinh chung|wc chung|bep va wc o ngoai",
    )
    shared_col = norm(row.get("shared_owner"))
    if shared_col in ("khong", "ko"):
        shared = False
    elif shared_col in ("co", "chung chu"):
        shared = True
    else:
        shared = tri_state(t_all, r"chung chu", r"khong (o )?chung chu|khong chu chu")
    free_hours = tri_state(t_all, r"gio giac (tu do|thoai mai)|gio tu do", r"gio dong cong|dong cong luc")
    pets = tri_state(
        t_all, r"nhan (thu cung|pet)|duoc nuoi (thu cung|pet)|nuoi pet:? co|co nuoi pet",
        r"khong (nhan )?(nuoi )?(pet|thu)|khong nhan nuoi pet",
    )
    for key, val in (("khep_kin", khep_kin), ("shared_owner", shared), ("free_hours", free_hours), ("pets_allowed", pets)):
        if val is None:
            unknown.append(key)

    occupants = detect_occupants(t_all)
    if occupants is None:
        unknown.append("max_occupants")
        occupants = 2 if (area or 20) <= 15 else 3 if (area or 20) <= 25 else 4
    phone = normalize_phone(row.get("phone"))
    if not phone:
        unknown.append("contact")

    amenities = detect_amenities(norm(" ; ".join((furniture, notes, services, address))), khep_kin, parking_text)
    kind = "Studio" if has(t_desc, r"studio|1n1k|1 ngu 1 khach|1 phong ngu") else (
        "Phòng khép kín" if khep_kin else "Phòng trọ")
    area_txt = f" {area:g}m²" if area else ""
    place = loc["street"] or address.split(",")[0].split("(")[0].strip()
    if len(place) > 36:
        place = place[:36].rsplit(" ", 1)[0] + "…"
    desc_parts = [notes, f"Nội thất: {furniture}" if furniture else "", f"Phí khác: {services}" if services else "",
                  f"Gửi xe: {parking_text}" if parking_text else "", f"Cọc/HĐ: {clean(row.get('deposit'))}" if row.get("deposit") else ""]

    room = {
        "id": "",
        "title": f"{kind}{area_txt} {place}".strip(),
        "address": address,
        "street": loc["street"],
        "old_ward": loc["old_ward"],
        "ward": loc["ward"],
        "lat": coords[0] if coords else loc["lat"],
        "lon": coords[1] if coords else loc["lon"],
        "location_confidence": "verified" if coords else ("approximate" if loc["lat"] is not None else "unknown"),
        "price": price,
        "area_m2": area,
        "deposit_months": deposit or 1,
        "electricity_price": elec or 4000,
        "water_fee_per_person": water.get("per_person", 100_000 if water.get("unknown") else 0),
        "water_price_per_m3": water.get("per_m3"),
        "internet_fee": svc["internet_room"],
        "service_fee": svc["per_room"],
        "fees_per_person": svc["per_person"],
        "parking_fee_per_vehicle": parse_parking(parking_text),
        "amenities": amenities,
        "khep_kin": khep_kin,
        "shared_owner": shared,
        "free_hours": free_hours,
        "pets_allowed": pets,
        "gender_policy": detect_gender(raw_all),
        "max_occupants": occupants,
        "floor": parse_floor(room_no, address),
        "posted_days_ago": None,
        "description": "; ".join(p for p in desc_parts if p)[:700],
        "contact": phone,
        "room_number": room_no,
        "available_from": clean(row.get("available")),
        "unknown": unknown,
        "source": f"Sheet '{sheet}', STT {stt}" + (f" | {clean(row.get('link'))}" if clean(row.get("link")) else ""),
        "is_demo": False,
    }
    return room, ""


# ---------------------------------------------------------------- đọc file
def read_rows(path: Path):
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True, read_only=True)
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        header_idx = next((i for i, r in enumerate(rows[:5]) if any(norm(c) == "dia chi" for c in r)), None)
        if header_idx is None:
            print(f"  - Bỏ qua trang '{ws.title}': không có cột 'Địa chỉ'")
            continue
        cols = map_columns(list(rows[header_idx]))
        for n, r in enumerate(rows[header_idx + 1:], start=1):
            values = {k: (r[i] if i < len(r) else None) for k, i in cols.items()}
            if not any(str(v or "").strip() for k, v in values.items() if k != "address") and not values.get("address"):
                continue
            stt = str(r[0]).strip() if r and r[0] not in (None, "") else f"dòng {header_idx + 1 + n}"
            yield ws.title, stt, values


def main() -> None:
    ap = argparse.ArgumentParser(description="Nhập dữ liệu phòng thật từ Excel (tải từ Google Sheet)")
    ap.add_argument("xlsx", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="chỉ xem trước, không ghi data/rooms.json")
    ap.add_argument("--chi-hbt", action="store_true", help="bỏ các phòng nằm ngoài Hai Bà Trưng")
    ap.add_argument("--out", type=Path, default=DATA / "rooms.json")
    args = ap.parse_args()

    rooms, skipped, seen = [], [], set()
    print(f"Đọc {args.xlsx}")
    for sheet, stt, row in read_rows(args.xlsx):
        room, why = build_room(row, sheet, stt)
        if room is None:
            if row.get("address") or row.get("price"):
                skipped.append(f"'{sheet}' STT {stt}: {why}")
            continue
        if args.chi_hbt and room["ward"] == OUTSIDE_WARD:
            skipped.append(f"'{sheet}' STT {stt}: ngoài Hai Bà Trưng ({room['address']})")
            continue
        key = (norm(room["address"]), room["price"], room["area_m2"], norm(room["room_number"]))
        if key in seen:
            skipped.append(f"'{sheet}' STT {stt}: trùng với một dòng đã nhập ({room['address']})")
            continue
        seen.add(key)
        rooms.append(room)

    if len(rooms) > 999:
        sys.exit("Quá 999 phòng: cần nới định dạng mã HBT-\\d{3} trong guardrails.py và tools.py.")
    for i, r in enumerate(rooms, start=1):
        r["id"] = f"HBT-{i:03d}"
        Room.model_validate(r)  # kiểm tra đúng schema trước khi ghi

    by_ward: dict[str, int] = {}
    for r in rooms:
        by_ward[r["ward"]] = by_ward.get(r["ward"], 0) + 1
    print(f"\nNhập được {len(rooms)} phòng. Theo phường: {by_ward}")
    print(f"Toạ độ: {sum(r['location_confidence'] == 'verified' for r in rooms)} đã kiểm chứng, "
          f"{sum(r['location_confidence'] == 'approximate' for r in rooms)} ước lượng theo tuyến phố, "
          f"{sum(r['location_confidence'] == 'unknown' for r in rooms)} chưa có (không lọc được theo khoảng cách).")
    counts: dict[str, int] = {}
    for r in rooms:
        for k in r["unknown"]:
            counts[k] = counts.get(k, 0) + 1
    print(f"Số phòng thiếu từng thông tin: {counts}")
    if skipped:
        print(f"\nBỏ qua {len(skipped)} dòng:")
        for s in skipped:
            print("  -", s)

    if args.dry_run:
        print("\n(--dry-run) Chưa ghi file.")
        return
    if args.out.exists():
        backup = DATA / "backups"
        backup.mkdir(exist_ok=True)
        dst = backup / f"rooms-{time.strftime('%Y%m%d-%H%M%S')}.json"
        shutil.copy(args.out, dst)
        print(f"\nĐã sao lưu dữ liệu cũ vào {dst.relative_to(ROOT)}")
    args.out.write_text(json.dumps(rooms, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Đã ghi {len(rooms)} phòng vào {args.out.relative_to(ROOT) if args.out.is_relative_to(ROOT) else args.out}. "
          "Nhớ khởi động lại server.")


if __name__ == "__main__":
    main()
