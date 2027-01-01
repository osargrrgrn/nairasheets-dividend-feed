"""Draft: dividends from NGX's own weekly market reports, July 2014 to today. Nothing here is read by the live collector or feed.

    python3 -m collector.historic_weekly PASSAGES OUTFOLDER     (PASSAGES: folder with the logs of the read-only job "Share actions"; writes weekly_dividends.csv)

Each report names the shares whose price was marked down for a dividend that week:
    to early 2018    COMPANY  CLOSURE DATE  DIVIDEND  BONUS  PAYMENT DATE  AGM DATE  EX-DIV PRICE
    since then       S/N  Security  Closure Date (or Ex-Div Date)  Last Close Price  Dividend  [Bonus]  Ex-div Price
The closure day is the first day without the dividend, so the day that counted is the trading day before it: worked out, and marked "derived". The exchange marks a price down only when the shares really go
ex-dividend, so an entry shows that it happened. The two day columns before 2018 are taken by their heading; some reports swapped them, so a payment day is kept only when it is not before the meeting.
Amounts are printed in full ("N0.075"), unlike in the daily lists. Prices are not kept."""
import csv
import glob
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from .historic_forms import before

from .weekly_list import announcements, company, entries, week_of      # noqa: E402


# Reports of 2013 and early 2014, which the exchange's own library no longer holds: kept as rows, in the report's own columns, with the address of the copy they were read from. The prices are left out.
ELSEWHERE = Path(__file__).resolve().parent.parent / "data/official/weekly_reports_elsewhere.json"


def main():
    from .share_actions import issuer
    out = Path(sys.argv[2]); rows, lost, reports, read, notes = {}, Counter(), 0, set(), {}
    def sources():
        for f in sorted(glob.glob(str(Path(sys.argv[1]) / "*.log"))): yield from open(f, encoding="utf-8", errors="ignore")
        for d in json.loads(ELSEWHERE.read_text(encoding="utf-8")): yield "DOC " + json.dumps([d["name"], "", True]); yield "PASSAGE " + json.dumps(dict(d, weekly=True))
    for l in sources():
        i = l.find("DOC [")
        if i >= 0:
            d = json.loads(l[i + 4:])
            if d[2] and week_of(d[0], ""): read.add(week_of(d[0], ""))      # a report that was read, whether or not it names a dividend
            continue
        i = l.find("PASSAGE {")
        if i < 0: continue
        d = json.loads(l[i + 8:])
        if not d["weekly"]: continue
        reports += 1; week = week_of(d["name"], " ".join(d["text"]))
        for a in (a for part in d["text"] for a in announcements(part, week)):
            t = company(a["name"], issuer)
            if t: notes[t, a["amount"], a["qualification"] or a["closure"], a["payment"]] = dict(ticker=t, dividend_per_share=a["amount"], dividend_type="interim" if a["interim"] else "final", qualification_date=a["qualification"] or before(a["closure"]), stated="yes" if a["qualification"] else "", payment_date=a["payment"], first_seen=week, source_url=d["url"])
        for part in d["text"]:
            for e in entries(part, week):
                t = company(e["name"], issuer)
                if not t: lost[e["name"]] += 1; continue
                if not e["ex"] and any(k[0] == t and k[2] == e["amount"] and k[1][:4] == week[:4] for k in rows): continue
                rows.setdefault((t, e["ex"], e["amount"]), dict(ticker=t, dividend_per_share=e["amount"], dividend_type="special" if "special" in e["word"] else "interim" if "interim" in e["word"] else "final" if "final" in e["word"] else "dividend", ex_date=e["ex"], qualification_date=before(e["ex"]) if e["ex"] else "", payment_date=e["payment"], first_seen=week, doubtful="yes" if e.get("doubtful") else "", source_url=d["url"]))
    notes = [notes[k] for k in sorted(notes)]
    with open(out / "weekly_notices.csv", "w", newline="") as f: w = csv.DictWriter(f, ["ticker", "dividend_per_share", "dividend_type", "qualification_date", "stated", "payment_date", "first_seen", "source_url"]); w.writeheader(); w.writerows(notes)
    (out / "weekly_reports.json").write_text(json.dumps(sorted(read)))
    rows = [rows[k] for k in sorted(rows)]
    with open(out / "weekly_dividends.csv", "w", newline="") as f: w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    print("notices in the reports", len(notes), "with payment day", sum(bool(n["payment_date"]) for n in notes))
    print("weekly reports", reports, "dividends", len(rows), "with payment day", sum(bool(r["payment_date"]) for r in rows), sorted(Counter((r["ex_date"] or r["first_seen"])[:4] for r in rows).items())); print("company not known", lost.most_common(40))


if __name__ == "__main__": main()
