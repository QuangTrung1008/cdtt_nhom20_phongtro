"""MCP server: công bố bộ công cụ tìm trọ qua Model Context Protocol.

Mọi client MCP (Claude Desktop, MCP Inspector, agent khác...) đều dùng lại được đúng bộ tool mà agent dùng.

Chạy thử bằng MCP Inspector:
    npx @modelcontextprotocol/inspector python mcp_server.py
Hoặc khai báo trong file cấu hình Claude Desktop (xem README).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.tools import REGISTRY, execute_tool, public_result  # noqa: E402

try:  # mcp >= 2.0
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

server = _Server("cdtt_nhom20_phongtro")


def _run(name: str, **kwargs) -> str:
    args = {k: v for k, v in kwargs.items() if v is not None}
    return json.dumps(public_result(execute_tool(name, args)), ensure_ascii=False, default=str)


@server.tool(name="search_rooms", description=REGISTRY["search_rooms"].description)
def search_rooms(campus_id: str | None = None, max_price: int | None = None, max_distance_km: float | None = None,
                 wards: list[str] | None = None, required_amenities: list[str] | None = None,
                 nice_to_have: list[str] | None = None, gender: str | None = None, has_pet: bool | None = None,
                 occupants: int | None = None, min_area: float | None = None, khep_kin: bool | None = None,
                 no_shared_owner: bool | None = None, free_hours: bool | None = None,
                 budget_includes_utilities: bool | None = None, priority: str | None = None, limit: int = 5) -> str:
    return _run("search_rooms", **locals())


@server.tool(name="get_room_detail", description=REGISTRY["get_room_detail"].description)
def get_room_detail(room_id: str) -> str:
    return _run("get_room_detail", room_id=room_id)


@server.tool(name="estimate_monthly_cost", description=REGISTRY["estimate_monthly_cost"].description)
def estimate_monthly_cost(room_id: str, occupants: int = 1, kwh_per_month: int | None = None) -> str:
    return _run("estimate_monthly_cost", room_id=room_id, occupants=occupants, kwh_per_month=kwh_per_month)


@server.tool(name="distance_to_campus", description=REGISTRY["distance_to_campus"].description)
def distance_to_campus(room_id: str, campus_id: str) -> str:
    return _run("distance_to_campus", room_id=room_id, campus_id=campus_id)


@server.tool(name="normalize_location", description=REGISTRY["normalize_location"].description)
def normalize_location(text: str) -> str:
    return _run("normalize_location", text=text)


@server.tool(name="list_campuses", description=REGISTRY["list_campuses"].description)
def list_campuses() -> str:
    return _run("list_campuses")


@server.tool(name="search_knowledge", description=REGISTRY["search_knowledge"].description)
def search_knowledge(query: str, k: int = 3) -> str:
    return _run("search_knowledge", query=query, k=k)


@server.tool(name="suggest_relaxation", description=REGISTRY["suggest_relaxation"].description)
def suggest_relaxation(campus_id: str | None = None, max_price: int | None = None,
                       max_distance_km: float | None = None, required_amenities: list[str] | None = None) -> str:
    return _run("suggest_relaxation", **locals())


@server.tool(name="compare_rooms", description=REGISTRY["compare_rooms"].description)
def compare_rooms(room_ids: list[str], occupants: int = 1) -> str:
    return _run("compare_rooms", room_ids=room_ids, occupants=occupants)


if __name__ == "__main__":
    server.run()  # mặc định: stdio
