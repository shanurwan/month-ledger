"""Write a local labelling page: 60 random attended 5-minute blocks with their redacted events.
The person picks the true stream and company for each; the page downloads labels.json. Then agreement.py scores
the classifier against those labels. Nothing leaves the machine; the page has no network calls.
"""
import html, json, random, sys
from collections import defaultdict
from datetime import datetime
sys.path.insert(0, "ledger")
from discover import BLOCK, MYT, COMPANIES, stream_of, company_of  # noqa: E402

STREAMS = ["applications", "proof-of-work builds", "open source", "hackathons", "research and reading",
           "networking", "personal", "other"]


def main(n=60, seed=11):
    evs = [json.loads(l) for l in open("data/events.jsonl", encoding="utf-8")]
    by_block = defaultdict(list)
    for e in evs:
        if e["actor"] == "human":
            b = int(datetime.fromisoformat(e["ts"].replace("Z", "+00:00")).timestamp()) // BLOCK
            by_block[b].append(e)
    pred = {}
    for r in map(json.loads, open("data/blocks.jsonl")):
        if not r.get("agent_only"):
            pred[int(datetime.fromisoformat(r["t"]).timestamp()) // BLOCK] = (r["stream"], r["company"])
    blocks = random.Random(seed).sample(sorted(b for b in by_block if b in pred), n)
    json.dump({str(b): pred[b] for b in blocks}, open("data/label-sample.json", "w"))
    opts = "".join(f"<option>{html.escape(s)}</option>" for s in STREAMS)
    copts = "<option value=''>(none)</option>" + "".join(f"<option>{html.escape(c)}</option>" for c in COMPANIES) + "<option>(general job search)</option>"
    cards = []
    for i, b in enumerate(blocks, 1):
        t = datetime.fromtimestamp(b * BLOCK, MYT).strftime("%a %d %b %H:%M")
        lines = "".join(f"<li><b>{e['source']}</b> {html.escape(e.get('text', '')[:220])}</li>" for e in by_block[b][:8])
        cards.append(f"<section data-b='{b}'><h3>{i}. {t}</h3><ul>{lines}</ul>"
                     f"<label>Stream <select class=s><option value=''>choose</option>{opts}</select></label> "
                     f"<label>Company <select class=c>{copts}</select></label></section>")
    page = f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>Label 60 blocks</title><style>
body{{font:14px system-ui;max-width:860px;margin:24px auto;padding:0 16px}} section{{border:1px solid #ccc;border-radius:8px;padding:8px 12px;margin:10px 0}}
li{{margin:2px 0;word-break:break-all}} h3{{margin:4px 0}} button{{font-size:16px;padding:8px 16px}}</style></head><body>
<h1>What was I really doing?</h1><p>For each 5-minute block, pick the stream and the company it was for. The classifier's guess is hidden.
Then press <b>Download labels</b> and save labels.json into the project's data folder.</p>{''.join(cards)}
<p id=left></p><button onclick=dl()>Download labels</button><script>
function dl(){{const out={{}};let missing=0;document.querySelectorAll('section').forEach(s=>{{const st=s.querySelector('.s').value;
if(!st)missing++;out[s.dataset.b]=[st,s.querySelector('.c').value||null]}});
if(missing&&!confirm(missing+' blocks unlabelled. Download anyway?'))return;
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(out)],{{type:'application/json'}}));a.download='labels.json';a.click()}}
</script></body></html>"""
    open("data/label.html", "w", encoding="utf-8").write(page)
    print("wrote data/label.html with", n, "blocks")


if __name__ == "__main__":
    main()
