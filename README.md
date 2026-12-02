# month-ledger

Price a month of your own work from records already on your laptop: no install, nothing leaves the machine.

It reads Claude Code session logs, Chrome history, git commits and file save times. It redacts them on the device, then
cuts the month into 5-minute blocks, assigns each block to a work stream and a target, and prices it: people time at a
rate you choose, and agent time at API list price for every model call. It can then measure whether a change you made
paid off, and answer questions about the month over MCP.

My November: 287 attended hours. One target took 31% of the month's cost. After I changed how I work on 16 Nov, the
median first-week time per target fell from 3.3 h to 0.8 h. The [report](https://shanurwan.github.io/month-ledger/) has the charts, the caveats
and the redaction test.

## Run it

```
python -I ledger/collect.py          # data/raw-events.jsonl, stays on this machine
python -I ledger/redact.py           # data/events.jsonl, redacted
python -I ledger/eval_redact.py      # recall on 4,500 planted secrets
python -I ledger/discover.py         # data/ledger.json and data/blocks.jsonl (people rate: third argument, default $40/h)
python -I ledger/measure.py          # before vs after a change, first 7 days per target
python ledger/report.py              # docs/index.html, targets anonymised (--names to show them)
```

Put names that must never leave the machine (clients, people) in `data/denylist.txt`, one per line. Targets, job
boards and your own hosts go in `data/targets.json`, in the shape of `targets.example.json`. Set `LEDGER_AUTHORS` to
parts of your commit emails, comma-separated.

## Ask it over MCP

```
claude mcp add month-ledger -- <path>/.venv/Scripts/python <path>/ledger/server.py
```

Seven read-only tools: `month_summary`, `target_costs`, `target`, `before_after`, `budget_check`, `where_to_automate`,
`privacy_report`. The server reads only the derived tables, which hold no free text, so a prompt injection cannot pull
prompts, titles or paths out of it.

## What it gets wrong

- A random password with no label next to it is not masked. Patterns cannot tell it from other text.
- Blocks are assigned by keywords and session context. [How often that matches my own labels](https://shanurwan.github.io/month-ledger/) is in the report.
- The before/after is observational: targets differ, and I learned along the way. Read the per-target rows.
- Work on other machines is not counted.

[docs/security-review.md](docs/security-review.md) lists the 20 questions a security review asks about a desktop
work-capture agent, and what a production agent needs for each.
