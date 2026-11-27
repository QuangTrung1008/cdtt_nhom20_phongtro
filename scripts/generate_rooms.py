"""Sinh bộ dữ liệu phòng trọ MẪU (demo) cho khu vực Hai Bà Trưng.

Dữ liệu là giả lập, dùng seed cố định để kết quả demo và eval luôn lặp lại được.
Khoảng giá mỗi tuyến phố được ước lượng theo mặt bằng tin đăng công khai, không phải tin thật.

Chạy:  python scripts/generate_rooms.py [--force]

Dự án hiện dùng dữ liệu THẬT nhập bằng scripts/import_sheet.py. Script này từ chối ghi đè dữ liệu thật,
trừ khi thêm --force (ví dụ để chạy thử offline với dữ liệu giả).
"""
from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
N_ROOMS = 96
SEED = 2026


def old_to_new(new_wards: dict[str, list[str]]) -> dict[str, str]:
    return {old: new for new, olds in new_wards.items() for old in olds}


def round_price(x: float) -> int:
    return int(round(x / 100_000) * 100_000)


def main() -> None:
    rng = random.Random(SEED)
    wards = json.loads((DATA / "wards.json").read_text(encoding="utf-8"))
    mapping = old_to_new(wards["new_wards"])
    streets = [s for s in wards["streets"] if s.get("price_band")]  # chỉ các phố có khoảng giá mẫu

    kinds = ["Phòng trọ", "Phòng khép kín", "CCMN", "Studio mini", "Phòng gác xép"]
    vibes = [
        "ngõ yên tĩnh, an ninh tốt",
        "gần chợ, tiện đi lại",
        "nhà mới sửa, sạch sẽ",
        "có khoá vân tay, camera",
        "chủ nhà thân thiện, ít quy định",
        "phòng nhiều ánh sáng",
        "gần bến xe buýt",
    ]
    rooms = []
    for i in range(1, N_ROOMS + 1):
        s = rng.choice(streets)
        lo, hi = s["price_band"]
        area = round(rng.uniform(12, 34), 1)
        # Phòng rộng hơn thì đắt hơn trong khoảng giá của tuyến phố
        frac = min(1.0, max(0.0, (area - 12) / 22 * 0.7 + rng.uniform(-0.15, 0.3)))
        price = round_price(lo + (hi - lo) * frac)

        amenities = [a for a, p in [
            ("dieu_hoa", 0.7), ("nong_lanh", 0.85), ("wc_rieng", 0.75), ("gac_xep", 0.3),
            ("ban_cong", 0.25), ("bep", 0.45), ("may_giat", 0.35), ("thang_may", 0.2),
            ("cho_de_xe", 0.8), ("wifi", 0.85), ("cua_so", 0.6), ("noi_that", 0.5),
        ] if rng.random() < p]
        conf_roll = rng.random()
        confidence = "verified" if conf_roll < 0.6 else ("approximate" if conf_roll < 0.9 else "unknown")
        jitter = 0.0018 if confidence == "verified" else 0.0035
        lat = round(s["lat"] + rng.uniform(-jitter, jitter), 6) if confidence != "unknown" else None
        lon = round(s["lon"] + rng.uniform(-jitter, jitter), 6) if confidence != "unknown" else None
        alley = f"Ngõ {rng.randint(2, 320)}" if rng.random() < 0.8 else f"Số {rng.randint(1, 250)}"
        gender = rng.choices(["any", "nam", "nu"], weights=[74, 12, 14])[0]
        kind = "Phòng gác xép" if "gac_xep" in amenities and rng.random() < 0.5 else rng.choice(kinds[:4])
        if kind in ("Phòng khép kín", "CCMN", "Studio mini") and "wc_rieng" not in amenities:
            amenities.append("wc_rieng")
        khep_kin = "wc_rieng" in amenities
        vibe = rng.choice(vibes)
        area_txt = f"{area:g}".replace(".", ",")
        title = f"{kind} {area_txt}m² {s['street']}"
        if gender != "any":
            title += f" (cho {'nam' if gender == 'nam' else 'nữ'})"

        rooms.append({
            "id": f"HBT-{i:03d}",
            "title": title,
            "address": f"{alley} {s['street']}, phường {mapping[s['old_ward']]}, Hà Nội",
            "street": s["street"],
            "old_ward": s["old_ward"],
            "ward": mapping[s["old_ward"]],
            "lat": lat,
            "lon": lon,
            "location_confidence": confidence,
            "price": price,
            "area_m2": area,
            "deposit_months": rng.choice([1, 1, 1, 2]),
            "electricity_price": rng.choice([3500, 3800, 4000]),
            "water_fee_per_person": rng.choice([80_000, 100_000, 120_000]),
            "internet_fee": rng.choice([0, 50_000, 80_000, 100_000]),
            "service_fee": rng.choice([0, 50_000, 100_000, 150_000]),
            "parking_fee_per_vehicle": rng.choice([0, 50_000, 100_000]),
            "amenities": amenities,
            "khep_kin": khep_kin,
            "shared_owner": rng.random() < 0.35,
            "free_hours": rng.random() < 0.6,
            "pets_allowed": rng.random() < 0.15,
            "gender_policy": gender,
            "max_occupants": 1 if area < 15 else rng.choice([2, 2, 3]),
            "floor": rng.randint(1, 6),
            "posted_days_ago": rng.randint(0, 45),
            "description": f"{kind} {area_txt}m², {vibe}. Cách đầu ngõ khoảng {rng.randint(20, 200)}m.",
            "contact": "09xx.xxx.xxx (dữ liệu demo)",
            "is_demo": True,
        })

    out = DATA / "rooms.json"
    import sys

    if out.exists() and "--force" not in sys.argv:
        current = json.loads(out.read_text(encoding="utf-8"))
        if any(not r.get("is_demo", True) for r in current):
            sys.exit("data/rooms.json đang chứa dữ liệu thật. Không ghi đè. Thêm --force nếu thật sự muốn.")
    out.write_text(json.dumps(rooms, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Đã sinh {len(rooms)} phòng mẫu -> {out}")


if __name__ == "__main__":
    main()
