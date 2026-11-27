"""Tầng công cụ: định nghĩa một lần, dùng ở hai nơi.
- Agent gọi trực tiếp trong tiến trình (nhanh, dễ trace).
- mcp_server.py công bố cùng bộ tool qua giao thức MCP cho client bên ngoài (Claude Desktop, MCP Inspector...).

Guardrail cấp công cụ: mọi tham số được kiểm tra bằng Pydantic (kiểu, giới hạn giá trị) trước khi chạy,
chỉ các tool trong REGISTRY mới được gọi, và kết quả luôn là dữ liệu có cấu trúc (không có văn bản tự do).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from pydantic import BaseModel, Field, ValidationError

from .data_store import get_store
from .models import AMENITIES, PRIORITY_LABELS, RankedRoom, StudentProfile
from .rag import get_kb
from .ranking import estimate_monthly_cost, rank_all, suggest_relaxation


# ---------- Tham số ----------
class SearchRoomsArgs(BaseModel):
    campus_id: Optional[str] = Field(None, description="hust | neu | huce")
    max_price: Optional[int] = Field(None, ge=300_000, le=30_000_000, description="Ngân sách tối đa, VND/tháng")
    min_price: Optional[int] = Field(None, ge=0, le=30_000_000)
    max_distance_km: Optional[float] = Field(None, gt=0, le=10)
    wards: Optional[list[str]] = Field(None, description="Tên phường mới: Bạch Mai | Hai Bà Trưng | Vĩnh Tuy")
    required_amenities: Optional[list[str]] = Field(None, description=f"Mã tiện ích: {', '.join(AMENITIES)}")
    nice_to_have: Optional[list[str]] = None
    gender: Optional[str] = Field(None, pattern="^(nam|nu)$")
    has_pet: Optional[bool] = None
    occupants: Optional[int] = Field(None, ge=1, le=6)
    min_area: Optional[float] = Field(None, gt=0, le=200)
    khep_kin: Optional[bool] = None
    no_shared_owner: Optional[bool] = None
    free_hours: Optional[bool] = None
    budget_includes_utilities: Optional[bool] = None
    priority: Optional[str] = Field(None, pattern="^(can_bang|gan_truong|gia_re|rong_rai)$")
    limit: int = Field(5, ge=1, le=10)


class RoomIdArgs(BaseModel):
    room_id: str = Field(..., pattern=r"^HBT-\d{3}$")


class CostArgs(BaseModel):
    room_id: str = Field(..., pattern=r"^HBT-\d{3}$")
    occupants: int = Field(1, ge=1, le=6)
    kwh_per_month: Optional[int] = Field(None, ge=0, le=2000)


class DistanceArgs(BaseModel):
    room_id: str = Field(..., pattern=r"^HBT-\d{3}$")
    campus_id: str = Field(..., pattern="^(hust|neu|huce)$")


class TextArgs(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)


class KnowledgeArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    k: int = Field(3, ge=1, le=5)


class CompareArgs(BaseModel):
    room_ids: list[str] = Field(..., min_length=2, max_length=3)
    occupants: int = Field(1, ge=1, le=6)


class EmptyArgs(BaseModel):
    pass


# ---------- Định dạng kết quả ----------
def compact_room(r: RankedRoom) -> dict:
    room = r.room
    return {
        "id": room.id, "title": room.title, "address": room.address,
        "ward": room.ward, "old_ward": room.old_ward, "price": room.price, "area_m2": room.area_m2,
        "distance_km": r.distance_km, "location_confidence": room.location_confidence,
        "monthly_total": r.monthly_cost["total"], "per_person": r.monthly_cost["per_person"],
        "monthly_total_range": [r.monthly_cost["total_low"], r.monthly_cost["total_high"]],
        "amenities": [AMENITIES[a] for a in room.amenities], "score": r.score,
        "match_reasons": r.match_reasons, "caveats": r.caveats,
    }


def _normalize_wards(wards: list[str]) -> list[str]:
    """LLM có thể truyền tên phường cũ hoặc tên phố -> quy về tên phường mới."""
    store = get_store()
    out = []
    for w in wards:
        if w in store.new_wards:
            out.append(w)
        else:
            out += store.normalize_location(f"phường {w}")["wards"] or store.normalize_location(w)["wards"]
    return list(dict.fromkeys(out))


def _profile_from(args: dict, base: StudentProfile | None) -> StudentProfile:
    update = {k: v for k, v in args.items() if k != "limit" and v is not None}
    if update.get("wards"):
        update["wards"] = _normalize_wards(update["wards"])
    if update.get("required_amenities"):
        update["required_amenities"] = [a for a in update["required_amenities"] if a in AMENITIES]
    if update.get("nice_to_have"):
        update["nice_to_have"] = [a for a in update["nice_to_have"] if a in AMENITIES]
    return (base or StudentProfile()).merge(update)


# ---------- Cài đặt tool ----------
def search_rooms(args: SearchRoomsArgs, base: StudentProfile | None = None) -> dict:
    store = get_store()
    profile = _profile_from(args.model_dump(), base)
    all_ranked = rank_all(profile, store)
    ranked, total = all_ranked[:args.limit], len(all_ranked)
    return {
        "total_matches": total,
        "applied_profile": profile.model_dump(exclude_defaults=True),
        "priority": PRIORITY_LABELS[profile.priority],
        "rooms": [compact_room(r) for r in ranked],
        "_ranked": ranked,  # dùng nội bộ cho UI, bị loại khi gửi cho LLM/MCP
        "_all_ranked": all_ranked,  # toàn bộ kết quả để phân trang; LLM chỉ thấy `limit` phòng đầu
    }


def get_room_detail(args: RoomIdArgs, base: StudentProfile | None = None) -> dict:
    store = get_store()
    room = store.rooms_by_id.get(args.room_id)
    if room is None:
        return {"error": f"Không có phòng {args.room_id} trong dữ liệu"}
    data = room.model_dump()
    data["amenities"] = [AMENITIES[a] for a in room.amenities]
    data["distances_km"] = {c.short_name: store.distance_km(room, c.id) for c in store.campuses}
    return data


def estimate_cost(args: CostArgs, base: StudentProfile | None = None) -> dict:
    room = get_store().rooms_by_id.get(args.room_id)
    if room is None:
        return {"error": f"Không có phòng {args.room_id} trong dữ liệu"}
    return {"room_id": room.id, **estimate_monthly_cost(room, args.occupants, args.kwh_per_month)}


def distance_to_campus(args: DistanceArgs, base: StudentProfile | None = None) -> dict:
    store = get_store()
    room = store.rooms_by_id.get(args.room_id)
    if room is None:
        return {"error": f"Không có phòng {args.room_id} trong dữ liệu"}
    d = store.distance_km(room, args.campus_id)
    return {"room_id": room.id, "campus": store.campuses_by_id[args.campus_id].name, "distance_km": d,
            "method": "đường chim bay (Haversine)", "location_confidence": room.location_confidence}


def normalize_location(args: TextArgs, base: StudentProfile | None = None) -> dict:
    return get_store().normalize_location(args.text)


def list_campuses(args: EmptyArgs, base: StudentProfile | None = None) -> dict:
    return {"campuses": [c.model_dump(exclude={"aliases"}) for c in get_store().campuses]}


def search_knowledge(args: KnowledgeArgs, base: StudentProfile | None = None) -> dict:
    hits = get_kb().search(args.query, k=args.k)
    return {"results": hits, "note": "Chỉ trả lời dựa trên các đoạn này; nếu rỗng thì nói không có thông tin."}


def relax_constraints(args: SearchRoomsArgs, base: StudentProfile | None = None) -> dict:
    profile = _profile_from(args.model_dump(), base)
    return {"suggestions": suggest_relaxation(profile, get_store())}


def compare_rooms(args: CompareArgs, base: StudentProfile | None = None) -> dict:
    store = get_store()
    rows = []
    campus = base.campus_id if base else None
    for rid in args.room_ids:
        room = store.rooms_by_id.get(rid.upper())
        if room is None:
            rows.append({"id": rid, "error": "không tồn tại"})
            continue
        cost = estimate_monthly_cost(room, args.occupants)
        rows.append({
            "id": room.id, "title": room.title, "price": room.price, "area_m2": room.area_m2,
            "monthly_total": cost["total"], "per_person": cost["per_person"],
            "distance_km": store.distance_km(room, campus) if campus else None,
            "amenities": [AMENITIES[a] for a in room.amenities], "khep_kin": room.khep_kin,
            "shared_owner": room.shared_owner, "free_hours": room.free_hours, "deposit_months": room.deposit_months,
        })
    return {"rooms": rows}


@dataclass
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    fn: Callable[[Any, StudentProfile | None], dict]

    def openai_schema(self) -> dict:
        schema = self.args_model.model_json_schema()
        schema.pop("title", None)
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": schema}}


REGISTRY: dict[str, Tool] = {t.name: t for t in [
    Tool("search_rooms", "Tìm và xếp hạng phòng trọ ở Hai Bà Trưng theo tiêu chí. Hồ sơ hiện tại của sinh viên "
         "được tự động áp dụng; chỉ truyền tham số khi muốn thay đổi.", SearchRoomsArgs, search_rooms),
    Tool("get_room_detail", "Xem chi tiết một phòng theo mã (VD HBT-012).", RoomIdArgs, get_room_detail),
    Tool("estimate_monthly_cost", "Ước tính tổng chi phí hằng tháng (phòng, điện, nước, mạng, dịch vụ, gửi xe).",
         CostArgs, estimate_cost),
    Tool("distance_to_campus", "Tính khoảng cách đường chim bay từ phòng tới trường.", DistanceArgs, distance_to_campus),
    Tool("normalize_location", "Chuẩn hoá địa danh: trường, phố, phường cũ -> phường mới.", TextArgs, normalize_location),
    Tool("list_campuses", "Liệt kê các trường hỗ trợ trong khu vực.", EmptyArgs, list_campuses),
    Tool("search_knowledge", "Tra cứu kinh nghiệm thuê trọ (đặt cọc, hợp đồng, lừa đảo, tạm trú, chi phí, khu vực).",
         KnowledgeArgs, search_knowledge),
    Tool("suggest_relaxation", "Khi không có phòng phù hợp: thử nới từng tiêu chí và cho biết số phòng thu được.",
         SearchRoomsArgs, relax_constraints),
    Tool("compare_rooms", "So sánh 2-3 phòng theo giá, chi phí, diện tích, khoảng cách, tiện ích.", CompareArgs, compare_rooms),
]}


def public_result(result: dict) -> dict:
    """Bỏ các trường nội bộ (bắt đầu bằng _) trước khi gửi cho LLM hoặc client MCP."""
    return {k: v for k, v in result.items() if not k.startswith("_")}


def execute_tool(name: str, raw_args: dict | None, base: StudentProfile | None = None) -> dict:
    tool = REGISTRY.get(name)
    if tool is None:
        return {"error": f"Tool '{name}' không tồn tại", "allowed": list(REGISTRY)}
    try:
        args = tool.args_model.model_validate(raw_args or {})
    except ValidationError as exc:
        return {"error": "Tham số không hợp lệ", "details": exc.errors(include_url=False, include_context=False)}
    return tool.fn(args, base)
