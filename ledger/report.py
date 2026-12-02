"""Build docs/index.html from the derived files. Targets are anonymised (Target A, B, ... by cost) unless --names."""
import html, json, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT / "ledger"))
import server as S  # noqa: E402

E = html.escape


def anon_map(names):
    rank = [r["company"] for r in S.target_costs(50)]
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    m = {c: f"Target {letters[i]}" for i, c in enumerate(rank)}
    return (lambda c: c) if names else (lambda c: m.get(c, c))


def bars(streams):
    """Horizontal stacked bars: people cost and agent cost per stream, one shared USD axis."""
    W, lab, right, rowh = 760, 190, 70, 34
    mx = max(r["people_usd"] + r["agent_usd"] for r in streams)
    scale = (W - lab - right) / mx
    out = [f'<svg viewBox="0 0 {W} {len(streams) * rowh + 30}" role="img" aria-label="Cost per work stream">']
    for i, r in enumerate(streams):
        y = i * rowh + 6
        p, a = r["people_usd"] * scale, r["agent_usd"] * scale
        tip = f'{r["stream"]}: {r["hours"]:.0f} h, people ${r["people_usd"]:,.0f}, agents ${r["agent_usd"]:,.0f}'
        out.append(f'<g class="hit" data-tip="{E(tip)}"><rect x="0" y="{y - 4}" width="{W}" height="{rowh}" fill="transparent"/>'
                   f'<text x="{lab - 10}" y="{y + 15}" text-anchor="end" class="t1">{E(r["stream"])}</text>'
                   f'<rect x="{lab}" y="{y + 2}" width="{max(p - 2, 0):.1f}" height="18" rx="4" fill="var(--series-1)"/>'
                   + (f'<rect x="{lab + p:.1f}" y="{y + 2}" width="{max(a - 2, 0):.1f}" height="18" rx="4" fill="var(--series-2)"/>' if a else "")
                   + f'<text x="{lab + p + a + 6:.1f}" y="{y + 15}" class="t2">${r["people_usd"] + r["agent_usd"]:,.0f}</text></g>')
    out.append("</svg>")
    return "".join(out)


def dots(groups):
    """Dot plot: each target's cost in its first 7 days, before vs after the change, one log-free USD axis."""
    W, lab, right = 760, 120, 30
    allv = [i["total_usd"] for g in groups.values() for i in g]
    mx = max(allv) * 1.05
    sx = lambda v: lab + v / mx * (W - lab - right)  # noqa: E731
    out = [f'<svg viewBox="0 0 {W} 150" role="img" aria-label="First-week cost per target, before and after">']
    for k in range(0, int(mx) + 1, 50):
        out.append(f'<line x1="{sx(k):.1f}" x2="{sx(k):.1f}" y1="10" y2="118" class="grid"/>'
                   f'<text x="{sx(k):.1f}" y="136" text-anchor="middle" class="t2">${k}</text>')
    for row, (g, label) in enumerate([("before", "Before 16 Nov"), ("after", "After 16 Nov")]):
        y = 38 + row * 56
        out.append(f'<text x="{lab - 12}" y="{y + 4}" text-anchor="end" class="t1">{label}</text>')
        for i in groups[g]:
            out.append(f'<circle class="hit" cx="{sx(i["total_usd"]):.1f}" cy="{y}" r="6" fill="var(--ink-mark)" fill-opacity="0.55" '
                       f'stroke="var(--surface-1)" stroke-width="2" data-tip="{E(i["company"])}: {i["hours"]} h, ${i["total_usd"]:,.0f}"/>')
        med = sorted(x["total_usd"] for x in groups[g])
        m = (med[len(med) // 2] + med[(len(med) - 1) // 2]) / 2
        out.append(f'<line x1="{sx(m):.1f}" x2="{sx(m):.1f}" y1="{y - 16}" y2="{y + 16}" stroke="var(--text-primary)" stroke-width="2"/>'
                   f'<text x="{sx(m) + 6:.1f}" y="{y - 10}" class="t2">median ${m:,.0f}</text>')
    out.append("</svg>")
    return "".join(out)


def main(names=False):
    nm = anon_map(names)
    summ = S.month_summary()
    streams = summ["streams"]
    people = sum(r["people_usd"] for r in streams)
    agents = summ["total_agent_usd"]
    targets = S.target_costs(8)
    ba = S.before_after()
    for g in ba["groups"].values():
        for i in g:
            i["company"] = nm(i["company"])
    priv = S.privacy_report()
    auto = S.where_to_automate()
    top = targets[0]
    acc = json.loads((DATA / "agreement.json").read_text()) if (DATA / "agreement.json").exists() else None
    sb, sa = ba["summary"]["before"], ba["summary"]["after"]
    month_usd = people + agents
    t_rows = "".join(f'<tr><td>{E(nm(t["company"]))}</td><td>{t["hours"]:.1f}</td><td>${t["people_usd"]:,.0f}</td>'
                     f'<td>${t["agent_usd"]:,.0f}</td><td><b>${t["total_usd"]:,.0f}</b></td></tr>' for t in targets)
    s_rows = "".join(f'<tr><td>{E(r["stream"])}</td><td>{r["hours"]:.1f}</td><td>${r["people_usd"]:,.0f}</td>'
                     f'<td>${r["agent_usd"]:,.0f}</td></tr>' for r in streams)
    p_rows = "".join(f'<tr><td>{E(r["kind"])}</td><td>{r["planted"]}</td><td>{r["leaked"]}</td><td>{r["recall"]:.1%}</td></tr>'
                     for r in priv["by_type"])
    a_rows = "".join(f'<tr><td>{E(r["stream"])}</td><td>{r["people_hours"]:.0f}</td><td>{r["agent_share_of_cost"]:.0%}</td></tr>' for r in auto)
    acc_html = (f'<p>On {acc["n"]} blocks I labelled by hand, the classifier picked the right stream in <b>{acc["stream_agree"]:.0%}</b> '
                f'and the right target in <b>{acc["company_agree"]:.0%}</b>. {E(acc.get("note", ""))} '
                + ('That is too low to trust the hours per stream, so read them as rough shares. Most misses are calls a rule '
                   'cannot make from a URL or a one-word prompt ("go", "continue"): scrolling a feed versus networking, '
                   'or a hackathon session that never names the hackathon. Total attended time, agent cost and the GitHub '
                   'timestamps do not depend on the classifier.' if acc["stream_agree"] < 0.7 else '')
                + '</p>' if acc else
                '<p class="pending">Hand-label check pending.</p>')
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>I priced my own November</title><style>
.viz-root{{color-scheme:light;--surface-1:#fff;--text-primary:#191919;--text-secondary:#666;--grid:#e6e6e6;--series-1:#257de0;--series-2:#f47230;--ink-mark:#191919}}
@media (prefers-color-scheme:dark){{:root:where(:not([data-theme="light"])) .viz-root{{color-scheme:dark;--surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333;--series-1:#338ced;--series-2:#e76624;--ink-mark:#efefef}}}}
body{{margin:0}} .viz-root{{background:var(--surface-1);color:var(--text-primary);font:16px/1.55 system-ui,sans-serif;min-height:100vh}}
main{{max-width:820px;margin:0 auto;padding:40px 20px 80px}} h1{{font-size:34px;line-height:1.15;margin:0 0 8px}} h2{{margin-top:44px;font-size:22px}}
.lede{{color:var(--text-secondary);font-size:18px}} .tiles{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:26px 0}}
.tile{{border:1px solid var(--grid);border-radius:10px;padding:12px}} .tile b{{display:block;font-size:26px}} .tile span{{color:var(--text-secondary);font-size:13px}}
svg{{width:100%;height:auto;font-size:13px}} .t1{{fill:var(--text-primary)}} .t2{{fill:var(--text-secondary)}} .grid{{stroke:var(--grid)}}
.legend{{display:flex;gap:18px;font-size:13px;color:var(--text-secondary);margin:6px 0}} .sw{{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}}
table{{border-collapse:collapse;width:100%;font-size:14px;margin:10px 0}} td,th{{border-bottom:1px solid var(--grid);padding:6px 8px;text-align:left}} th{{color:var(--text-secondary);font-weight:500}}
details{{margin:8px 0}} summary{{cursor:pointer;color:var(--text-secondary)}} .note{{color:var(--text-secondary);font-size:14px}}
#tip{{position:fixed;pointer-events:none;background:var(--text-primary);color:var(--surface-1);padding:6px 9px;border-radius:6px;font-size:13px;display:none;max-width:320px}}
.hit{{cursor:default}} .pending{{color:var(--text-secondary);font-style:italic}}
@media (max-width:640px){{.tiles{{grid-template-columns:repeat(2,1fr)}}}}</style></head>
<body><div class="viz-root"><main>
<h1>I priced my own November</h1>
<p class="lede">I installed nothing. From records already on my laptop (agent session logs, browser history, git, file saves) I
rebuilt a month of work, redacted it on the machine, priced every task in dollars, and measured one change I made halfway through.</p>
<div class="tiles"><div class="tile"><b>{summ["total_hours"]:.0f} h</b><span>attended work, 1–30 Nov</span></div>
<div class="tile"><b>${month_usd:,.0f}</b><span>to run the month: people ${people:,.0f} + agents ${agents:,.0f}</span></div>
<div class="tile"><b>{top["total_usd"] / month_usd:.0%}</b><span>of it went to one target ({E(nm(top["company"]))})</span></div>
<div class="tile"><b>{priv["redaction_recall"]:.1%}</b><span>redaction recall, 4,500 planted secrets</span></div></div>

<h2>Where the month went</h2>
<div class="legend"><span><i class="sw" style="background:var(--series-1)"></i>People (assumed ${summ["hourly_usd"]:.0f}/h)</span><span><i class="sw" style="background:var(--series-2)"></i>Agents (API list price)</span></div>
{bars(streams)}
<details><summary>Table</summary><table><tr><th>Stream</th><th>Hours</th><th>People</th><th>Agents</th></tr>{s_rows}</table></details>
<p>Proof-of-work builds were the biggest stream, and agents did more than half of their cost. Filling in the applications
themselves took {next(r["hours"] for r in streams if r["stream"] == "applications"):.0f} h for the whole month: the expensive part was never the form.</p>

<h2>Cost per target</h2>
<table><tr><th>Target</th><th>Hours</th><th>People</th><th>Agents</th><th>Total</th></tr>{t_rows}</table>
<p class="note">Targets are anonymised and ranked by total cost.</p>

<h2>Did the change pay off?</h2>
<p>On 16 Nov I changed how I work: apply first, a few small upstream fixes, one follow-up each, instead of a big build before
applying. Each target is compared over its first 7 days, so late targets are not flattered by having less time to cost money.</p>
{dots(ba["groups"])}
<p>Median first-week cost per target went from <b>${sb["median_total_usd"]:,.0f}</b> ({sb["targets"]} targets) to
<b>${sa["median_total_usd"]:,.0f}</b> ({sa["targets"]} targets). The spread is wide on both sides, so read the dots, not only the medians.</p>
<p class="note">{"<br>".join(E(c) for c in ba["caveats"])}</p>

<h2>Where an agent could help next, and where not</h2>
<table><tr><th>Stream</th><th>People hours</th><th>Agent share of cost</th></tr>{a_rows}</table>
<p>Reading and networking took the most hours with no agent at all. Reading is a fair next target: summarise and rank what is
worth reading. Networking is people talking to people, and the best agent there is no agent.</p>

<h2>Privacy: what was captured and what left the machine</h2>
<p>Raw events never leave the laptop. Before anything is classified or stored, personal sites are cut to a category (banking,
messaging), profile-page titles are dropped because they name people, and secrets, contact details, account IDs and client names
are masked. The query server reads only derived tables with no free text in them.</p>
<p>The first version missed two AWS secret keys I had pasted into chats: they have no prefix to match. A high-entropy rule now
catches them, and this test runs on every change:</p>
<details open><summary>Recall by type, on secrets planted in real event text</summary>
<table><tr><th>Type</th><th>Planted</th><th>Leaked</th><th>Recall</th></tr>{p_rows}</table></details>
<p class="note">Known limit: a random password with no label beside it looks like any other text. Patterns cannot catch it;
that needs a small model on the device.</p>

<h2>How sure is the classifier?</h2>
{acc_html}

<h2>Method</h2>
<p class="note">5-minute blocks, Malaysia time. A block counts if I did something in it, or if an agent I prompted in the last 15
minutes was still working. Each block goes to the stream and target most of its events point to; a prompt that names no target
inherits its session's main target. Agent cost is each model call at API list price, charged to the prompt that started it.
People cost uses an assumed ${summ["hourly_usd"]:.0f} per hour; the hours are the measurement, the rate is a choice. Day-job work happens on another machine and is not here.</p>
</main><div id="tip"></div></div>
<script>const tip=document.getElementById('tip');document.querySelectorAll('.hit').forEach(el=>{{
el.addEventListener('mousemove',e=>{{tip.textContent=el.dataset.tip;tip.style.display='block';tip.style.left=(e.clientX+12)+'px';tip.style.top=(e.clientY+12)+'px'}});
el.addEventListener('mouseleave',()=>tip.style.display='none')}});</script></body></html>"""
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "index.html").write_text(page, encoding="utf-8")
    print("wrote docs/index.html", "(names)" if names else "(anonymised)")


if __name__ == "__main__":
    main("--names" in sys.argv)
