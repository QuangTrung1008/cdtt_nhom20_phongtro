"""Kiểm thử tổng tiền ước tính mỗi tháng trên từng phòng."""
from app.agent import RoomAgent
from app.data_store import get_store
from app.ranking import estimate_monthly_cost


def test_estimate_has_range_around_total():
    store = get_store()
    for room in store.rooms:
        c = estimate_monthly_cost(room, occupants=2)
        assert c["total_low"] <= c["total"] <= c["total_high"]
        assert c["total"] == c["rent"] + c["electricity"] + c["water"] + c["internet"] + c["service"] + c["parking"]
        assert c["per_person"] == c["total"] // 2


def test_fixed_kwh_gives_single_value():
    room = get_store().rooms[0]
    c = estimate_monthly_cost(room, occupants=1, kwh=120)
    assert c["total_low"] == c["total"] == c["total_high"]


def test_estimated_items_follow_unknown_fields():
    for room in get_store().rooms:
        items = estimate_monthly_cost(room)["estimated_items"]
        assert set(items) == {k for k in ("electricity_price", "water") if k in room.unknown}


def test_cards_and_answers_show_monthly_total():
    agent = RoomAgent()
    body = agent.handle("cost-a", "Mình học Bách khoa, tìm phòng dưới 4 triệu")
    room = body["rooms"][0]
    assert room["monthly_total"] == room["monthly_cost"]["total"]
    assert room["monthly_total_range"] == [room["monthly_cost"]["total_low"], room["monthly_cost"]["total_high"]]
    assert "tổng ước tính" in body["answer"]
    nxt = agent.handle("cost-a", "xem thêm")
    assert "tổng ước tính" in nxt["answer"]
    guard = next(s for s in nxt["trace"]["spans"] if s["name"] == "guard_output")
    assert not guard["attrs"]["triggered"]


def test_shared_room_answer_mentions_per_person():
    body = RoomAgent().handle("cost-b", "học Kinh tế Quốc dân, ở ghép 2 người, dưới 5 triệu")
    assert "/người" in body["answer"]
