"""Kiểm thử phân trang kết quả: bộ nhận lệnh, cắt trang, API và lệnh chuyển trang qua chat."""
import pytest
from fastapi.testclient import TestClient

from app.agent import RoomAgent, sessions
from app.data_store import get_store
from app.main import app
from app.models import StudentProfile
from app.nlp_vi import parse_page_command
from app.ranking import check_hard_constraints, page_slice

client = TestClient(app)
SEARCH = "Mình học Bách khoa, tìm phòng dưới 5 triệu"


@pytest.mark.parametrize("text,expected", [
    ("xem thêm", "next"), ("Xem thêm!", "next"), ("trang sau", "next"), ("trang tiếp theo nhé", "next"),
    ("còn phòng nào nữa không", "next"), ("tiếp", "next"), ("trang trước", "prev"),
    ("quay lại trang trước", "prev"), ("cho mình xem trang 3", 3), ("sang trang 12 nhé", 12),
    # Câu có thêm tiêu chí hoặc số tiền KHÔNG phải lệnh chuyển trang
    ("xem thêm phòng có điều hoà", None), ("thêm điều hoà", None), ("trang 3 triệu", None),
    ("tìm thêm phòng gần NEU", None), ("Mình học Bách khoa", None),
])
def test_parse_page_command(text, expected):
    assert parse_page_command(text) == expected


def test_page_slice_bounds():
    items = list(range(13))
    assert page_slice(items, 1, 6) == ([0, 1, 2, 3, 4, 5], {"page": 1, "total_pages": 3, "page_size": 6, "total_matches": 13})
    assert page_slice(items, 3, 6)[0] == [12]
    assert page_slice(items, 99, 6)[1]["page"] == 3   # quá trang cuối -> trang cuối
    assert page_slice(items, 0, 6)[1]["page"] == 1    # nhỏ hơn 1 -> trang đầu
    assert page_slice([], 1, 6) == ([], {"page": 1, "total_pages": 1, "page_size": 6, "total_matches": 0})


def _ids(rooms):
    return [r["id"] for r in rooms]


def _satisfies(rooms, profile):
    store, p = get_store(), StudentProfile.model_validate(profile)
    return all(not check_hard_constraints(store.rooms_by_id[r["id"]], p, store) for r in rooms)


def test_chat_returns_first_page_of_all_results():
    body = client.post("/api/chat", json={"session_id": "pg-a", "message": SEARCH}).json()
    page = body["page"]
    assert page["page"] == 1 and page["total_matches"] == body["total_matches"]
    assert page["total_pages"] > 1 and len(body["rooms"]) == page["page_size"]


def test_results_endpoint_pages_are_distinct_and_valid():
    first = client.post("/api/chat", json={"session_id": "pg-b", "message": SEARCH}).json()
    second = client.get("/api/results/pg-b?page=2").json()
    assert second["page"] == 2 and not second["refreshed"]
    assert not set(_ids(first["rooms"])) & set(_ids(second["rooms"]))
    assert _satisfies(second["rooms"], first["profile"])
    last = client.get(f"/api/results/pg-b?page={second['total_pages'] + 5}").json()
    assert last["page"] == second["total_pages"] and last["rooms"]
    # Phòng ở các trang đã xem được guardrail đầu ra chấp nhận ở các lượt sau
    assert set(_ids(second["rooms"])) <= sessions.get("pg-b").shown_ids


def test_results_endpoint_errors():
    assert client.get("/api/results/chua-tim-lan-nao").status_code == 404
    client.post("/api/chat", json={"session_id": "pg-c", "message": SEARCH})
    assert client.get("/api/results/pg-c?page=0").status_code == 422
    assert client.get("/api/results/pg-c?page_size=50").status_code == 422


def test_results_refresh_when_profile_changes():
    client.post("/api/chat", json={"session_id": "pg-d", "message": SEARCH})
    before = client.get("/api/results/pg-d").json()["total_matches"]
    client.patch("/api/profile/pg-d", json={"set": {"max_price": 3_000_000}})
    after = client.get("/api/results/pg-d?page=2").json()
    assert after["refreshed"] and after["total_matches"] < before
    assert _satisfies(after["rooms"], client.get("/api/profile/pg-d").json()["profile"])


def test_page_commands_in_chat_skip_llm_and_pass_guardrail():
    agent = RoomAgent()
    first = agent.handle("pg-e", SEARCH)
    nxt = agent.handle("pg-e", "xem thêm")
    assert nxt["page"]["page"] == 2 and not set(_ids(first["rooms"])) & set(_ids(nxt["rooms"]))
    spans = {s["name"]: s for s in nxt["trace"]["spans"]}
    assert "page" in spans and "understand.rule" not in spans
    assert not spans["guard_output"]["attrs"]["triggered"]
    assert all(rid in nxt["answer"] for rid in _ids(nxt["rooms"]))
    assert agent.handle("pg-e", "trang trước")["page"]["page"] == 1
    end = agent.handle("pg-e", "trang 999")
    assert end["page"]["page"] == end["page"]["total_pages"] and "trang cuối" in end["answer"]


def test_page_command_without_search():
    body = RoomAgent().handle("pg-f", "xem thêm")
    assert body["page"] is None and "chưa có danh sách" in body["answer"]
