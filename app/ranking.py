"""Lọc cứng + chấm điểm mềm theo hồ sơ từng sinh viên.

Toàn bộ phần này là code xác định (deterministic), không dùng LLM, để:
- kết quả lặp lại được và kiểm thử được bằng eval,
- LLM chỉ diễn giải kết quả chứ không tự quyết phòng nào đạt tiêu chí (chống bịa).
"""
from __future__ import annotations

from .data_store import DataStore
from .models import AMENITIES, RankedRoom, Room, StudentProfile

DEFAULT_KWH_PER_PERSON = 70  # ước lượng mỗi người/tháng, có điều hoà thì cao hơn
DEFAULT_M3_PER_PERSON = 4  # ước lượng nước mỗi người/tháng khi phòng tính tiền nước theo khối
# Khoảng điện dùng để ước lượng tổng tiền thấp nhất/cao nhất (mỗi người, cộng thêm khi phòng có điều hoà)
KWH_RANGE_PER_PERSON = (50, 100)
KWH_RANGE_AIRCON = (20, 80)
UNKNOWN_LABELS = {
    "area_m2": "diện tích", "electricity_price": "giá điện", "water": "tiền nước", "deposit_months": "tiền cọc",
    "khep_kin": "có khép kín không", "shared_owner": "có chung chủ không", "free_hours": "giờ giấc",
    "pets_allowed": "có cho nuôi thú cưng không", "max_occupants": "số người ở tối đa", "contact": "số điện thoại",
}
WEIGHTS = {
    "can_bang": {"distance": 0.35, "price": 0.30, "amenity": 0.15, "area": 0.10, "trust": 0.10},
    "gan_truong": {"distance": 0.55, "price": 0.20, "amenity": 0.10, "area": 0.05, "trust": 0.10},
    "gia_re": {"distance": 0.20, "price": 0.55, "amenity": 0.10, "area": 0.05, "trust": 0.10},
    "rong_rai": {"distance": 0.20, "price": 0.20, "amenity": 0.15, "area": 0.35, "trust": 0.10},
}


def fmt_vnd(v: int) -> str:
    if v >= 1_000_000:
        s = f"{v / 1_000_000:.2f}".rstrip("0").rstrip(".").replace(".", ",")
        return f"{s} triệu"
    return f"{v // 1000}k"


def fmt_num(x: float) -> str:
    """16.2 -> '16,2' (dấu thập phân kiểu Việt Nam)."""
    return f"{x:g}".replace(".", ",")


def estimate_monthly_cost(room: Room, occupants: int = 1, kwh: int | None = None) -> dict:
    aircon = "dieu_hoa" in room.amenities
    fixed_kwh = kwh is not None
    kwh = kwh if fixed_kwh else DEFAULT_KWH_PER_PERSON * occupants + (30 if aircon else 0)
    electricity = kwh * room.electricity_price
    if room.water_price_per_m3 is not None:
        water = room.water_price_per_m3 * DEFAULT_M3_PER_PERSON * occupants
    else:
        water = room.water_fee_per_person * occupants
    parking = room.parking_fee_per_vehicle * occupants
    per_person_fees = room.fees_per_person * occupants
    service = room.service_fee + per_person_fees
    total = room.price + electricity + water + room.internet_fee + service + parking
    if fixed_kwh:  # người dùng đã cho số điện cụ thể -> không cần khoảng
        low = high = int(total)
    else:
        kwh_low = KWH_RANGE_PER_PERSON[0] * occupants + (KWH_RANGE_AIRCON[0] if aircon else 0)
        kwh_high = KWH_RANGE_PER_PERSON[1] * occupants + (KWH_RANGE_AIRCON[1] if aircon else 0)
        low = int(total - electricity + kwh_low * room.electricity_price)
        high = int(total - electricity + kwh_high * room.electricity_price)
    # Khoản nào đang phải ước tính vì tin đăng không ghi rõ
    estimated = [k for k in ("electricity_price", "water") if k in room.unknown]
    return {
        "rent": room.price,
        "electricity": electricity,
        "electricity_kwh_assumed": kwh,
        "water": water,
        "internet": room.internet_fee,
        "service": service,
        "parking": parking,
        "total": int(total),
        "per_person": int(total / occupants),
        "occupants": occupants,
        "total_low": low,
        "total_high": high,
        "estimated_items": estimated,
    }


def _budget_value(room: Room, p: StudentProfile) -> int:
    return estimate_monthly_cost(room, p.occupants)["total"] if p.budget_includes_utilities else room.price


def check_hard_constraints(room: Room, p: StudentProfile, store: DataStore) -> list[str]:
    """Trả về danh sách tiêu chí bắt buộc mà phòng KHÔNG đạt (rỗng = đạt hết)."""
    fails = []
    value = _budget_value(room, p)
    if p.max_price is not None and value > p.max_price:
        fails.append("max_price")
    if p.min_price is not None and room.price < p.min_price:
        fails.append("min_price")
    if p.wards and room.ward not in p.wards:
        fails.append("wards")
    if any(a not in room.amenities for a in p.required_amenities):
        fails.append("required_amenities")
    if p.gender and room.gender_policy not in ("any", p.gender):
        fails.append("gender")
    # Tiêu chí bắt buộc chỉ đạt khi tin đăng GHI RÕ là đạt; tin không ghi (None) thì không tính là đạt
    if p.has_pet and room.pets_allowed is not True:
        fails.append("has_pet")
    if p.min_area is not None and (room.area_m2 is None or room.area_m2 < p.min_area):
        fails.append("min_area")
    if p.khep_kin and room.khep_kin is not True:
        fails.append("khep_kin")
    if p.no_shared_owner and room.shared_owner is not False:
        fails.append("no_shared_owner")
    if p.free_hours and room.free_hours is not True:
        fails.append("free_hours")
    if p.occupants > room.max_occupants:
        fails.append("occupants")
    if p.campus_id and p.max_distance_km is not None:
        d = store.distance_km(room, p.campus_id)
        if d is None or d > p.max_distance_km:
            fails.append("max_distance_km")
    return fails


def _explain(room: Room, p: StudentProfile, d: float | None, cost: dict, store: DataStore) -> tuple[list[str], list[str]]:
    reasons, caveats = [], []
    if p.max_price is not None:
        label = "Tổng chi phí" if p.budget_includes_utilities else "Giá thuê"
        value = cost["total"] if p.budget_includes_utilities else room.price
        reasons.append(f"{label} {fmt_vnd(value)}, trong ngân sách {fmt_vnd(p.max_price)}")
    if d is not None and p.campus_id:
        campus = store.campuses_by_id[p.campus_id]
        walk = round(d / 4.5 * 60)
        reasons.append(f"Cách {campus.short_name} khoảng {fmt_num(d)} km (đi bộ ~{walk} phút, đường chim bay)")
    if p.required_amenities:
        names = ", ".join(AMENITIES[a] for a in p.required_amenities)
        reasons.append(f"Có đủ tiện ích bạn cần: {names}")
    have_nice = [AMENITIES[a] for a in p.nice_to_have if a in room.amenities]
    if have_nice:
        reasons.append(f"Có thêm: {', '.join(have_nice)}")
    if p.has_pet:
        reasons.append("Chủ nhà cho nuôi thú cưng")
    if p.no_shared_owner:
        reasons.append("Không chung chủ")
    if p.free_hours:
        reasons.append("Giờ giấc tự do")
    if p.gender and room.gender_policy == p.gender:
        reasons.append(f"Phòng dành cho {'nam' if p.gender == 'nam' else 'nữ'}")

    if room.location_confidence == "approximate":
        caveats.append("Vị trí trên bản đồ là ước lượng, khoảng cách có thể lệch vài trăm mét")
    elif room.location_confidence == "unknown":
        caveats.append("Tin đăng chưa có toạ độ, chưa tính được khoảng cách tới trường")
    if room.deposit_months >= 1.5:
        caveats.append(f"Đặt cọc {fmt_num(room.deposit_months)} tháng ({fmt_vnd(int(room.price * room.deposit_months))})")
    if room.shared_owner is True and not p.no_shared_owner:
        caveats.append("Ở chung chủ, nên hỏi kỹ quy định giờ giấc và khách đến chơi")
    if room.free_hours is False and not p.free_hours:
        caveats.append("Có giờ đóng cổng")
    if room.electricity_price >= 4000:
        caveats.append(f"Giá điện {room.electricity_price:,}đ/kWh".replace(",", ".") + ", nên hỏi lại chủ nhà")
    if p.gender is None and room.gender_policy != "any":
        caveats.append(f"Chỉ cho {'nam' if room.gender_policy == 'nam' else 'nữ'} thuê")
    nice_missing = [AMENITIES[a] for a in p.nice_to_have if a not in room.amenities]
    if nice_missing:
        caveats.append(f"Không có: {', '.join(nice_missing)}")
    if room.floor >= 5 and "thang_may" not in room.amenities:
        caveats.append(f"Tầng {room.floor}, không có thang máy")
    missing = [UNKNOWN_LABELS[k] for k in room.unknown if k in UNKNOWN_LABELS]
    if missing:
        caveats.append(f"Tin chưa ghi rõ {', '.join(missing)}; chi phí đang ước tính, nên hỏi chủ nhà")
    return reasons, caveats


def score_room(room: Room, p: StudentProfile, d: float | None, cost: dict) -> float:
    w = WEIGHTS[p.priority]
    ref_dist = p.max_distance_km or 3.0
    s_dist = 0.5 if d is None else max(0.0, 1 - d / (ref_dist * 1.5))
    budget = p.max_price or 5_000_000
    value = cost["total"] if p.budget_includes_utilities else room.price
    s_price = max(0.0, min(1.0, 1 - value / (budget * 1.25)))
    s_amen = (sum(a in room.amenities for a in p.nice_to_have) / len(p.nice_to_have)) if p.nice_to_have else len(room.amenities) / 12
    s_area = 0.3 if room.area_m2 is None else min(1.0, max(0.0, (room.area_m2 - 10) / 25))
    fresh = room.posted_days_ago is not None and room.posted_days_ago <= 14
    s_trust = {"verified": 1.0, "approximate": 0.6, "unknown": 0.2}[room.location_confidence] * 0.8 + (0.2 if fresh else 0)
    total = w["distance"] * s_dist + w["price"] * s_price + w["amenity"] * s_amen + w["area"] * s_area + w["trust"] * s_trust
    return round(total * 100, 1)


def rank_all(p: StudentProfile, store: DataStore) -> list[RankedRoom]:
    """Toàn bộ phòng đạt mọi tiêu chí bắt buộc, đã xếp hạng (dùng cho phân trang)."""
    results: list[RankedRoom] = []
    for room in store.rooms:
        if check_hard_constraints(room, p, store):
            continue
        d = store.distance_km(room, p.campus_id) if p.campus_id else None
        cost = estimate_monthly_cost(room, p.occupants)
        reasons, caveats = _explain(room, p, d, cost, store)
        results.append(RankedRoom(room=room, score=score_room(room, p, d, cost), distance_km=d,
                                  monthly_cost=cost, match_reasons=reasons, caveats=caveats))
    results.sort(key=lambda r: (-r.score, r.room.price))
    return results


def rank_rooms(p: StudentProfile, store: DataStore, limit: int = 5) -> tuple[list[RankedRoom], int]:
    results = rank_all(p, store)
    return results[:limit], len(results)


def page_slice(results: list, page: int, page_size: int) -> tuple[list, dict]:
    """Cắt một trang từ danh sách đã xếp hạng. Trang ngoài phạm vi được kéo về trang gần nhất hợp lệ."""
    total = len(results)
    total_pages = max(1, -(-total // page_size))
    page = min(max(1, page), total_pages)
    start = (page - 1) * page_size
    return results[start:start + page_size], {"page": page, "total_pages": total_pages,
                                              "page_size": page_size, "total_matches": total}


RELAX_LABELS = {
    "max_price": "tăng ngân sách thêm 500k",
    "max_distance_km": "nới bán kính thêm 1 km",
    "required_amenities": "chuyển các tiện ích bắt buộc thành 'có thì tốt'",
    "wards": "mở rộng ra toàn khu Hai Bà Trưng",
    "min_area": "giảm yêu cầu diện tích 5 m²",
    "khep_kin": "chấp nhận phòng không khép kín",
    "no_shared_owner": "chấp nhận ở chung chủ",
    "free_hours": "chấp nhận có giờ đóng cổng",
    "has_pet": "cân nhắc gửi thú cưng chỗ khác",
    "gender": "xem cả phòng không giới hạn giới tính",
    "min_price": "bỏ mức giá tối thiểu",
}


def _relax(data: dict, key: str) -> dict:
    relaxed = dict(data)
    cur = data[key]
    if key == "max_price":
        relaxed[key] = cur + 500_000
    elif key == "max_distance_km":
        relaxed[key] = min(10, cur + 1)
    elif key == "min_area":
        relaxed[key] = max(1, cur - 5)
    elif key == "required_amenities":
        relaxed["nice_to_have"] = list(dict.fromkeys([*data["nice_to_have"], *cur]))
        relaxed[key] = []
    elif key == "wards":
        relaxed[key] = []
    else:
        relaxed[key] = None
    return relaxed


def suggest_relaxation(p: StudentProfile, store: DataStore) -> list[dict]:
    """Thử nới từng tiêu chí (rồi từng cặp tiêu chí) và đếm số phòng thu được."""
    data = p.model_dump()
    active = [k for k in RELAX_LABELS if data.get(k) not in (None, [], False)]
    out = []
    for key in active:
        _, n = rank_rooms(StudentProfile.model_validate(_relax(data, key)), store, limit=1)
        if n:
            out.append({"constraints": [key], "suggestion": RELAX_LABELS[key], "result_count": n})
    if not out:  # nới một tiêu chí chưa đủ -> thử nới hai tiêu chí cùng lúc
        for i, a in enumerate(active):
            for b in active[i + 1:]:
                _, n = rank_rooms(StudentProfile.model_validate(_relax(_relax(data, a), b)), store, limit=1)
                if n:
                    out.append({"constraints": [a, b], "suggestion": f"{RELAX_LABELS[a]} và {RELAX_LABELS[b]}",
                                "result_count": n})
    out.sort(key=lambda x: (len(x["constraints"]), -x["result_count"]))
    return out[:3]
