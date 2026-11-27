"""FastAPI: phục vụ giao diện web và các API cho agent."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .agent import RoomAgent, profile_chips, sessions, apply_removals
from .config import STATIC_DIR, settings
from .data_store import get_store
from .models import ChatRequest, ProfilePatch, StudentProfile
from .observability import trace_store
from .ranking import RELAX_LABELS, _relax
from .tools import get_room_detail, RoomIdArgs

app = FastAPI(title="Trợ lý tìm trọ Hai Bà Trưng", version="1.0.0")
agent = RoomAgent()
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "mode": agent.mode, "model": settings.llm_model if agent.mode == "llm" else None,
            "rooms": len(get_store().rooms), "is_demo": get_store().is_demo}


@app.post("/api/chat")
def chat(req: ChatRequest) -> dict:
    return agent.handle(req.session_id, req.message)


@app.get("/api/results/{session_id}")
def results(session_id: str, page: int = Query(1, ge=1, le=1000), page_size: int | None = Query(None, ge=1, le=20)) -> dict:
    """Một trang kết quả của lần tìm gần nhất. Không gọi LLM nên chuyển trang gần như tức thì.
    Nếu hồ sơ đã đổi từ lần tìm trước, danh sách được xếp hạng lại (refreshed = true)."""
    data = agent.results_page(session_id, page, page_size)
    if data is None:
        raise HTTPException(404, "Phiên này chưa tìm phòng nào. Gửi nhu cầu qua /api/chat trước.")
    return data


@app.get("/api/profile/{session_id}")
def get_profile(session_id: str) -> dict:
    p = sessions.get(session_id).profile
    return {"profile": p.model_dump(), "profile_chips": profile_chips(p, get_store())}


@app.patch("/api/profile/{session_id}")
def patch_profile(session_id: str, patch: ProfilePatch) -> dict:
    s = sessions.get(session_id)
    try:
        s.profile = apply_removals(s.profile.merge(patch.set), patch.remove)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"profile": s.profile.model_dump(), "profile_chips": profile_chips(s.profile, get_store())}


@app.post("/api/relax/{session_id}")
def relax(session_id: str, body: dict) -> dict:
    """Áp dụng một gợi ý nới tiêu chí (VD tăng ngân sách 500k) trực tiếp vào hồ sơ."""
    s = sessions.get(session_id)
    data = s.profile.model_dump()
    for key in body.get("constraints", []):
        if key in RELAX_LABELS and data.get(key) not in (None, [], False):
            data = _relax(data, key)
    s.profile = StudentProfile.model_validate(data)
    return {"profile": s.profile.model_dump(), "profile_chips": profile_chips(s.profile, get_store())}


@app.post("/api/reset/{session_id}")
def reset(session_id: str) -> dict:
    sessions.reset(session_id)
    return {"ok": True, "profile": StudentProfile().model_dump()}


@app.get("/api/campuses")
def campuses() -> list[dict]:
    return [c.model_dump(exclude={"aliases"}) for c in get_store().campuses]


@app.get("/api/rooms/{room_id}")
def room(room_id: str) -> dict:
    try:
        data = get_room_detail(RoomIdArgs(room_id=room_id.upper()))
    except ValueError as exc:
        raise HTTPException(422, "Mã phòng không hợp lệ") from exc
    if "error" in data:
        raise HTTPException(404, data["error"])
    return data


@app.get("/api/traces")
def traces(limit: int = 20) -> list[dict]:
    return list(trace_store.recent)[-limit:][::-1]


@app.get("/api/metrics")
def metrics() -> dict:
    return trace_store.metrics()
