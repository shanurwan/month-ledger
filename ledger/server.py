"""MCP server over the month ledger, so an agent can ask where the time and money went.

It reads only the derived files (ledger.json, blocks.jsonl, before-after.json, redaction-eval.json). None of them holds
free text: no prompts, page titles or paths. The raw and redacted event logs are never opened here, so a prompt
injection through a tool call cannot pull them out. Every tool is read-only.
"""
import json, statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

DATA = Path(__file__).resolve().parent.parent / "data"
DERIVED = ("ledger.json", "blocks.jsonl", "before-after.json", "redaction-eval.json")
RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


def _load(name):
    assert name in DERIVED, f"{name} is not a derived file"
    p = DATA / name
    if name.endswith(".jsonl"):
        return [json.loads(l) for l in p.open()]
    return json.loads(p.read_text())


def _hourly():
    return _load("ledger.json")["hourly_usd"]


def month_summary() -> dict:
    """Attended hours and cost per work stream for the month, people and agents separately, in USD."""
    led = _load("ledger.json")
    streams = defaultdict(lambda: {"hours": 0.0, "people_usd": 0.0, "agent_usd": 0.0})
    for r in led["rows"]:
        s = streams[r["stream"]]
        s["hours"] += r["hours"]; s["people_usd"] += r["human_usd"]; s["agent_usd"] += r["agent_usd"]
    rows = sorted(({"stream": k, **{x: round(y, 1) for x, y in v.items()}} for k, v in streams.items()),
                  key=lambda r: -(r["people_usd"] + r["agent_usd"]))
    return {"streams": rows, "total_hours": round(sum(r["hours"] for r in rows), 1),
            "total_agent_usd": round(sum(r["agent_usd"] for r in rows), 1), "assumptions": led["assumptions"],
            "hourly_usd": led["hourly_usd"]}


def target_costs(limit: int = 10) -> list[dict]:
    """The most expensive targets (companies) this month: hours, people cost, agent cost, total."""
    led = _load("ledger.json")
    by = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in led["rows"]:
        if r["company"]:
            x = by[r["company"]]; x[0] += r["hours"]; x[1] += r["human_usd"]; x[2] += r["agent_usd"]
    rows = [{"company": c, "hours": round(h, 1), "people_usd": round(p, 1), "agent_usd": round(a, 1),
             "total_usd": round(p + a, 1)} for c, (h, p, a) in by.items()]
    return sorted(rows, key=lambda r: -r["total_usd"])[:max(1, min(limit, 50))]


def target(company: str) -> dict:
    """One target in detail: first and last day touched, cost by stream, and cost by week."""
    blocks = [b for b in _load("blocks.jsonl") if (b["company"] or "").lower() == company.lower()]
    if not blocks:
        return {"company": company, "found": False}
    h = _hourly()
    by_stream, by_week = defaultdict(float), defaultdict(float)
    for b in blocks:
        usd = b["agent_usd"] if b.get("agent_only") else 5 / 60 * h
        by_stream[b["stream"]] += usd
        by_week[datetime.fromisoformat(b["t"]).strftime("%G-W%V")] += usd
    times = sorted(b["t"] for b in blocks if not b.get("agent_only"))
    return {"company": blocks[0]["company"], "found": True, "first": times[0][:10] if times else None,
            "last": times[-1][:10] if times else None,
            "hours": round(sum(1 for b in blocks if not b.get("agent_only")) * 5 / 60, 1),
            "usd_by_stream": {k: round(v, 1) for k, v in by_stream.items()},
            "usd_by_week": {k: round(v, 1) for k, v in sorted(by_week.items())}}


def before_after() -> dict:
    """Cost of each target in its first 7 days, before vs after the 16 Nov process change, with the caveats."""
    d = _load("before-after.json")
    d["caveats"] = ["Observational, not randomized: targets differ in size and the person learned along the way.",
                    "Small groups. Read the per-target rows, not only the medians.",
                    "Hours come from a classifier; see its agreement with hand labels in the report."]
    return d


def budget_check(company: str, budget_usd: float) -> dict:
    """Is a target over its budget? Returns spend so far (people + agents) and what is left."""
    t = target(company)
    if not t["found"]:
        return t
    spent = round(sum(t["usd_by_stream"].values()), 1)
    return {"company": t["company"], "budget_usd": budget_usd, "spent_usd": spent,
            "left_usd": round(budget_usd - spent, 1), "over": spent > budget_usd}


def where_to_automate() -> list[dict]:
    """Streams ranked by people-hours that no agent touched: where an agent might help, and where it already runs."""
    led = _load("ledger.json")
    s = month_summary()["streams"]
    out = []
    for r in s:
        if r["stream"] == "personal":
            continue
        share = r["agent_usd"] / (r["agent_usd"] + r["people_usd"]) if r["agent_usd"] + r["people_usd"] else 0
        out.append({"stream": r["stream"], "people_hours": r["hours"], "agent_share_of_cost": round(share, 2)})
    return sorted(out, key=lambda r: (r["agent_share_of_cost"] > 0.3, -r["people_hours"]))


def privacy_report() -> dict:
    """What is captured, what leaves the machine, and how well redaction did on 4,500 planted secrets."""
    ev = _load("redaction-eval.json")
    planted = sum(r["planted"] for r in ev); leaked = sum(r["leaked"] for r in ev)
    return {"captured_on_device": ["Claude Code prompts", "browser visits (host, path, title)", "git commits",
                                   "file save times"],
            "never_leaves": ["raw events", "personal sites beyond a category", "secrets, contacts, IDs, client names"],
            "this_server_reads": list(DERIVED), "redaction_recall": round(1 - leaked / planted, 3),
            "by_type": ev, "known_limit": "a random password with no label next to it cannot be told apart from text by "
                                         "patterns; it needs a model on the device"}


def build() -> MCPServer:
    server = MCPServer("month-ledger", instructions="Read-only answers about one person's month of work: where the "
                       "hours and agent spend went, by stream and by target. Costs are in USD.")
    for fn in (month_summary, target_costs, target, before_after, budget_check, where_to_automate, privacy_report):
        server.tool(annotations=RO)(fn)
    return server


def main():
    build().run("stdio")


if __name__ == "__main__":
    main()
