"""Kiểm thử API HTTP và MCP server."""
import asyncio
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
ROOT = Path(__file__).resolve().parent.parent


def test_chat_profile_and_metrics():
    r = client.post("/api/chat", json={"session_id": "api1", "message": "phòng dưới 3 triệu gần NEU có nóng lạnh"})
    assert r.status_code == 200
    body = r.json()
    assert body["rooms"] and body["campus"]["id"] == "neu" and body["trace"]["spans"]
    r = client.patch("/api/profile/api1", json={"remove": ["amenity:nong_lanh"]})
    assert "nong_lanh" not in r.json()["profile"]["required_amenities"]
    m = client.get("/api/metrics").json()
    assert m["requests"] >= 1 and "search_rooms" in str(m["tool_calls"])


def test_relax_endpoint_and_validation():
    client.post("/api/chat", json={"session_id": "api2", "message": "dưới 1,5 triệu gần Bách khoa trong 500m có thang máy"})
    before = client.get("/api/profile/api2").json()["profile"]["max_price"]
    after = client.post("/api/relax/api2", json={"constraints": ["max_price"]}).json()["profile"]["max_price"]
    assert after == before + 500_000
    assert client.post("/api/chat", json={"session_id": "", "message": "hi"}).status_code == 422
    assert client.get("/api/rooms/HBT-001").status_code == 200
    assert client.get("/api/rooms/abc").status_code == 422


def test_mcp_server_over_stdio():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = [t.name for t in (await s.list_tools()).tools]
                res = await s.call_tool("search_rooms", {"campus_id": "huce", "max_price": 2500000, "limit": 2})
                return names, json.loads(res.content[0].text)

    names, data = asyncio.run(run())
    assert "search_rooms" in names and "search_knowledge" in names
    assert len(data["rooms"]) == 2 and all(x["price"] <= 2_500_000 for x in data["rooms"])
