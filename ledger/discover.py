"""Turn redacted events into priced tasks.

Time: the month is cut into 5-minute blocks (MYT). A block is attended if the person did something in it (typed a
prompt, visited a page, committed, saved a file), or if an agent they prompted in the last 15 minutes was still
working, since they are watching it. Each attended block goes to the stream and company most of its events point to.
Agent cost: every model call is priced at API list rates and charged to the task of the prompt that started it.
"""
import json, os, re, sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

MYT = timezone(timedelta(hours=8))
BLOCK = 300
SUPERVISE = timedelta(minutes=15)

# USD per million tokens: input, output, cache read. Cache writes are 1.25x input (5 min) and 2x input (1 h).
PRICES = {"claude-opus-5-5": (4, 20, 0.20), "claude-fable-5-2": (8, 40, 0.20), "claude-opus-4-8": (5, 25, 0.50),
          "claude-sonnet-5-5": (2, 10, 0.10), "claude-haiku-5-5": (0.10, 0.50, 0.01)}

# Names of targets, job boards, social sites and the person's own hosts live in data/targets.json, which never leaves
# the machine. targets.example.json shows the shape with made-up names.
_CFG_PATH = Path(os.environ.get("LEDGER_TARGETS", Path(__file__).resolve().parent.parent / "data" / "targets.json"))
if not _CFG_PATH.exists():
    _CFG_PATH = _CFG_PATH.parent.parent / "targets.example.json"
CFG = json.loads(_CFG_PATH.read_text(encoding="utf-8"))
COMPANIES = CFG["companies"]  # target -> words that name it, or the work built for it
ATS = re.compile(CFG["ats"])
HACKATHON = re.compile(CFG["hackathon"], re.I)
SOCIAL = re.compile(CFG["social"])
OWN = re.compile(CFG["own"])
OSS_PATH = re.compile(CFG["oss_path"])
APPLY_WORDS = re.compile(r"\b(apply|applied|application|cv|resume|résumé|cover letter|posting|recruiter|interview|hiring|job)\b", re.I)
OSS_WORDS = re.compile(r"\b(pr|pull request|upstream|issue|maintainer|merged|contribut\w*)\b", re.I)


COMPANY_RX = [(name, re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(w) for w in words) + r")(?![a-z0-9])"))
              for name, words in COMPANIES.items()]


def company_of(text):
    """Whole words only: a name inside a longer word does not count."""
    t = text.lower()
    for name, rx in COMPANY_RX:
        if rx.search(t):
            return name
    return None


def stream_of(ev):
    t, src = ev.get("text", ""), ev["source"]
    if ev.get("ref") == "personal":
        return "personal"
    if HACKATHON.search(t):
        return "hackathons"
    if src == "chrome":
        if ATS.search(t):
            return "applications"
        if OSS_PATH.search(t):
            return "open source"
        if SOCIAL.search(t):
            return "networking"
        if OWN.search(t):
            return "proof-of-work builds"
        return "research and reading"
    if src == "claude":
        if APPLY_WORDS.search(t):
            return "applications"
        if OSS_WORDS.search(t):
            return "open source"
        return "proof-of-work builds"
    if src in ("git", "file"):
        if re.search(CFG.get("apply_paths", r"^(resume|cv)|cover"), t):
            return "applications"
        return "proof-of-work builds"
    return "other"


def cost(model, u):
    p = PRICES.get(model)
    if not p or not u:
        return 0.0
    i, o, cr = p
    return (u["in"] * i + u["out"] * o + u["cr"] * cr + u["cw5"] * i * 1.25 + u["cw1h"] * i * 2) / 1e6


def main(src="data/events.jsonl", dst="data/ledger.json", usd_per_hour=40.0):
    evs = sorted((json.loads(l) for l in open(src, encoding="utf-8")), key=lambda e: e["ts"])
    # A session is usually about one target. A prompt that names no company inherits the session's main one,
    # if that company has at least half of the session's named mentions.
    named = defaultdict(Counter)
    for e in evs:
        if e["source"] == "claude" and e["actor"] == "human":
            c = company_of(e.get("text", ""))
            if c:
                named[e["ref"]][c] += 1
    session_company = {}
    for sid, cnt in named.items():
        top, n = cnt.most_common(1)[0]
        if n * 2 >= sum(cnt.values()):
            session_company[sid] = top
    last_prompt = {}  # session -> (time, stream, company)
    votes = defaultdict(Counter)  # block -> Counter((stream, company))
    agent_usd = Counter()
    supervised = defaultdict(set)  # block -> {(stream, company)}
    block_agent = Counter()  # (block, (stream, company)) -> USD
    for e in evs:
        ts = datetime.fromisoformat(e["ts"].replace("Z", "+00:00"))
        b = int(ts.timestamp()) // BLOCK
        if e["actor"] == "human":
            s = stream_of(e)
            c = company_of(e.get("text", "") + " " + e.get("ref", "")) if s not in ("personal", "networking") else None
            if not c and e["source"] == "claude" and s not in ("personal", "networking"):
                c = session_company.get(e["ref"])
            if s == "applications" and not c and e["source"] == "claude":
                c = "(general job search)"
            votes[b][(s, c)] += 3 if e["source"] == "claude" else 1
            if e["source"] == "claude":
                last_prompt[e["ref"]] = (ts, s, c)
        else:
            lp = last_prompt.get(e["ref"])
            if lp and ts - lp[0] <= SUPERVISE:
                supervised[b].add(lp[1:])
            if "usage" in e:
                key = lp[1:] if lp else ("proof-of-work builds", None)
                usd = cost(e.get("model"), e["usage"])
                agent_usd[key] += usd
                block_agent[(b, key)] += usd
    blocks = Counter()
    per_block = []
    for b in set(votes) | set(supervised):
        if votes[b]:
            (s, c), _ = votes[b].most_common(1)[0]
        else:
            s, c = sorted(supervised[b], key=str)[0]
        blocks[(s, c)] += 1
        per_block.append({"t": datetime.fromtimestamp(b * BLOCK, MYT).isoformat(), "stream": s, "company": c})
    for (b, (s, c)), usd in block_agent.items():
        per_block.append({"t": datetime.fromtimestamp(b * BLOCK, MYT).isoformat(), "stream": s, "company": c,
                          "agent_usd": round(usd, 4), "agent_only": True})
    with open("data/blocks.jsonl", "w") as fb:
        for r in sorted(per_block, key=lambda r: r["t"]):
            fb.write(json.dumps(r) + "\n")
    hourly_usd = float(usd_per_hour)  # an assumed rate for a person-hour; pass your own as the third argument
    rows = []
    for key in set(blocks) | set(agent_usd):
        h = blocks[key] * BLOCK / 3600
        rows.append({"stream": key[0], "company": key[1], "hours": round(h, 2), "human_usd": round(h * hourly_usd, 2),
                     "agent_usd": round(agent_usd[key], 2)})
    rows.sort(key=lambda r: -(r["human_usd"] + r["agent_usd"]))
    out = {"hourly_usd": round(hourly_usd, 2), "block_seconds": BLOCK, "rows": rows,
           "assumptions": {"usd_per_person_hour": hourly_usd,
                           "agent_prices": "API list price per million tokens, as of 2026-11"}}
    json.dump(out, open(dst, "w"), indent=1)
    by_stream = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in rows:
        x = by_stream[r["stream"]]
        x[0] += r["hours"]; x[1] += r["human_usd"]; x[2] += r["agent_usd"]
    print(f"hourly cost ${hourly_usd:.2f}")
    for s, (h, hu, au) in sorted(by_stream.items(), key=lambda kv: -kv[1][1] - kv[1][2]):
        print(f"{s:24s} {h:7.1f} h  people ${hu:8.0f}  agents ${au:8.0f}")
    print("total", round(sum(v[0] for v in by_stream.values()), 1), "h")


if __name__ == "__main__":
    main(*sys.argv[1:])
