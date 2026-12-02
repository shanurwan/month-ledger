"""Redact work events on the machine, before anything is classified, stored or sent to a model.

Three layers, cheapest first:
1. Personal sites keep only a category: no host, no path, no title ("personal: banking").
2. Pattern masks for secrets, contacts and identifiers (keys, tokens, emails, phones, national ID, account IDs, IPs).
3. A local deny-list (data/denylist.txt, never committed) for names that must not leave: clients, people.
"""
import json, re, sys
from pathlib import Path

PERSONAL = {  # host suffix -> category. Only the category survives.
    "mail.google.com": "email", "outlook.live.com": "email", "web.telegram.org": "messaging",
    "web.whatsapp.com": "messaging", "accounts.google.com": "sign-in", "youtube.com": "video", "netflix.com": "video",
    "instagram.com": "social", "facebook.com": "social", "tiktok.com": "social",
}
# Banks, shops and government sites are local to the person: add them in data/personal-hosts.json ({"host": "category"}).
_LOCAL = Path(__file__).resolve().parent.parent / "data" / "personal-hosts.json"
if _LOCAL.exists():
    PERSONAL.update(json.loads(_LOCAL.read_text(encoding="utf-8")))

MASKS = [  # (label, regex). Order matters: specific secrets before generic numbers.
    ("secret",r"\b(?:sk-ant-[\w-]{10,}|sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|"
               r"AKIA[0-9A-Z]{16}|xox[abpr]-[\w-]{10,}|nvapi-[\w-]{20,}|AIza[\w-]{30,})"),
    ("jwt", r"\beyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{5,}"),
    ("email", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("mykad", r"\b\d{6}-\d{2}-\d{4}\b"),
    ("phone", r"(?<![\w.])\(?\+?6?0\)?[\s-]?1\d[\s-]?\d{3,4}[\s-]?\d{4}\b"
              r"|\(?\+\d{1,3}\)?[\s-]?\(?\d{1,4}\)?(?:[\s-]?\d{2,4}){2,3}\b"),
    ("aws-account", r"\b\d{12}\b"),
    ("ip", r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    ("card", r"\b(?:\d{4}[\s-]?){3}\d{4}\b"),
    ("long-hex", r"\b[0-9a-f]{32,}\b"),
]
MASKS = [(label, re.compile(rx)) for label, rx in MASKS]
PROFILE_PATHS = [  # a person's profile URL names them
    (re.compile(r"(linkedin\.com/in/)[^/\s|]+"), r"\1<person>"),
    (re.compile(r"((?:x|twitter|threads)\.(?:com|net)/@?)(?!home|search|i/|explore|notifications|messages)[A-Za-z0-9_.]+"), r"\1<handle>"),
    (re.compile(r"(?i)\b[A-Z]:[\\/]Users[\\/][^\\/\s]+"), "~"),
    (re.compile(r"/home/[^/\s]+"), "~"),
]


def load_denylist(path=Path("data/denylist.txt")):
    if not path.exists():
        return None
    words = [w.strip() for w in path.read_text(encoding="utf-8").splitlines() if w.strip() and not w.startswith("#")]
    return re.compile(r"(?i)\b(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")\b") if words else None


DENY = load_denylist()


def personal_category(host):
    host = (host or "").lower()
    for suffix, cat in PERSONAL.items():
        if host == suffix or host.endswith("." + suffix):
            return cat
    return None


TOKEN = re.compile(r"(?<![\w/+=])[A-Za-z0-9+/=]{40}(?![\w/+=])|(?<![\w.-])[A-Za-z0-9_+=-]{24,}(?![\w-])")
PROFILE_HOSTS = re.compile(r"(?:linkedin\.com/in/|orcid\.org/|(?:x|twitter|threads)\.(?:com|net)/@?(?!home|search|i/|explore)\w)")


def entropy(s):
    from math import log2
    n = len(s)
    return -sum(c / n * log2(c / n) for c in (s.count(ch) for ch in set(s)))


def mask_high_entropy(text, counts=None):
    """Keys with no known prefix (an AWS secret access key, a random password): mixed case, digits, high entropy."""
    def rep(m):
        t = m.group(0)
        if (any(c.islower() for c in t) and any(c.isupper() for c in t) and any(c.isdigit() for c in t)
                and entropy(t) > 4.0 and not t.startswith(("http", "www"))):
            if counts is not None:
                counts["high-entropy"] = counts.get("high-entropy", 0) + 1
            return "<secret>"
        return t
    return TOKEN.sub(rep, text)


LABELLED = re.compile(r"(?i)\b(password|passwd|pwd|pass|passphrase|secret|token|sak|sk|api[_ -]?key)(\s?[:=]\s?)(\S{6,})")


def mask(text, counts=None):
    text, n = LABELLED.subn(r"\1\2<secret>", text)  # whatever follows "password:" is a secret, whatever it looks like
    if counts is not None and n:
        counts["labelled-secret"] = counts.get("labelled-secret", 0) + n
    for label, rx in MASKS:
        text, n = rx.subn(f"<{label}>", text)
        if counts is not None and n:
            counts[label] = counts.get(label, 0) + n
    text = mask_high_entropy(text, counts)  # after the known shapes, so a JWT is masked whole
    for rx, rep in PROFILE_PATHS:
        text = rx.sub(rep, text)
    if DENY:
        text, n = DENY.subn("<name>", text)
        if counts is not None and n:
            counts["name"] = counts.get("name", 0) + n
    return text


def redact_event(ev, counts=None):
    ev = dict(ev)
    if ev["source"] == "chrome":
        cat = personal_category(ev["ref"])
        if cat:
            ev["ref"], ev["text"] = "personal", f"personal: {cat}"
            if counts is not None:
                counts["personal-visit"] = counts.get("personal-visit", 0) + 1
            return ev
        ev["ref"] = mask(ev["ref"])
        if PROFILE_HOSTS.search(ev.get("text", "")):  # a profile page's title is a person's name
            ev["text"] = ev["text"].split(" | ", 1)[0]
            if counts is not None:
                counts["profile-title"] = counts.get("profile-title", 0) + 1
    if "text" in ev:
        ev["text"] = mask(ev["text"], counts)
    return ev


def main(src="data/raw-events.jsonl", dst="data/events.jsonl"):
    counts = {}
    with open(src, encoding="utf-8") as fi, open(dst, "w", encoding="utf-8") as fo:
        for line in fi:
            fo.write(json.dumps(redact_event(json.loads(line), counts), ensure_ascii=False) + "\n")
    print(json.dumps(counts, indent=1))
    if DENY is None:
        print("warning: no data/denylist.txt, so names are not masked", file=sys.stderr)


if __name__ == "__main__":
    main(*sys.argv[1:])
