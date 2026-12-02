"""Start the server over stdio and call every tool through a real MCP client."""
import asyncio, json, json, sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent


async def main():
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "ledger" / "server.py")])
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = (await s.list_tools()).tools
        print("tools:", [t.name for t in tools], "all read-only:", all(t.annotations.read_only_hint for t in tools))
        top = json.loads((await s.call_tool("target_costs", {"limit": 1})).content[0].text)["company"]
        res = await s.call_tool("budget_check", {"company": top, "budget_usd": 250})
        print("budget_check:", res.content[0].text)


asyncio.run(main())
