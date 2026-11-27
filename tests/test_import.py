"""Kiểm thử script nhập dữ liệu thật từ Google Sheet (scripts/import_sheet.py) và cách xử lý thông tin thiếu."""
import json

from openpyxl import Workbook

from app.data_store import get_store, strip_accents
from app.models import Room, StudentProfile
from app.ranking import check_hard_constraints, estimate_monthly_cost
from scripts import import_sheet as imp


def test_parse_helpers():
    assert imp.parse_price("3.500.000") == 3_500_000
    assert imp.parse_price("4.850.000 đ/tháng") == 4_850_000
    assert imp.parse_price("3,300,000") == 3_300_000
    assert imp.parse_price(3300000.0) == 3_300_000
    assert imp.parse_electricity("4,2k/số") == 4200
    assert imp.parse_electricity("Điện: 4k2/số") == 4200
    assert imp.parse_electricity("3k8/số") == 3800
    assert imp.parse_electricity("Giá nhà nước") is None
    assert imp.parse_water("35k/ mét khối") == {"per_m3": 35_000}
    assert imp.parse_water("100k/ người/ tháng") == {"per_person": 100_000}
    assert imp.parse_water("nằm trong dịch vụ chung") == {"included": True}
    assert imp.parse_deposit("Cọc 1,5 - Đóng 1") == 1.5
    assert imp.parse_deposit("1 cọc 2, HĐ 12 tháng") == 2
    assert imp.normalize_phone("394282846") == "0394282846"
    assert imp.normalize_phone("Xem trong tin") == ""


def test_parse_services_splits_room_and_person_fees():
    s = imp.parse_services("Dịch vụ 150k/ng (Máy giặt 50k/1ng,thang máy 50k/1 người)\nmạng 100k/1 phòng\n• Xe điện 120k")
    assert s == {"internet_room": 100_000, "per_person": 150_000, "per_room": 0}  # không cộng trùng phần trong ngoặc, bỏ phí xe


def test_locate_streets_and_outside_area():
    assert imp.locate("Số 9 ngách 23 ngõ Tân Lạc, Đại La")["ward"] == "Bạch Mai"
    assert imp.locate("1395 Giải Phóng, Hà Nội")["ward"] == imp.OUTSIDE_WARD
    out = imp.locate("Ngõ 1 Bùi Xương Trạch, Hà Nội")
    assert out["ward"] == imp.OUTSIDE_WARD and out["lat"] is None  # không gán toạ độ giả


def test_build_room_from_sheet_row(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Thử"
    ws.append(["STT", "Địa chỉ", "Số phòng", "Giá phòng", "Diện tích", "Tiền điện", "Tiền nước", "Dịch vụ khác",
               "Nội thất", "Mô tả khác", "Ghi chú", "SĐT Liên hệ", "Vĩ độ", "Kinh độ"])
    ws.append([1, "Ngõ 40 Tạ Quang Bửu", 302, "3.000.000", "20m2", "4k/số", "100k/người", "Mạng 100k/phòng",
               "Điều hòa, nóng lạnh, vệ sinh khép kín", "Không chung chủ", "Có nuôi pet", "0912 345 678", 21.0021, 105.8478])
    path = tmp_path / "t.xlsx"
    wb.save(path)
    rows = list(imp.read_rows(path))
    room, why = imp.build_room(rows[0][2], rows[0][0], rows[0][1])
    assert why == "" and room["price"] == 3_000_000 and room["area_m2"] == 20
    assert room["location_confidence"] == "verified" and room["floor"] == 3
    assert room["khep_kin"] is True and room["shared_owner"] is False and room["pets_allowed"] is True
    assert {"dieu_hoa", "nong_lanh", "wc_rieng"} <= set(room["amenities"]) and room["contact"] == "0912345678"
    room["id"] = "HBT-001"
    Room.model_validate(room)


def test_unknown_field_never_counts_as_satisfied():
    store = get_store()
    base = store.rooms[0].model_dump()
    room = Room.model_validate({**base, "pets_allowed": None, "shared_owner": None, "area_m2": None})
    p = StudentProfile(has_pet=True, no_shared_owner=True, min_area=15)
    assert {"has_pet", "no_shared_owner", "min_area"} <= set(check_hard_constraints(room, p, store))


def test_water_per_m3_and_per_person_fees_in_cost():
    base = get_store().rooms[0].model_dump()
    room = Room.model_validate({**base, "water_price_per_m3": 35_000, "water_fee_per_person": 0, "fees_per_person": 150_000,
                                "service_fee": 0, "internet_fee": 0, "parking_fee_per_vehicle": 0})
    c = estimate_monthly_cost(room, occupants=2)
    assert c["water"] == 35_000 * 4 * 2 and c["service"] == 300_000


def test_rooms_json_is_real_data():
    rooms = json.loads((imp.DATA / "rooms.json").read_text(encoding="utf-8"))
    assert rooms and not any(r.get("is_demo", True) for r in rooms)
    assert not get_store().is_demo
    assert all(strip_accents(r["ward"]) for r in rooms)
