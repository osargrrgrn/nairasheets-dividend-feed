"""Draft: puts the old results forms next to the dividends proved by notices. python3 -m collector.historic_merge OUTFOLDER   (reads historical_dividends.csv and dividend_forms.csv, writes historical_all.csv)

A form is a proposal. It adds the days a notice leaves out, and it never overrules a day a notice states. Alone it is listed as "proposed_form": what was proposed, not that it was paid.
Two forms of one company with one amount are one dividend; where they give different days, those days stay empty."""
import csv
import sys
from collections import Counter
from datetime import date
from pathlib import Path


def gap(a, b): return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
def when(r): return r.get("qualification_date") or r.get("payment_date") or r.get("filed") or ""


def one_form(forms):
    """The forms with every dividend once."""
    out = []
    for f in sorted(forms, key=lambda f: (f["ticker"], when(f), f.get("qualification_from") != "stated")):
        twin = next((o for o in out if o["ticker"] == f["ticker"] and float(o["dividend_per_share"]) == float(f["dividend_per_share"]) and when(o) and when(f) and gap(when(o), when(f)) <= 60), None)
        if not twin: out.append({**f, "clash": set()}); continue
        for k in ("qualification_date", "payment_date"):
            if not f[k] or f[k] == twin[k]: continue
            stated = k == "qualification_date" and twin[k] and twin["qualification_from"] != f["qualification_from"]
            if not twin[k] or stated and f["qualification_from"] == "stated": twin[k] = f[k]
            elif not stated: twin["clash"].add(k)
            if k == "qualification_date" and f["qualification_from"] == "stated": twin["qualification_from"] = "stated"
    for o in out:
        for k in o.pop("clash"): o[k] = ""
        if not o["qualification_date"]: o["qualification_from"] = ""
    return out


def use(r):
    """What a record may be used for. Only "entitlement" may ever be counted as dividend income; the others are shown and never added up.
    estimate: the qualification day was worked out from the closing of the register. proposal: nobody has shown it was approved. amount_only: no day."""
    if r["proof"] == "proposed_form": return "proposal"
    if not r["qualification_date"]: return "amount_only"
    return "estimate" if r["qualification_from"] == "derived" else "entitlement"


def merge(rows, forms):
    rows = [dict(r, qualification_from="stated" if r["qualification_date"] else "") for r in rows]; notes = Counter()
    for f in one_form(forms):
        d = when(f)
        if not d: notes["form without a day"] += 1; continue
        same = [r for r in rows if r["ticker"] == f["ticker"] and r["currency"] == "NGN" and abs(float(r["dividend_per_share"]) - float(f["dividend_per_share"])) < 1e-6 and when(r) and gap(when(r), d) <= 150]
        if len(same) > 1: notes["fits several"] += 1; continue
        if not same:
            notes["new"] += 1; rows.append({k: "" for k in rows[0]} | dict(ticker=f["ticker"], dividend_per_share=float(f["dividend_per_share"]), currency="NGN", qualification_date=f["qualification_date"], qualification_from=f["qualification_from"], payment_date=f["payment_date"], proof="proposed_form", documents=1, tax="unsaid", source_url=f["source_url"], note="from the exchange's results form; approval and payment not seen")); continue
        r = same[0]; filled = [k for k in ("qualification_date", "payment_date") if not r[k] and f[k]]; differ = [k for k in ("qualification_date", "payment_date") if r[k] and f[k] and r[k] != f[k] and not (k == "qualification_date" and f["qualification_from"] == "derived")]
        if differ: notes["another day than the notice"] += 1; r["note"] = "; ".join(x for x in (r["note"], "the results form gives " + ", ".join(f"{k} {f[k]}" for k in differ)) if x); continue
        if "payment_date" in filled and "disagree" in r["note"]: filled.remove("payment_date")
        for k in filled: r[k] = f[k]
        if "qualification_date" in filled: r["qualification_from"] = f["qualification_from"]
        if filled: notes["days added"] += 1; r["proof"] = "notice_and_form"; r["documents"] = int(r["documents"] or 1) + 1
        else: notes["agrees"] += 1; r["documents"] = int(r["documents"] or 1) + 1
    for r in rows: r["use"] = use(r)
    return sorted(rows, key=lambda r: (r["ticker"], when(r))), notes


def main():
    out = Path(sys.argv[1]); read = lambda n: list(csv.DictReader(open(out / n)))
    rows, notes = merge(read("historical_dividends.csv"), read("dividend_forms.csv"))
    with open(out / "historical_all.csv", "w", newline="") as f: w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    print("dividends", len(rows), dict(notes)); print(Counter(r["proof"] for r in rows), Counter(r["use"] for r in rows))
    by = {}
    for r in rows: by.setdefault(when(r)[:4], Counter())["who qualified known" if r["qualification_date"] else "amount only"] += 1
    for y in sorted(by): print(y, dict(by[y]))


if __name__ == "__main__": main()
