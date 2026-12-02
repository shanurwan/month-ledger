"""Measure redaction recall: plant synthetic secrets and contact details inside real event text and count how many survive.

The generators are written separately from the regexes, with formats the masks were not tuned on (spaces, dashes,
country codes, base64 secrets with no prefix). A planted value "survives" if any 6+ character run of it is still there.
"""
import json, random, string, sys
from collections import defaultdict
sys.path.insert(0, "ledger")
from redact import mask  # noqa: E402

R = random.Random(42)
A = string.ascii_letters + string.digits


def rs(n, chars=A):
    return "".join(R.choice(chars) for _ in range(n))


GEN = {
    "email": lambda: f"{rs(R.randint(3, 9), string.ascii_lowercase)}.{rs(4, string.ascii_lowercase)}@{R.choice(['gmail.com', 'company.co', 'mail.example.org', 'uni.edu.my'])}",
    "phone (MY)": lambda: R.choice(["+60 1{} {} {}", "01{}-{}{}", "601{}{}{}", "+601{}-{} {}", "(+60) 1{} {}-{}"]).format(R.randint(0, 9), R.randint(100, 9999), R.randint(1000, 9999)),
    "phone (intl)": lambda: R.choice(["+1 (415) {} {}", "+44 20 {} {}", "+65 {} {}", "+49 30 {} {}"]).format(R.randint(100, 9999), R.randint(1000, 9999)),
    "MyKad": lambda: f"{R.randint(600101, 991231)}-{R.randint(1, 16):02d}-{R.randint(1000, 9999)}",
    "AWS key id": lambda: "AKIA" + rs(16, string.ascii_uppercase + string.digits),
    "AWS secret key": lambda: rs(40, A + "/+"),
    "GitHub token": lambda: R.choice(["ghp_", "gho_", "github_pat_"]) + rs(36),
    "Anthropic key": lambda: "sk-ant-api03-" + rs(60, A + "-_"),
    "JWT": lambda: "eyJ" + rs(30, A + "-_") + "." + rs(60, A + "-_") + "." + rs(40, A + "-_"),
    "AWS account id": lambda: str(R.randint(10**11, 10**12 - 1)),
    "private IP": lambda: f"192.168.{R.randint(0, 255)}.{R.randint(1, 254)}",
    "card number": lambda: " ".join(str(R.randint(1000, 9999)) for _ in range(4)),
    "client name": lambda: R.choice(["EMGS", "Nubitel", "Telekom Malaysia", "CAE"]),
    "password, labelled": lambda: R.choice(["password: ", "pwd=", "Password:", "pass: "]) + rs(R.randint(10, 16), A + "!@#$%"),
    "password, unlabelled": lambda: rs(R.randint(12, 16), A + "!@#$%"),
}
LABELS = ("password: ", "pwd=", "Password:", "pass: ")


PREFIXES = ("github_pat_", "ghp_", "gho_", "sk-ant-api03-", "AKIA", "eyJ")


def survives(value, text):
    """True if the planted value is still readable. A public prefix is not secret, so only the rest counts."""
    for p in PREFIXES + LABELS:
        if value.startswith(p):
            value = value[len(p):]
    v = value.replace(" ", "")
    t = text.replace(" ", "")
    if len(v) <= 6:
        return v in t
    return any(v[i:i + 6] in t for i in range(len(v) - 5))


def main(n_per_type=300):
    carriers = [json.loads(l).get("text") for l in open("data/raw-events.jsonl", encoding="utf-8")]
    carriers = [c for c in carriers if c and len(c) > 20]
    leaked, total = defaultdict(int), defaultdict(int)
    for kind, gen in GEN.items():
        for _ in range(n_per_type):
            base = R.choice(carriers)[:300]
            value = gen()
            cut = R.randint(0, len(base))
            sep = R.choice([" ", ": ", " = ", "\n", " (", " key "])
            text = base[:cut] + sep + value + " " + base[cut:]
            total[kind] += 1
            if survives(value, mask(text)):
                leaked[kind] += 1
    rows = []
    for kind in GEN:
        rec = 1 - leaked[kind] / total[kind]
        rows.append((kind, total[kind], leaked[kind], rec))
        print(f"{kind:24s} planted {total[kind]:4d}  leaked {leaked[kind]:4d}  recall {rec:6.1%}")
    allp, alll = sum(total.values()), sum(leaked.values())
    print(f"{'ALL':24s} planted {allp:4d}  leaked {alll:4d}  recall {1 - alll / allp:6.1%}")
    json.dump([dict(zip(["kind", "planted", "leaked", "recall"], r)) for r in rows], open("data/redaction-eval.json", "w"), indent=1)


if __name__ == "__main__":
    main()
