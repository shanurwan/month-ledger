import ast, json, os, re, sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
os.environ["LEDGER_TARGETS"] = str(ROOT / "targets.example.json")  # tests never read real names
sys.path.insert(0, str(ROOT / "ledger"))
from redact import mask, redact_event  # noqa: E402
from discover import company_of  # noqa: E402


def _fake(n, alphabet="aZ3kQ9mX7pL2vB8nR4tY6wE1"):
    import random
    rnd = random.Random(n)
    return "".join(rnd.choice(alphabet) for _ in range(n))


@pytest.mark.parametrize("raw,leak", [
    # Secret-shaped values are assembled at runtime from a fixed seed: none is real, and none sits in the source.
    ("ak : AKIA" + _fake(16, "AB2") + ", sak:" + _fake(40), _fake(40)[:12]),
    ("token " + "ghp" + "_" + _fake(36), _fake(36)[:12]),
    ("call me at +60 12-345 6789", "345 6789"),
    ("mail wan@example.com", "wan@example"),
    ("password: hunter2hunter", "hunter2"),
    ("account 879268673575 console", "879268673575"),
    ("IC 990101-14-5678", "990101"),
])
def test_mask_removes(raw, leak):
    assert leak not in mask(raw)


def test_personal_site_keeps_only_category():
    ev = redact_event({"source": "chrome", "actor": "human", "ref": "mail.google.com", "text": "mail.google.com/x | Inbox (3) - jane@x.org"})
    assert ev["text"] == "personal: email" and ev["ref"] == "personal"


def test_profile_title_dropped():
    ev = redact_event({"source": "chrome", "actor": "human", "ref": "www.linkedin.com",
                       "text": "www.linkedin.com/in/jane-doe-123/ | Jane Doe | LinkedIn"})
    assert "Jane" not in ev["text"] and "jane-doe" not in ev["text"]


def test_hostnames_survive():
    assert "jobs.example.com" in mask("jobs.example.com/acme/abc | Infra Engineer")


def test_company_whole_words():
    assert company_of("the acmeco offsite") is None
    assert company_of("applied to acme today") == "Acme"


def test_server_never_opens_event_logs():
    src = (ROOT / "ledger" / "server.py").read_text()
    assert "events.jsonl" not in src and "raw-events" not in src
    tree = ast.parse(src)
    derived = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "DERIVED")
    assert all("event" not in c.value for c in derived.value.elts)


def test_derived_files_hold_no_free_text():
    data = ROOT / "data"
    if not (data / "blocks.jsonl").exists():
        pytest.skip("no data on this machine")
    allowed = {"t", "stream", "company", "agent_usd", "agent_only"}
    for line in (data / "blocks.jsonl").open():
        assert set(json.loads(line)) <= allowed
    led = json.loads((data / "ledger.json").read_text())
    for r in led["rows"]:
        assert set(r) == {"stream", "company", "hours", "human_usd", "agent_usd"}
