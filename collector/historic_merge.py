"""Draft: puts the old results forms next to the dividends proved by notices. python3 -m collector.historic_merge OUTFOLDER   (reads historical_dividends.csv and dividend_forms.csv, writes historical_all.csv)

A form is a proposal. It adds the days a notice leaves out, and it never overrules a day a notice states. Alone it is listed as "proposed_form": what was proposed, not that it was paid.
Two forms of one company with one amount are one dividend; where they give different days, those days stay empty."""
import csv
import json
import re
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


def same_dividend(r, l):
    """Is a list's entry the dividend of this paper? Like is compared with like: qualification day with qualification day (15 days), payment day with payment day (15 days). Only when the two have no day of the same
    kind is one held against the other: a payment comes up to 200 days after the register closes, never before. A paper with no day at all is placed by the day it was filed."""
    rq, rp, lq, lp = r["qualification_date"], r["payment_date"], l["qualification_date"], l["payment_date"]
    if rq and lq: return gap(rq, lq) <= 15
    if rp and lp: return gap(rp, lp) <= 15
    if not lq and not lp: return when(r)[:4] == l["year"]
    after = lambda q, p: 0 <= (date.fromisoformat(p) - date.fromisoformat(q)).days <= 200
    if rq and lp: return after(rq, lp)
    if lq and rp: return after(lq, rp)
    return bool(r["filed"]) and -60 <= (date.fromisoformat(lq or lp) - date.fromisoformat(r["filed"])).days <= 200      # some papers are filed after the day itself


def settle(row, held):
    """A dividend only the exchange's list shows, and a company paper that was held back because one of its fields was unclear. Where both are the same dividend, each settles the other:
    the list prints two decimals, so a paper's exact amount that rounds to it is the amount (1.5 kobo is printed as 0.02); and a payment day the paper states without a warning is the payment day.
    Papers that name two amounts, or whose qualification day is another one, settle nothing."""
    a = float(row["dividend_per_share"]); q = row["qualification_date"]; fit = []
    for e in held:
        unsure = " ".join(e.get("unverified") or []); b = float(e["dividend_per_share"])
        if e["ticker"] != row["ticker"] or e["currency"] != "NGN" or "competing amounts" in unsure or "different amounts" in unsure or not q or abs(a - b) > 0.005 + 1e-9: continue
        days = [e.get("qualification_date"), *re.findall(r"(20\d\d-\d\d-\d\d)", next((u for u in e.get("unverified") or [] if u.startswith("qualification_date")), ""))]
        if q in days: fit.append(e)
    if not fit or len({float(e["dividend_per_share"]) for e in fit}) > 1: return False
    exact = float(fit[0]["dividend_per_share"]); pays = {e["payment_date"] for e in fit if e.get("payment_date") and not any(u.startswith("payment_date") for u in e.get("unverified") or [])}
    row["dividend_per_share"] = exact; row["proof"] = "paper_and_list"; row["documents"] = 1 + len(fit); row["source_url"] = fit[0]["source_url"]
    if len(pays) == 1 and not row["payment_date"] and 0 <= (date.fromisoformat(min(pays)) - date.fromisoformat(q)).days <= 300: row["payment_date"] = pays.pop()
    return True


def add_lists(rows, listed, until, held=()):
    """The exchange's own lists, for what no company paper gives. They never change a day or an amount that a paper states.
    A paper without days gets the list's day (as an estimate); a dividend no paper has is added as "exchange_list". Only before the day the live feed starts."""
    notes = Counter(); fresh = []
    for l in listed:
        w = l["qualification_date"] or l["payment_date"] or l["year"] + "-12-31"
        if not l["dividend_per_share"] or w >= until: continue
        a = float(l["dividend_per_share"]); same = [r for r in rows if r["ticker"] == l["ticker"] and r["currency"] == "NGN" and abs(float(r["dividend_per_share"]) - a) < 0.006 and same_dividend(r, l)]
        near = [r for r in rows if r["ticker"] == l["ticker"] and (r["qualification_date"] or r["payment_date"]) and same_dividend(r, l)]
        if len(same) == 1:
            r = same[0]; notes["agrees with a paper"] += 1
            if r["proof"] == "proposed_form": r["proof"] = "form_and_list"; notes["proposal the exchange then recorded"] += 1
            if not r["qualification_date"] and l["qualification_date"]: r["qualification_date"] = l["qualification_date"]; r["qualification_from"] = "derived"; notes["day added"] += 1
            if not r["payment_date"] and l["payment_date"] and "disagree" not in r["note"]: r["payment_date"] = l["payment_date"]
        elif same or near: notes["a paper says otherwise"] += 1
        else: notes["new"] += 1; fresh.append({k: "" for k in rows[0]} | dict(ticker=l["ticker"], dividend_per_share=a, currency="NGN", dividend_type=l["dividend_type"], qualification_date=l["qualification_date"], qualification_from="derived" if l["qualification_date"] else "", payment_date=l["payment_date"],
            filed="" if l["qualification_date"] or l["payment_date"] else w, status="recorded", proof="exchange_list", documents=1, tax="unsaid", source_url="NGX daily official list, " + l["first_seen"]))
    notes["settled with a held paper"] = sum(settle(r, held) for r in fresh)
    rows += fresh
    for r in rows: r["use"] = use(r)
    return sorted(rows, key=lambda r: (r["ticker"], when(r))), notes


def main():
    out = Path(sys.argv[1]); read = lambda n: list(csv.DictReader(open(out / n)))
    rows, notes = merge(read("historical_dividends.csv"), read("dividend_forms.csv"))
    if (out / "list_dividends.csv").exists(): rows, more = add_lists(rows, read("list_dividends.csv"), "2024-01-01", json.load(open(out / "historical_held.json")) if (out / "historical_held.json").exists() else ()); print("lists", dict(more))
    with open(out / "historical_all.csv", "w", newline="") as f: w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    print("dividends", len(rows), dict(notes)); print(Counter(r["proof"] for r in rows), Counter(r["use"] for r in rows))
    by = {}
    for r in rows: by.setdefault(when(r)[:4], Counter())["who qualified known" if r["qualification_date"] else "amount only"] += 1
    for y in sorted(by): print(y, dict(by[y]))


if __name__ == "__main__": main()
