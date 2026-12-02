"""Before and after a process change: what did each target cost in its first 7 days?

The change: on 16 Nov 2026 the person switched from "build a big proof first" to "apply first, a few PRs, one ping
each". Targets first touched before 16 Nov are the "before" group; on or after, "after". A target counts only if it
has 7 full days of data inside the month, so every target is compared over the same window.
This is an observational before/after, not an experiment: targets differ, and the person learned along the way.
"""
import json, statistics, sys
from collections import defaultdict
from datetime import datetime, timedelta

CHANGE = datetime.fromisoformat("2026-11-16T00:00:00+08:00")
END = datetime.fromisoformat("2026-12-02T00:00:00+08:00")
WINDOW = timedelta(days=7)
SKIP = {None, "(general job search)"}


def main(hourly_usd=None, blocks="data/blocks.jsonl", ledger="data/ledger.json"):
    hourly_usd = hourly_usd or json.load(open(ledger))["hourly_usd"]
    rows = [json.loads(l) for l in open(blocks)]
    first = {}
    for r in rows:
        if r["company"] in SKIP or r.get("agent_only"):
            continue
        t = datetime.fromisoformat(r["t"])
        first[r["company"]] = min(first.get(r["company"], t), t)
    cost = defaultdict(lambda: {"hours": 0.0, "agent_usd": 0.0})
    for r in rows:
        c = r["company"]
        if c not in first:
            continue
        t = datetime.fromisoformat(r["t"])
        if first[c] <= t < first[c] + WINDOW:
            if r.get("agent_only"):
                cost[c]["agent_usd"] += r["agent_usd"]
            else:
                cost[c]["hours"] += 5 / 60
    groups = {"before": [], "after": []}
    for c, t0 in sorted(first.items(), key=lambda kv: kv[1]):
        if t0 + WINDOW > END:
            print(f"  skipped {c}: first touched {t0:%d %b}, under 7 days of data")
            continue
        x = cost[c]
        total = x["hours"] * hourly_usd + x["agent_usd"]
        g = "before" if t0 < CHANGE else "after"
        groups[g].append({"company": c, "first": t0.strftime("%d %b"), "hours": round(x["hours"], 1),
                          "agent_usd": round(x["agent_usd"], 1), "total_usd": round(total, 1)})
    out = {"change": CHANGE.isoformat(), "window_days": 7, "groups": groups, "summary": {}}
    for g, items in groups.items():
        hs = [i["hours"] for i in items]
        ts = [i["total_usd"] for i in items]
        out["summary"][g] = {"targets": len(items), "median_hours": round(statistics.median(hs), 1),
                             "median_total_usd": round(statistics.median(ts), 1), "sum_hours": round(sum(hs), 1)}
        print(f"{g:7s} n={len(items):2d}  median {statistics.median(hs):5.1f} h  median ${statistics.median(ts):6.1f}"
              f"  total {sum(hs):6.1f} h")
        for i in items:
            print(f"   {i['company']:14s} {i['first']}  {i['hours']:5.1f} h  agents ${i['agent_usd']:6.1f}  total ${i['total_usd']:6.1f}")
    json.dump(out, open("data/before-after.json", "w"), indent=1)


if __name__ == "__main__":
    main(*(float(a) for a in sys.argv[1:2]))
