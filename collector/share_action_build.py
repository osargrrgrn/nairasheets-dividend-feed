"""Step 3 of the share-action collector: from the readings of a run to a draft list of actions and a coverage table. Writes review files only; nothing the
app or the feed uses.

    python -m collector.share_action_build <run log> <output folder>
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from .share_actions import build, file_issuer, issuer, year_of


def weeks(docs):
    """Week-ending days of the exchange's reports, from the file names. A file filed more than half a year away from the day in its name was named wrongly
    (NGX has a few: "03-06-2021" holds June 2022) and is not counted as cover for the day it claims."""
    named = {(date(int(m[3]), int(m[2]), int(m[1])), d[1]) for d in docs if d[2] for m in [re.search(r"(\d\d)-(\d\d)-(20\d\d)", d[0])] if m}
    return sorted({d for d, filed in named if abs((date.fromisoformat(filed) - d).days) <= 183})


def gaps(days, most=11):
    return [(a, b) for a, b in zip(days, days[1:]) if (b - a).days > most]


def main():
    log, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    rows, docs, failed = [], [], 0
    for l in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if l.startswith("READING "): rows.append(json.loads(l[8:]))
        elif l.startswith("DOC "): docs.append(json.loads(l[4:]))
        elif l.startswith(("FAILED ", "EMPTY ")): failed += 1
    acts, unreadable = build(rows)
    (out / "share_actions_draft.json").write_text(json.dumps({"note": "DRAFT for review. Not used by the app or the feed. A listing date is the exchange's, not a credit date. A price adjustment is a fact about the price, never proof that shares were issued.", "actions": acts, "unreadable": [dict(name=r["name"], url=r["url"], quote=r["quote"][:300]) for r in unreadable]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    wk = weeks(docs); by_week = Counter(d.year for d in wk)
    filings = defaultdict(set)
    for name, day, weekly, _ in docs:
        if weekly: continue
        t, key = issuer(file_issuer(name))
        if t or key: filings[(t or key, day[:4])].add(name)
    events = defaultdict(list)
    for a in acts: events[(a["issuer"], year_of(a))].append(a)
    with (out / "share_action_coverage.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(["issuer", "year", "official_filings_read", "weekly_reports_read_that_year", "actions", "clear", "on_hold", "cancelled", "detail"])
        for who, y in sorted(set(filings) | set(events)):
            e = events.get((who, y), [])
            w.writerow([who, y, len(filings.get((who, y), ())), by_week.get(int(y), 0), len(e), sum(not a["hold"] and a["status"] != "CANCELLED" for a in e), sum(bool(a["hold"]) for a in e), sum(a["status"] == "CANCELLED" for a in e),
                        "; ".join(f"{a['kind']} {'%d for %d' % tuple(a['ratio']) if a['ratio'] else '?'} {a['status']}" + (f" [{', '.join(a['hold'])}]" if a["hold"] else "") for a in e)])
    print("actions", len(acts), dict(Counter(a["kind"] for a in acts)), dict(Counter(a["status"] for a in acts)), "on hold", sum(bool(a["hold"]) for a in acts), "unreadable", len(unreadable), "documents", len(docs), "not read", failed)
    print("weekly reports", len(wk), wk[0], "to", wk[-1], "by year", dict(sorted(by_week.items())), "gaps", [(str(a), str(b)) for a, b in gaps(wk)])
    y = defaultdict(Counter)
    for a in acts:
        c = y[year_of(a)]; c[a["kind"]] += 1; c["held" if a["hold"] else a["status"]] += 1
    for k in sorted(y): print(k, dict(y[k]))
    print("issuers", len({a["issuer"] for a in acts}), "without a current symbol", sorted({a["issuer"] for a in acts if not a["has_symbol"]}))


if __name__ == "__main__":
    main()
