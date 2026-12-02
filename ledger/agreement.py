"""Score the classifier against the person's hand labels (data/labels.json from data/label.html)."""
import json, sys
from collections import Counter


def main(labels="data/labels.json"):
    truth = json.load(open(labels))
    pred = json.load(open("data/label-sample.json"))
    rows = [(pred[b], truth[b]) for b in truth if truth[b][0]]
    n = len(rows)
    s_ok = sum(p[0] == t[0] for p, t in rows)
    c_ok = sum((p[1] or None) == (t[1] or None) for p, t in rows)
    confusions = Counter((p[0], t[0]) for p, t in rows if p[0] != t[0])
    out = {"n": n, "stream_agree": s_ok / n, "company_agree": c_ok / n,
           "top_confusions": [{"predicted": a, "actual": b, "count": k} for (a, b), k in confusions.most_common(5)]}
    if confusions:
        (a, b), k = confusions.most_common(1)[0]
        out["note"] = f"The most common miss: {k} blocks of {b} read as {a}."
    json.dump(out, open("data/agreement.json", "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
