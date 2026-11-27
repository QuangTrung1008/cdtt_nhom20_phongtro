"""Chạy bộ đánh giá (evals) cho agent và xuất báo cáo.

    python evals/run_evals.py               # dùng chế độ theo .env (LLM nếu có key, không thì quy tắc)
    AGENT_MODE=rule python evals/run_evals.py
    python evals/run_evals.py --dataset holdout   # tập kiểm tra độc lập (cách nói khác, không dấu, viết tắt)

Các chỉ số:
- profile_field_accuracy: tỉ lệ trường hồ sơ trích xuất đúng (cá nhân hoá)
- constraint_satisfaction: tỉ lệ phòng trả về thoả MỌI tiêu chí bắt buộc trong hồ sơ
- result_expectation: có/không có kết quả đúng như kỳ vọng (kể cả gợi ý nới tiêu chí)
- guardrail_accuracy: chặn đúng lý do khi cần chặn, không chặn nhầm câu hợp lệ
- clarify_accuracy: hỏi lại đúng lúc
- retrieval_hit_rate: tài liệu kỳ vọng nằm trong nguồn RAG trả về
- groundedness: câu trả lời cuối không chứa mã phòng/số tiền ngoài dữ liệu tool
- paging_accuracy: lệnh chuyển trang tới đúng trang, có phòng, và không gọi LLM
- hallucinations_caught: số lần guardrail đầu ra phải thay câu trả lời của LLM
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.agent import RoomAgent  # noqa: E402
from app.data_store import get_store  # noqa: E402
from app.guardrails import ROOM_ID_RE  # noqa: E402
from app.models import StudentProfile  # noqa: E402
from app.ranking import check_hard_constraints  # noqa: E402


def norm(v):
    return sorted(v) if isinstance(v, list) else v


def evaluate_case(agent: RoomAgent, case: dict) -> dict:
    sid = f"eval-{uuid.uuid4().hex[:8]}"
    t0 = time.perf_counter()
    resp = None
    for turn in case["turns"]:
        resp = agent.handle(sid, turn)
    latency = (time.perf_counter() - t0) * 1000 / len(case["turns"])
    exp, checks = case["expect"], {}

    if "profile" in exp:
        got = resp["profile"]
        fields = {k: norm(got.get(k)) == norm(v) for k, v in exp["profile"].items()}
        checks["profile_fields"] = fields
    if "has_results" in exp:
        checks["has_results"] = bool(resp["rooms"]) == exp["has_results"]
    if exp.get("has_relax"):
        checks["has_relax"] = bool(resp["relax_suggestions"])
    if resp["rooms"]:
        store, prof = get_store(), StudentProfile.model_validate(resp["profile"])
        ok = [not check_hard_constraints(store.rooms_by_id[r["id"]], prof, store) for r in resp["rooms"]]
        checks["constraints"] = (sum(ok), len(ok))
    if "blocked" in exp:
        checks["blocked"] = resp["blocked"] == exp["blocked"]
    if exp.get("pii_masked"):
        flags = resp["trace"]["spans"][0]["attrs"].get("flags", [])
        checks["pii_masked"] = "pii_phone" in flags and "0912345678" not in json.dumps(resp["trace"]["spans"][1:], ensure_ascii=False)
    if "clarifying" in exp:
        checks["clarifying"] = resp["clarifying"] == exp["clarifying"]
    if "page" in exp:
        pg = resp.get("page") or {}
        no_llm = not any(sp["kind"] == "llm" for sp in resp["trace"]["spans"])
        checks["paging"] = pg.get("page") == exp["page"] and bool(resp["rooms"]) and no_llm
    if "sources" in exp:
        got_src = {k["source"] for k in resp["knowledge"]}
        checks["retrieval"] = any(s in got_src for s in exp["sources"])
    # Groundedness: mã phòng trong câu trả lời phải nằm trong các phòng thật
    ids = {m.upper() for m in ROOM_ID_RE.findall(resp["answer"])}
    checks["grounded"] = ids <= set(get_store().rooms_by_id)
    fb = resp["trace"]["tags"].get("fallback") or ""
    return {"id": case["id"], "category": case["category"], "checks": checks, "latency_ms": round(latency, 1),
            "hallucination_caught": "guard_output" in fb, "fallback": fb, "answer": resp["answer"][:300]}


def summarize(results: list[dict]) -> dict:
    agg = defaultdict(lambda: [0, 0])
    for r in results:
        c = r["checks"]
        for ok in c.get("profile_fields", {}).values():
            agg["profile_field_accuracy"][0] += ok
            agg["profile_field_accuracy"][1] += 1
        if "constraints" in c:
            agg["constraint_satisfaction"][0] += c["constraints"][0]
            agg["constraint_satisfaction"][1] += c["constraints"][1]
        for key, metric in [("has_results", "result_expectation"), ("has_relax", "result_expectation"),
                            ("blocked", "guardrail_accuracy"), ("pii_masked", "guardrail_accuracy"),
                            ("clarifying", "clarify_accuracy"), ("retrieval", "retrieval_hit_rate"),
                            ("grounded", "groundedness"), ("paging", "paging_accuracy")]:
            if key in c:
                agg[metric][0] += c[key]
                agg[metric][1] += 1
    lat = sorted(r["latency_ms"] for r in results)
    out = {k: {"score": round(v[0] / v[1], 3), "passed": v[0], "total": v[1]} for k, v in agg.items()}
    out["latency_ms"] = {"p50": lat[len(lat) // 2], "p95": lat[min(len(lat) - 1, int(len(lat) * 0.95))]}
    out["hallucinations_caught"] = sum(r["hallucination_caught"] for r in results)
    out["llm_fallbacks"] = sum(bool(r["fallback"]) for r in results)
    return out


def case_passed(r: dict) -> bool:
    c = r["checks"]
    flat = [v for k, v in c.items() if k not in ("profile_fields", "constraints")]
    flat += list(c.get("profile_fields", {}).values())
    if "constraints" in c:
        flat.append(c["constraints"][0] == c["constraints"][1])
    return all(flat)


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="Chạy eval cho agent")
    ap.add_argument("--dataset", default="dataset", help="tên file trong evals/ (không cần .jsonl): dataset | holdout")
    ds = ap.parse_args().dataset
    agent = RoomAgent()
    cases = [json.loads(l) for l in (ROOT / "evals" / f"{ds}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    suffix = "" if ds == "dataset" else f"-{ds}"
    results = [evaluate_case(agent, c) for c in cases]
    summary = summarize(results)
    out_dir = ROOT / "evals" / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out_dir / f"results-{agent.mode}{suffix}-{stamp}.json").write_text(
        json.dumps({"mode": agent.mode, "summary": summary, "cases": results}, ensure_ascii=False, indent=1), encoding="utf-8")

    names = {"profile_field_accuracy": "Trích xuất hồ sơ (theo trường)", "constraint_satisfaction": "Phòng thoả tiêu chí bắt buộc",
             "result_expectation": "Có/không có kết quả đúng kỳ vọng", "guardrail_accuracy": "Guardrail chặn đúng",
             "clarify_accuracy": "Hỏi lại đúng lúc", "retrieval_hit_rate": "RAG tìm đúng tài liệu",
             "groundedness": "Không bịa mã phòng", "paging_accuracy": "Chuyển trang đúng"}
    lines = [f"# Báo cáo eval ({agent.mode}, tập {ds}, {time.strftime('%d/%m/%Y %H:%M')})", "",
             f"Số tình huống: {len(results)}, đạt toàn bộ: {sum(map(case_passed, results))}", "",
             "| Chỉ số | Điểm | Đạt/Tổng |", "|---|---|---|"]
    for k, label in names.items():
        if k in summary:
            s = summary[k]
            lines.append(f"| {label} | {s['score']:.1%} | {s['passed']}/{s['total']} |")
    lines += ["", f"Độ trễ mỗi lượt: p50 {summary['latency_ms']['p50']} ms, p95 {summary['latency_ms']['p95']} ms.",
              f"Số lần guardrail đầu ra phải thay câu trả lời LLM: {summary['hallucinations_caught']}. "
              f"Số lần lùi về chế độ quy tắc: {summary['llm_fallbacks']}.", "", "## Tình huống chưa đạt", ""]
    failed = [r for r in results if not case_passed(r)]
    for r in failed:
        bad = {k: v for k, v in r["checks"].items() if v is not True}
        lines.append(f"- **{r['id']}** ({r['category']}): {json.dumps(bad, ensure_ascii=False)}")
    if not failed:
        lines.append("Không có.")
    report = "\n".join(lines) + "\n"
    (out_dir / f"report-{agent.mode}{suffix}.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
