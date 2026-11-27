"""Demo: kết nối tới MCP server như một client bên ngoài, liệt kê tool và gọi thử.

    python scripts/mcp_client_demo.py
"""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve().parent.parent / "mcp_server.py")])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("tools:", [t.name for t in tools.tools])
            res = await s.call_tool("search_rooms", {"campus_id": "huce", "max_price": 2500000, "limit": 2})
            data = json.loads(res.content[0].text)
            print("total", data["total_matches"], [x["id"] for x in data["rooms"]])
            res = await s.call_tool("search_knowledge", {"query": "tạm trú"})
            print(json.loads(res.content[0].text)["results"][0]["title"])
asyncio.run(main())
