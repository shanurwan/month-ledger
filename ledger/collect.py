"""Collect one month of work events from records already on the machine. Nothing is installed.

Sources: Claude Code session logs, Chrome history (a copy; the live file is locked), git commits on this
machine and on the build host, and file modification times under the work folder.
Raw events stay in data/raw-events.jsonl on this machine; redact.py makes the copy that may leave it.
"""
import argparse, json, os, shutil, sqlite3, subprocess, tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit

HOME = Path.home()
CHROME_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)


# Substrings of the person's own commit emails, from LEDGER_AUTHORS (comma-separated).
AUTHORS = [a.strip() for a in os.environ.get("LEDGER_AUTHORS", "").split(",") if a.strip()] or ["noreply"]


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def human_text(msg):
    """The words a person typed, or None for tool results and system injections."""
    c = msg.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"]
        if parts and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return "\n".join(parts)
    return None


def claude_sessions(start, end):
    root = HOME / ".claude" / "projects"
    seen_ids = set()
    files = [(f, f.stem, False) for f in root.glob("*/*.jsonl")]
    files += [(f, f.parent.parent.name, True) for f in root.glob("*/*/subagents/*.jsonl")]  # cost goes to the parent session
    for f, session, is_sub in files:
        if datetime.fromtimestamp(f.stat().st_mtime, timezone.utc) < start:
            continue
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"timestamp"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if d.get("type") not in ("user", "assistant") or (d.get("isSidechain") and not is_sub):
                    continue
                if is_sub and d["type"] != "assistant":
                    continue
                ts = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00"))
                if not (start <= ts < end):
                    continue
                ev = {"ts": iso(ts), "source": "claude", "ref": session}
                if is_sub:
                    ev["sub"] = True
                if d["type"] == "user":
                    text = human_text(d.get("message", {}))
                    if text is None or text.startswith("<") and "command-name" not in text[:200]:
                        ev["actor"] = "agent"  # tool result or harness note
                    else:
                        ev["actor"] = "human"
                        ev["text"] = text[:600]
                else:
                    ev["actor"] = "agent"
                    m = d.get("message", {})
                    u, mid = m.get("usage"), m.get("id")
                    if u and mid and mid not in seen_ids:  # one log line per content block: count usage once
                        seen_ids.add(mid)
                        cc = u.get("cache_creation") or {}
                        ev["model"] = m.get("model")
                        ev["usage"] = {"in": u.get("input_tokens", 0), "out": u.get("output_tokens", 0),
                                       "cr": u.get("cache_read_input_tokens", 0),
                                       "cw5": cc.get("ephemeral_5m_input_tokens", 0),
                                       "cw1h": cc.get("ephemeral_1h_input_tokens",
                                                      u.get("cache_creation_input_tokens", 0) if not cc else 0)}
                yield ev


def chrome(start, end):
    base = HOME / "AppData/Local/Google/Chrome/User Data"
    for prof in [p for p in base.iterdir() if (p / "History").exists()]:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "h.db"
            shutil.copy2(prof / "History", db)
            con = sqlite3.connect(db)
            lo = int((start - CHROME_EPOCH).total_seconds() * 1e6)
            hi = int((end - CHROME_EPOCH).total_seconds() * 1e6)
            rows = con.execute(
                "select v.visit_time, u.url, u.title from visits v join urls u on u.id = v.url "
                "where v.visit_time >= ? and v.visit_time < ?", (lo, hi)).fetchall()
            con.close()
        for vt, url, title in rows:
            s = urlsplit(url)
            if s.scheme not in ("http", "https"):
                continue
            yield {"ts": iso(CHROME_EPOCH + timedelta(microseconds=vt)), "source": "chrome", "actor": "human",
                   "ref": s.hostname or "", "text": f"{s.hostname}{s.path} | {title or ''}"[:300]}


def git_commits(start, end, roots, host=None):
    script = (
        'for g in $(find {roots} -maxdepth 3 -name .git -type d 2>/dev/null); do d=$(dirname "$g"); '
        'git -C "$d" log --all --since="{s}" --until="{e}" --format="%aI%x09%ae%x09%s" 2>/dev/null '
        '| sed "s|^|$(basename "$d")\t|"; done'
    ).format(roots=" ".join(roots), s=start.isoformat(), e=end.isoformat())
    cmd = ["ssh", host, script] if host else ["bash", "-c", script]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    seen = set()
    for line in out.splitlines():
        try:
            repo, ts, email, subj = line.split("\t", 3)
        except ValueError:
            continue
        if not any(a in email for a in AUTHORS):
            continue  # only the person's own commits
        key = (repo, ts, subj)
        if key in seen:
            continue
        seen.add(key)
        yield {"ts": iso(datetime.fromisoformat(ts)), "source": "git", "actor": "human",
               "ref": repo, "text": f"{repo}: {subj}"[:300]}


def file_times(start, end, root):
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", ".venv", "__pycache__", ".terraform")]
        for name in files:
            p = Path(dirpath) / name
            try:
                mt = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc)
            except OSError:
                continue
            if start <= mt < end:
                rel = p.relative_to(root)
                yield {"ts": iso(mt), "source": "file", "actor": "human", "ref": rel.parts[0] if len(rel.parts) > 1 else ".",
                       "text": str(rel).replace("\\", "/")[:300]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-11-01T00:00:00+08:00")
    ap.add_argument("--end", default="2026-12-02T00:00:00+08:00")
    ap.add_argument("--work", default=str(HOME / "Documents/Shafiqah/job hunting"))
    ap.add_argument("--host", default="wan@192.168.100.19")
    ap.add_argument("--out", default="data/raw-events.jsonl")
    a = ap.parse_args()
    start, end = datetime.fromisoformat(a.start), datetime.fromisoformat(a.end)
    counts = {}
    with open(a.out, "w", encoding="utf-8") as out:
        streams = [claude_sessions(start, end), chrome(start, end),
                   git_commits(start, end, [f'"{a.work}"']), git_commits(start, end, ["~"], host=a.host),
                   file_times(start, end, Path(a.work))]
        for stream in streams:
            for ev in stream:
                out.write(json.dumps(ev, ensure_ascii=False) + "\n")
                k = (ev["source"], ev["actor"])
                counts[k] = counts.get(k, 0) + 1
    for k, v in sorted(counts.items()):
        print(*k, v)


if __name__ == "__main__":
    main()
