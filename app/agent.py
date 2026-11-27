"""Workflow agent tìm trọ.

Luồng xử lý (mỗi bước là một span trong trace):

  guard_input -> understand -> guard_scope -> update_profile -> route
     -> [clarify | answer_smalltalk | act] -> respond -> guard_output -> trả về

- act: ở chế độ LLM, model tự chọn tool (function calling, tối đa MAX_TOOL_STEPS bước);
       ở chế độ quy tắc, planner xác định gọi tool theo ý định.
- Mọi quyết định "phòng nào đạt tiêu chí" nằm trong tool (code xác định), LLM chỉ chọn tool và diễn giải.
- LLM lỗi ở bất kỳ bước nào -> tự lùi về chế độ quy tắc (graceful degradation), có ghi lại trong trace.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field

from pydantic import ValidationError

from .config import settings
from .data_store import get_store
from .guardrails import check_input, check_output
from .llm import LLMClient, LLMError
from .models import AMENITIES, PRIORITY_LABELS, StudentProfile
from .nlp_vi import extract, parse_page_command
from .observability import Trace, trace_store
from .prompts import agent_system, extract_system
from .ranking import fmt_num, fmt_vnd, page_slice, rank_all
from .tools import REGISTRY, compact_room, execute_tool, public_result

HELP_TEXT = (
    "Chào bạn! Mình giúp sinh viên tìm phòng trọ quanh Bách khoa, Xây dựng, Kinh tế Quốc dân và khu Hai Bà Trưng. "
    "Bạn cứ nói nhu cầu theo cách tự nhiên, ví dụ: \"Mình học Bách khoa, tìm phòng dưới 3 triệu, đi bộ được, "
    "có điều hoà và không chung chủ\". Mình cũng trả lời các câu hỏi về đặt cọc, hợp đồng, tạm trú."
)


def off_topic_message(label: str | None) -> str:
    topic = f"về {label}" if label else "này"
    return (f"Mình là trợ lý tìm phòng trọ khu Hai Bà Trưng nên không trả lời câu hỏi {topic}. "
            "Mình có thể giúp bạn tìm phòng theo ngân sách, trường học, tiện ích, hoặc giải đáp về đặt cọc, "
            "hợp đồng, tạm trú, chi phí ở trọ. Bạn đang cần tìm phòng thế nào?")


@dataclass
class Session:
    profile: StudentProfile = field(default_factory=StudentProfile)
    history: list[dict] = field(default_factory=list)
    shown_ids: set[str] = field(default_factory=set)
    turns: int = 0
    # Phân trang: toàn bộ kết quả của lần tìm gần nhất (None = chưa tìm lần nào)
    results: list | None = None
    results_key: str | None = None  # ảnh chụp hồ sơ lúc tìm, để biết kết quả đã cũ chưa
    page: int = 1
    page_size: int = settings.results_page_size


def profile_key(p: StudentProfile) -> str:
    return json.dumps(p.model_dump(), sort_keys=True, ensure_ascii=False, default=str)


def room_card(r) -> dict:
    """Dữ liệu một thẻ phòng cho giao diện."""
    return {**compact_room(r), "lat": r.room.lat, "lon": r.room.lon, "monthly_cost": r.monthly_cost,
            "deposit_months": r.room.deposit_months, "description": r.room.description,
            "contact": r.room.contact, "unknown": r.room.unknown, "is_demo": r.room.is_demo}


class SessionStore:
    def __init__(self) -> None:
        self._data: dict[str, Session] = {}
        self._lock = threading.Lock()

    def get(self, sid: str) -> Session:
        with self._lock:
            return self._data.setdefault(sid, Session())

    def reset(self, sid: str) -> None:
        with self._lock:
            self._data.pop(sid, None)


sessions = SessionStore()


def apply_removals(profile: StudentProfile, removals: list[str]) -> StudentProfile:
    data = profile.model_dump()
    defaults = StudentProfile().model_dump()
    for item in removals:
        if item.startswith("amenity:"):
            key = item.split(":", 1)[1]
            data["required_amenities"] = [a for a in data["required_amenities"] if a != key]
            data["nice_to_have"] = [a for a in data["nice_to_have"] if a != key]
            if key == "wc_rieng":
                data["khep_kin"] = None
        elif item.startswith("ward:"):
            data["wards"] = [w for w in data["wards"] if w != item.split(":", 1)[1]]
        elif item in data:
            data[item] = defaults[item]
            if item == "campus_id":
                data["max_distance_km"] = None
    return StudentProfile.model_validate(data)


def _collect_amounts(obj, out: set[int]) -> None:
    """Gom mọi con số tiền trong kết quả tool để guardrail đầu ra đối chiếu."""
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_amounts(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_amounts(v, out)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool) and obj >= 1000:
        out.add(int(obj))


def _total_phrase(cost: dict) -> str:
    """'tổng ước tính ~3,54 triệu/tháng' (kèm 'mỗi người' khi ở ghép)."""
    out = f"tổng ước tính ~{fmt_vnd(cost['total'])}/tháng"
    if cost.get("occupants", 1) > 1:
        out += f" (~{fmt_vnd(cost['per_person'])}/người)"
    return out


def _area(v) -> str:
    return "chưa rõ diện tích" if v is None else f"{fmt_num(v)} m²"


def _tool_call_dict(tc) -> dict:
    """Chép lại tool call để gửi kèm lượt sau.

    Gemini 3.x trả thêm extra_content.google.thought_signature trong mỗi tool call và BẮT BUỘC
    phải gửi lại nguyên vẹn, nếu không API trả lỗi 400 "function call is missing a thought_signature".
    """
    d = {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
    extra = getattr(tc, "model_extra", None) or {}
    if extra.get("extra_content"):
        d["extra_content"] = extra["extra_content"]
    return d


class RoomAgent:
    def __init__(self, llm: LLMClient | None = None) -> None:
        self.store = get_store()
        self.llm = llm or LLMClient()

    @property
    def mode(self) -> str:
        return "llm" if self.llm.enabled else "rule"

    # ------------------------------------------------------------------ entry
    def handle(self, session_id: str, message: str) -> dict:
        trace = Trace(session_id, message)
        trace.tags["mode"] = self.mode
        session = sessions.get(session_id)
        session.turns += 1
        ctx: dict = {"tool_results": [], "ranked": [], "knowledge": [], "relax": [], "compare": None,
                     "detail": None, "total_matches": None, "searched": False}
        answer, clarifying = None, False

        # 1. Guardrail đầu vào
        with trace.span("guard_input", "guardrail", message) as sp:
            g = check_input(message)
            sp.attrs.update({"triggered": not g.allowed or bool(g.flags), "reason": g.reason, "flags": g.flags})
            sp.set_output({"allowed": g.allowed, "sanitized": g.text})
        if not g.allowed:
            return self._finish(trace, session, message, g.message, ctx, blocked=g.reason)
        text = g.text

        # 1b. Lệnh chuyển trang ("xem thêm", "trang 3"): xử lý bằng code, không gọi LLM
        cmd = parse_page_command(text)
        if cmd is not None:
            return self._page_turn(cmd, session, text, trace, ctx)

        # 2. Hiểu yêu cầu: trích xuất ý định + cập nhật hồ sơ
        parsed = self._understand(text, session, trace)

        # 3. Guardrail phạm vi địa lý
        with trace.span("guard_scope", "guardrail", parsed.get("out_of_scope")) as sp:
            out = parsed.get("out_of_scope") or []
            sp.attrs["triggered"] = bool(out)
        if out:
            answer = (f"Hiện mình chỉ hỗ trợ tìm trọ ở khu Hai Bà Trưng (quanh Bách khoa, Xây dựng, Kinh tế Quốc dân), "
                      f"chưa có dữ liệu cho khu {', '.join(out)}. Nếu bạn cân nhắc ở Hai Bà Trưng, "
                      "cho mình biết trường và ngân sách nhé.")
            return self._finish(trace, session, text, answer, ctx, blocked="out_of_scope")

        # 3b. Guardrail chủ đề: chỉ trả lời các vấn đề liên quan tới tìm và thuê phòng trọ
        with trace.span("guard_topic", "guardrail", parsed["intents"]) as sp:
            off = "off_topic" in parsed["intents"]
            sp.attrs.update({"triggered": off, "topic": parsed.get("off_topic_label")})
        if off:
            return self._finish(trace, session, text, off_topic_message(parsed.get("off_topic_label")), ctx,
                                blocked="off_topic")

        # 4. Cập nhật bộ nhớ hồ sơ (cá nhân hoá qua nhiều lượt)
        with trace.span("update_profile", "node", {"update": parsed["update"], "remove": parsed["remove"]}) as sp:
            before = session.profile.model_dump(exclude_defaults=True)
            try:
                profile = session.profile.merge(parsed["update"])
            except ValidationError as exc:
                sp.attrs["validation_error"] = str(exc)[:300]
                profile = session.profile
            session.profile = apply_removals(profile, parsed["remove"])
            sp.set_output({"before": before, "after": session.profile.model_dump(exclude_defaults=True)})

        # 5. Định tuyến
        intents = parsed["intents"]
        with trace.span("route", "node", intents) as sp:
            if intents == ["smalltalk"] or intents == ["unknown"]:
                route = "help"
            elif "search" in intents and session.profile.is_empty_for_search() and not {"knowledge", "compare", "room_detail"} & set(intents):
                route = "clarify"
            else:
                route = "act"
            sp.set_output(route)

        if route == "help":
            return self._finish(trace, session, text, HELP_TEXT, ctx, static=True)
        elif route == "clarify":
            clarifying = True
            answer = ("Để tìm phòng hợp với bạn, mình cần biết thêm: bạn học trường nào (hoặc muốn ở khu nào), "
                      "và ngân sách tối đa mỗi tháng khoảng bao nhiêu?")
        else:
            answer = self._act(text, intents, parsed, session, trace, ctx)

        return self._finish(trace, session, text, answer, ctx, clarifying=clarifying)

    # ------------------------------------------------------------ understand
    def _understand(self, text: str, session: Session, trace: Trace) -> dict:
        with trace.span("understand.rule", "node", text) as sp:
            rule = extract(text, self.store)
            sp.set_output({k: rule[k] for k in ("intents", "update", "remove", "out_of_scope")})
        if not self.llm.enabled:
            return rule
        try:
            msgs = [
                {"role": "system", "content": extract_system()},
                {"role": "user", "content": json.dumps({
                    "current_profile": session.profile.model_dump(exclude_defaults=True),
                    "recent_messages": [m["content"] for m in session.history[-4:] if m["role"] == "user"],
                    "message": text,
                }, ensure_ascii=False)},
            ]
            data = self.llm.json_call(msgs, trace, "understand.llm")
            update = {k: v for k, v in (data.get("update") or {}).items() if v is not None}
            StudentProfile().merge(update)  # kiểm tra hợp lệ; lỗi -> nhảy xuống except
            # Lai ghép: trường nào LLM bỏ sót mà quy tắc bắt được thì bổ sung
            for k, v in rule["update"].items():
                update.setdefault(k, v)
            intents = [i for i in (data.get("intents") or [])
                       if i in ("search", "knowledge", "compare", "room_detail", "smalltalk", "off_topic")]
            # Lạc đề chỉ khi cả hai cùng thấy không có tín hiệu thuê trọ; câu có tín hiệu thì bỏ nhãn off_topic
            if rule["domain_signal"] or (update and set(update) != set(rule["update"])):
                intents = [i for i in intents if i != "off_topic"]
            elif "off_topic" in rule["intents"]:
                intents = ["off_topic"]
            oos = data.get("out_of_scope_area")
            return {
                "intents": intents or rule["intents"],
                "update": update,
                "remove": list(dict.fromkeys([*(data.get("remove") or []), *rule["remove"]])),
                "out_of_scope": ([oos] if oos and not (update.get("campus_id") or update.get("wards")) else []) or rule["out_of_scope"],
                "room_ids": rule["room_ids"],
                "off_topic_label": rule["off_topic_label"],
            }
        except (LLMError, ValueError, ValidationError, TypeError) as exc:
            trace.tags["fallback"] = f"understand: {type(exc).__name__}"
            return rule

    # ------------------------------------------------------------------- act
    def _call_tool(self, name: str, args: dict, session: Session, trace: Trace, ctx: dict) -> dict:
        with trace.span(f"tool.{name}", "tool", args) as sp:
            result = execute_tool(name, args, base=session.profile)
            if "error" in result:
                sp.status, sp.error = "error", str(result["error"])
            pub = public_result(result)
            sp.set_output(pub)
            sp.attrs["result_size"] = len(pub.get("rooms", pub.get("results", [])) or [])
        ctx["tool_results"].append({"name": name, "result": pub})
        if name == "search_rooms" and "_ranked" in result:
            ctx["searched"] = True
            ctx["ranked"] = result["_ranked"]
            ctx["total_matches"] = result["total_matches"]
            session.results = result["_all_ranked"]
            session.results_key = profile_key(session.profile)
            session.page = 1
        elif name == "search_knowledge":
            ctx["knowledge"] += pub.get("results", [])
        elif name == "suggest_relaxation":
            ctx["relax"] = pub.get("suggestions", [])
        elif name == "compare_rooms":
            ctx["compare"] = pub
        elif name == "get_room_detail" and "error" not in pub:
            ctx["detail"] = pub
        return pub

    def _act(self, text: str, intents: list[str], parsed: dict, session: Session, trace: Trace, ctx: dict) -> str | None:
        answer = None
        # Ngắt mạch: LLM đã lỗi ở bước hiểu yêu cầu thì không gọi lại trong lượt này (tránh chờ timeout lần hai)
        if self.llm.enabled and not trace.tags.get("fallback"):
            try:
                answer = self._llm_agent(text, intents, session, trace, ctx)
            except LLMError as exc:
                trace.tags["fallback"] = f"agent: {exc}"[:200]
            except Exception as exc:  # lỗi ngoài dự kiến (VD phản hồi LLM sai cấu trúc): vẫn lùi về quy tắc
                trace.tags["fallback"] = f"agent (lỗi nội bộ): {type(exc).__name__}: {exc}"[:200]
                answer = None
        if answer is None:
            self._rule_plan(text, intents, parsed, session, trace, ctx)
        # Đảm bảo luôn có kết quả tìm kiếm khi người dùng đang tìm phòng
        if "search" in intents and not ctx["searched"]:
            self._call_tool("search_rooms", {}, session, trace, ctx)
            if ctx["total_matches"] == 0 and not ctx["relax"]:
                self._call_tool("suggest_relaxation", {}, session, trace, ctx)
        return answer

    def _rule_plan(self, text: str, intents: list[str], parsed: dict, session: Session, trace: Trace, ctx: dict) -> None:
        with trace.span("plan.rule", "node", intents) as sp:
            plan = []
            if "compare" in intents:
                plan.append(("compare_rooms", {"room_ids": parsed["room_ids"][:3], "occupants": session.profile.occupants}))
            elif "room_detail" in intents:
                plan.append(("get_room_detail", {"room_id": parsed["room_ids"][0]}))
            if "knowledge" in intents:
                plan.append(("search_knowledge", {"query": text}))
            if "search" in intents:
                plan.append(("search_rooms", {}))
            sp.set_output([p[0] for p in plan])
        for name, args in plan:
            self._call_tool(name, args, session, trace, ctx)
        if ctx["searched"] and ctx["total_matches"] == 0:
            self._call_tool("suggest_relaxation", {}, session, trace, ctx)

    def _llm_agent(self, text: str, intents: list[str], session: Session, trace: Trace, ctx: dict) -> str | None:
        tools = [t.openai_schema() for t in REGISTRY.values()]
        messages = [{"role": "system", "content": agent_system(session.profile.model_dump(exclude_defaults=True), intents)}]
        messages += session.history[-6:]
        messages.append({"role": "user", "content": text})
        for step in range(settings.max_tool_steps):
            msg = self.llm.chat(messages, trace, f"agent.step{step + 1}", tools=tools)
            if not msg.tool_calls:
                return (msg.content or "").strip() or None
            messages.append({
                "role": "assistant", "content": msg.content or None,
                "tool_calls": [_tool_call_dict(tc) for tc in msg.tool_calls],
            })
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {"_invalid": tc.function.arguments}
                result = self._call_tool(tc.function.name, args, session, trace, ctx)
                content = json.dumps(result, ensure_ascii=False, default=str)[:6000]
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": content})
        trace.tags["fallback"] = "agent: vượt quá số bước tool cho phép"
        return None

    # ---------------------------------------------------------------- paging
    def _fresh_results(self, session: Session) -> bool:
        """Hồ sơ đã đổi sau lần tìm trước (bấm bỏ nhãn, nới tiêu chí) -> xếp hạng lại. Trả về True nếu có làm mới."""
        if session.results is None or session.results_key == profile_key(session.profile):
            return False
        session.results = rank_all(session.profile, self.store)
        session.results_key = profile_key(session.profile)
        return True

    def results_page(self, session_id: str, page: int, page_size: int | None = None) -> dict | None:
        """Một trang kết quả cho giao diện (GET /api/results). Không gọi LLM."""
        session = sessions.get(session_id)
        if session.results is None:
            return None
        if page_size:
            session.page_size = page_size
        refreshed = self._fresh_results(session)
        rooms, info = page_slice(session.results, page, session.page_size)
        session.page = info["page"]
        session.shown_ids |= {r.room.id for r in rooms}
        return {**info, "refreshed": refreshed, "rooms": [room_card(r) for r in rooms]}

    def _page_turn(self, cmd, session: Session, text: str, trace: Trace, ctx: dict) -> dict:
        with trace.span("page", "node", cmd) as sp:
            if session.results is None:
                sp.set_output("no_results")
                answer = ("Bạn chưa có danh sách phòng nào để chuyển trang. Cho mình biết bạn học trường nào "
                          "và ngân sách khoảng bao nhiêu để mình tìm nhé.")
                return self._finish(trace, session, text, answer, ctx, static=True)
            refreshed = self._fresh_results(session)
            target = session.page + 1 if cmd == "next" else session.page - 1 if cmd == "prev" else int(cmd)
            if refreshed and cmd in ("next", "prev"):
                target = 1  # danh sách đã đổi theo hồ sơ mới -> bắt đầu lại từ trang đầu
            rooms, info = page_slice(session.results, target, session.page_size)
            session.page = info["page"]
            sp.attrs.update({"requested": target, **info, "refreshed": refreshed})
            ctx.update({"ranked": rooms, "page_rooms": rooms, "page_info": info,
                        "total_matches": info["total_matches"], "answer_source": "page"})
            answer = self._page_answer(target, info, rooms, session, refreshed)
            sp.set_output(answer)
        return self._finish(trace, session, text, answer, ctx)

    def _page_answer(self, target: int, info: dict, rooms: list, session: Session, refreshed: bool) -> str:
        n, page, pages = info["total_matches"], info["page"], info["total_pages"]
        if n == 0:
            return "Hiện chưa có phòng nào đạt đủ tiêu chí của bạn, nên không có trang nào để xem."
        lines = []
        if refreshed:
            lines.append("Hồ sơ của bạn đã thay đổi nên mình xếp hạng lại danh sách.")
        if target > pages:
            lines.append(f"Đây đã là trang cuối rồi (trang {pages}/{pages}).")
        elif target < 1:
            lines.append("Bạn đang ở trang đầu tiên rồi.")
        start = (page - 1) * info["page_size"] + 1
        lines.append(f"Trang {page}/{pages}, phòng {start} đến {start + len(rooms) - 1} trên {n} phòng phù hợp:")
        campus = self.store.campuses_by_id.get(session.profile.campus_id) if session.profile.campus_id else None
        for r in rooms:
            dist = (f", cách {campus.short_name} khoảng {str(r.distance_km).replace('.', ',')} km"
                    if campus and r.distance_km is not None else "")
            lines.append(f"- **{r.room.id}**: {r.room.title}, {fmt_vnd(r.room.price)}/tháng, "
                         f"{_total_phrase(r.monthly_cost)}{dist}.")
        if page < pages:
            lines.append("Gõ \"xem thêm\" để sang trang tiếp, hoặc \"trang N\" để tới một trang bất kỳ.")
        return "\n".join(lines)

    # --------------------------------------------------------------- respond
    def _followup_question(self, p: StudentProfile) -> str | None:
        if p.campus_id is None and not p.wards:
            names = ", ".join(c.short_name for c in self.store.campuses)
            return f"Bạn học trường nào ({names}) để mình tính khoảng cách giúp nhé?"
        if p.max_price is None:
            return "Ngân sách tối đa mỗi tháng của bạn khoảng bao nhiêu?"
        return None

    def _template_answer(self, session: Session, ctx: dict) -> str:
        p = session.profile
        parts: list[str] = []
        if ctx["detail"]:
            d = ctx["detail"]
            dist = ", ".join(f"{k} {str(v).replace('.', ',')} km" for k, v in d["distances_km"].items() if v is not None)
            parts.append(f"**{d['id']}**: {d['title']}, {d['address']}. Giá {fmt_vnd(d['price'])}/tháng, "
                         f"{_area(d['area_m2'])}, cọc {fmt_num(d['deposit_months'])} tháng. Tiện ích: {', '.join(d['amenities'])}. "
                         f"Khoảng cách: {dist or 'chưa có toạ độ'}.")
        if ctx["compare"]:
            lines = ["So sánh nhanh:"]
            for r in ctx["compare"]["rooms"]:
                if "error" in r:
                    lines.append(f"- {r['id']}: không có trong dữ liệu")
                    continue
                dist = f", cách trường {str(r['distance_km']).replace('.', ',')} km" if r["distance_km"] is not None else ""
                owner = {True: "chung chủ", False: "không chung chủ"}.get(r["shared_owner"], "chưa rõ có chung chủ không")
                lines.append(f"- **{r['id']}**: {fmt_vnd(r['price'])}, {_area(r['area_m2'])}, tổng chi phí khoảng "
                             f"{fmt_vnd(r['monthly_total'])}/tháng{dist}, {owner}.")
            parts.append("\n".join(lines))
        if ctx["knowledge"]:
            top = ctx["knowledge"][0]
            sentences = [s.strip() for s in top["text"].replace("\n", " ").split(". ") if s.strip()]
            summary = ". ".join(sentences[:3]).rstrip(".") + "."
            sources = ", ".join(dict.fromkeys(k["title"] for k in ctx["knowledge"]))
            parts.append(f"{summary}\n\nNguồn: {sources}.")
        elif any(t["name"] == "search_knowledge" for t in ctx["tool_results"]):
            parts.append("Mình chưa có tài liệu về câu hỏi này trong kho kiến thức nên không muốn đoán. "
                         "Bạn hỏi mình về đặt cọc, hợp đồng, lừa đảo, tạm trú, chi phí hoặc khu vực Hai Bà Trưng nhé.")
        if ctx["searched"]:
            if ctx["total_matches"]:
                prio = PRIORITY_LABELS[p.priority].lower()
                lines = [f"Mình tìm được {ctx['total_matches']} phòng hợp với hồ sơ của bạn (xếp hạng: {prio}). Nổi bật nhất:"]
                for r in ctx["ranked"][:3]:
                    reason = r.match_reasons[1] if len(r.match_reasons) > 1 else (r.match_reasons[0] if r.match_reasons else "")
                    # Lưu ý "vị trí ước lượng" áp dụng cho hầu hết phòng, nên ưu tiên nêu lưu ý riêng của phòng đó
                    specific = [c for c in r.caveats if not c.startswith("Vị trí trên bản đồ")] or r.caveats
                    caveat = f" Lưu ý: {specific[0][0].lower()}{specific[0][1:]}." if specific else ""
                    lines.append(f"- **{r.room.id}**: {r.room.title}, {fmt_vnd(r.room.price)}/tháng, "
                                 f"{_total_phrase(r.monthly_cost)}. {reason}.{caveat}")
                parts.append("\n".join(lines))
            else:
                msg = "Chưa có phòng nào đạt đủ tất cả tiêu chí của bạn."
                if ctx["relax"]:
                    tips = "; ".join(f"{s['suggestion']} (có {s['result_count']} phòng)" for s in ctx["relax"])
                    msg += f" Bạn có thể cân nhắc: {tips}."
                parts.append(msg)
        q = self._followup_question(p) if ctx["searched"] else None
        if q:
            parts.append(q)
        return "\n\n".join(parts) or HELP_TEXT

    # ---------------------------------------------------------------- finish
    def _finish(self, trace: Trace, session: Session, user_text: str, answer: str | None, ctx: dict,
                clarifying: bool = False, blocked: str | None = None, static: bool = False) -> dict:
        if not blocked and not static:
            with trace.span("respond", "node") as sp:
                if not answer:
                    answer = self._template_answer(session, ctx)
                    sp.attrs["source"] = "template"
                else:
                    sp.attrs["source"] = ctx.get("answer_source", "llm")
            with trace.span("guard_output", "guardrail", answer) as sp:
                allowed_ids = set(session.shown_ids) | {r.room.id for r in ctx["ranked"]}
                for tr in ctx["tool_results"]:
                    allowed_ids |= {x for x in json.dumps(tr["result"], ensure_ascii=False).split('"') if x.startswith("HBT-")}
                amounts: set[int] = {500_000}  # mức nới ngân sách gợi ý
                for tr in ctx["tool_results"]:
                    _collect_amounts(tr["result"], amounts)
                for r in ctx["ranked"]:
                    amounts |= {r.room.price, int(r.room.price * r.room.deposit_months), r.room.price + 500_000}
                    _collect_amounts(r.monthly_cost, amounts)
                p = session.profile
                for v in (p.max_price, p.min_price):
                    if v:
                        amounts |= {v, v + 500_000}
                cleaned, issues = check_output(answer, allowed_ids, amounts)
                sp.attrs.update({"triggered": bool(issues), "issues": issues})
                if issues:
                    # Câu trả lời của LLM có chi tiết không kiểm chứng được -> dùng câu trả lời mẫu từ dữ liệu
                    cleaned = self._template_answer(session, ctx)
                    trace.tags["fallback"] = f"guard_output: {issues[:3]}"
                answer = cleaned
                sp.set_output(answer)
            session.shown_ids |= {r.room.id for r in ctx["ranked"]}

        # Thẻ phòng trên giao diện: một trang của toàn bộ kết quả (không chỉ vài phòng LLM thấy)
        page_info = ctx.get("page_info")
        rooms = ctx.get("page_rooms")
        if page_info is None and ctx["searched"] and session.results is not None:
            rooms, page_info = page_slice(session.results, 1, session.page_size)
        if rooms is None:
            rooms = ctx["ranked"]
        session.shown_ids |= {r.room.id for r in rooms}

        session.history += [{"role": "user", "content": user_text}, {"role": "assistant", "content": answer}]
        session.history = session.history[-12:]
        trace.tags.update({"blocked": blocked, "clarifying": clarifying})
        trace_data = trace_store.save(trace)

        p = session.profile
        campus = self.store.campuses_by_id.get(p.campus_id) if p.campus_id else None
        return {
            "answer": answer,
            "blocked": blocked,
            "clarifying": clarifying,
            "mode": self.mode,
            "profile": p.model_dump(),
            "profile_chips": profile_chips(p, self.store),
            "campus": campus.model_dump(exclude={"aliases"}) if campus else None,
            "total_matches": ctx["total_matches"],
            "rooms": [room_card(r) for r in rooms],
            "page": page_info,
            "relax_suggestions": ctx["relax"],
            "knowledge": [{"title": k["title"], "source": k["source"]} for k in ctx["knowledge"]],
            "trace": trace_data,
        }


def profile_chips(p: StudentProfile, store) -> list[dict]:
    """Hồ sơ dạng nhãn để UI hiển thị và cho phép bấm xoá từng tiêu chí."""
    chips = []
    if p.campus_id:
        chips.append({"key": "campus_id", "label": f"Trường: {store.campuses_by_id[p.campus_id].short_name}"})
    if p.max_distance_km:
        chips.append({"key": "max_distance_km", "label": f"Cách trường ≤ {str(p.max_distance_km).replace('.', ',')} km"})
    if p.max_price:
        lbl = "Tổng chi phí" if p.budget_includes_utilities else "Giá"
        chips.append({"key": "max_price", "label": f"{lbl} ≤ {fmt_vnd(p.max_price)}"})
    if p.min_price:
        chips.append({"key": "min_price", "label": f"Giá ≥ {fmt_vnd(p.min_price)}"})
    for w in p.wards:
        chips.append({"key": f"ward:{w}", "label": f"Phường {w}"})
    for a in p.required_amenities:
        chips.append({"key": f"amenity:{a}", "label": AMENITIES[a]})
    for a in p.nice_to_have:
        chips.append({"key": f"amenity:{a}", "label": f"{AMENITIES[a]} (nếu có)", "soft": True})
    flags = [("khep_kin", "Khép kín"), ("no_shared_owner", "Không chung chủ"), ("free_hours", "Giờ giấc tự do"),
             ("has_pet", "Có thú cưng")]
    chips += [{"key": k, "label": lbl} for k, lbl in flags if getattr(p, k)]
    if p.gender:
        chips.append({"key": "gender", "label": "Nam" if p.gender == "nam" else "Nữ"})
    if p.occupants > 1:
        chips.append({"key": "occupants", "label": f"{p.occupants} người ở"})
    if p.min_area:
        chips.append({"key": "min_area", "label": f"Rộng ≥ {fmt_num(p.min_area)} m²"})
    if p.priority != "can_bang":
        chips.append({"key": "priority", "label": PRIORITY_LABELS[p.priority]})
    return chips
