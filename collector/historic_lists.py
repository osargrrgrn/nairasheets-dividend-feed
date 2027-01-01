"""Draft: dividends from the exchange's own price lists, 2000 to today. Nothing here is read by the live collector or feed.

    python3 -m collector.historic_lists OUTFOLDER      (reads data/official/list_dates.json, writes list_dividends.csv; with historical_all.csv there, also says how often the two agree)

For every company the exchange printed the day the shares last went ex-dividend, the day the last dividend was paid and its amount. Each time those change, a dividend happened. What a list can and cannot say:
    ex day      the first day a buyer no longer gets the dividend. The last day that counted is the working day before it: worked out here, so it is marked "derived"
    paid        the day in the paid column. Right in the month-end sheets (to November 2013). In the daily lists since June 2014 it is only the day after the ex day (468 of 478 differ from the company's
                own payment day), so there it is used to pair the columns and then left out
    31 December in the paid column stands for "this year, day not given": 110 entries carry it, on weekends and holidays too. The year is kept, the day is not
    amount      gross, in naira, as printed that month. Never adjusted for later bonuses or splits
A change seen in a list proves that the exchange recorded it. It is not a company paper, so it is kept as its own kind of proof and never overrules one.
    complete      ex day, payment day and amount fit together
    no_ex_day     the exchange printed payment day and amount, and no new ex day: it stopped updating that column for some companies after 2011
    year_only     the amount, and 31 December for the day: paid in that year
    no_amount     a new ex day, and no amount or payment day before the next change"""
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from .historic_forms import before      # weekends and the public holidays whose day is fixed

ROOT = Path(__file__).resolve().parent.parent
LONGEST = 200      # days from ex day to payment; longer than that, the two belong to different dividends
FIELDS = ["ticker", "dividend_per_share", "dividend_type", "ex_date", "qualification_date", "payment_date", "year", "kind", "first_seen", "list"]


def d(s): return date.fromisoformat(s)


def stand_in(p): return p.endswith("-12-31")


def newest(v): return max([v[k] for k in ("exDiv", "paid", "finalDate", "interimDate") if v.get(k) and not stand_in(v[k])] or [""])


def sane(states):
    """The states in order, without the pages of another month that were filed at the wrong place: there every date of the company jumps back by a year or more, and the next list jumps forward again."""
    out, top = [], ""
    for day, v, kind in states:
        n = newest(v)
        if top and n and (d(top) - d(n)).days > 300: continue
        if n and (d(n) - d(day)).days > 60: continue      # a date in the future of its own list is a misprint
        out.append((day, v, kind)); top = max(top, n)
    return out


def payments(v):
    """[(day paid, amount, type)] of one state. The month-end sheet has a day for each column, the daily list one day for both."""
    out = []
    for k, dk in (("interim", "interimDate"), ("final", "finalDate")):
        try: a = float((v.get(k) or "0").replace(",", ""))
        except ValueError: a = 0
        p = v.get(dk) or v.get("paid") or ""
        if a > 0 and p: out.append((p, a, k))
    return out


def dividends(ticker, states):
    """Every dividend the lists show, oldest first."""
    out, had, exs, old = [], set(), {}, None
    for day, v, kind in sane(states):
        ex = v.get("exDiv") or ""; now = payments(v)
        if ex and ex not in exs: exs[ex] = dict(seen=day, used=None, kind=kind)
        if old is None:      # what stood in the first list happened before it; it counts like any other
            old = set()
        for p, a, t in now:
            if (p, a) in had or (p, a) in old: continue
            again = next((e for e in reversed(out) if e["dividend_per_share"] == a and e["payment_date"] and (abs((d(e["payment_date"]) - d(p)).days) <= 45 or (e["payment_date"][:4] == p[:4] and (stand_in(p) or stand_in(e["payment_date"]))))), None)
            if again:      # the same dividend with a corrected payment day
                if not stand_in(p): again["payment_date"] = p
                had.add((p, a)); continue
            fit = [x for x in exs if 0 <= (d(p) - d(x)).days <= LONGEST]; x = max(fit) if fit else ""
            if x and exs[x]["used"] not in (None, p): x = ""
            if x: exs[x]["used"] = p
            had.add((p, a)); out.append(dict(ticker=ticker, dividend_per_share=a, dividend_type=t, ex_date=x, qualification_date=before(x) if x else "", payment_date=p, kind="complete" if x else "no_ex_day", first_seen=day, list=kind))
    for x, e in exs.items():
        if not e["used"]: out.append(dict(ticker=ticker, dividend_per_share="", dividend_type="", ex_date=x, qualification_date=before(x), payment_date="", kind="no_amount", first_seen=e["seen"], list=e["kind"]))
    return sorted(out, key=lambda e: e["ex_date"] or e["payment_date"])


def everything(marks):
    out = [e for t in sorted(marks) for e in dividends(t, [tuple(s) for s in marks[t]])]
    for e in out:
        e["year"] = (e["ex_date"] or e["payment_date"])[:4]
        if e["list"] == "daily" or stand_in(e["payment_date"]): e["payment_date"] = ""
        if e["kind"] == "no_ex_day" and not e["payment_date"]: e["kind"] = "year_only"
    return out


def with_news(rows, leads):
    """An amount the exchange's list left out, from a dated news report of the company's own filing. The two must name the same closing day (3 days apart at most); a report that fits nothing stays a lead."""
    used = []
    for l in leads:
        if not l.get("ticker") or not l["closure_from"]: continue
        fit = [r for r in rows if r["ticker"] == l["ticker"] and r["ex_date"] and abs((d(r["ex_date"]) - d(l["closure_from"])).days) <= 3]
        if len(fit) != 1: continue
        r = fit[0]; a = float(l["dividend_kobo"]) / 100
        if r["kind"] == "no_amount": r.update(dividend_per_share=a, payment_date=l["payment_date"], kind="complete", list=r["list"] + "+news"); used.append((l["ticker"], "amount added"))
        else: used.append((l["ticker"], "agrees" if abs(r["dividend_per_share"] - a) < 1e-9 else "differs"))
    for r in [r for r in rows if r["kind"] == "year_only" and any(o is not r and o["ticker"] == r["ticker"] and o["year"] == r["year"] and o["dividend_per_share"] == r["dividend_per_share"] for o in rows)]: rows.remove(r)
    return used


def compare(rows, known):
    """How the lists do against dividends proved by company papers: same company and qualification day within a week."""
    mine = defaultdict(list); [mine[r["ticker"]].append(r) for r in rows if r["dividend_per_share"]]; c, off = Counter(), []
    for k in known:
        q = k["qualification_date"]; p = k["payment_date"]; a = float(k["dividend_per_share"])
        near = [r for r in mine[k["ticker"]] if (r["qualification_date"] and q and abs((d(r["qualification_date"]) - d(q)).days) <= 7) or (r["payment_date"] and p and abs((d(r["payment_date"]) - d(p)).days) <= 7)]
        if not near: c["not in the lists"] += 1; continue
        r = min(near, key=lambda r: abs(r["dividend_per_share"] - a)); same = abs(r["dividend_per_share"] - a) < 0.006; c["amount agrees" if same else "amount differs"] += 1
        if same and r["qualification_date"] and q: c["qualification day " + ("same" if r["qualification_date"] == q else f"{(d(r['qualification_date']) - d(q)).days:+d}")] += 1
        if same and r["payment_date"] and p: c["payment day " + ("same" if r["payment_date"] == p else "differs")] += 1
        if not same: off.append((k["ticker"], q, p, a, r["dividend_per_share"], r["qualification_date"], r["payment_date"]))
    return c, off


def main():
    out = Path(sys.argv[1]); marks = json.loads((ROOT / "data/official/list_dates.json").read_text(encoding="utf-8"))
    rows = everything(marks); used = with_news(rows, list(csv.DictReader(open(ROOT / "data/historic_leads.csv")))); print("news reports", dict(Counter(k for _, k in used)), [t for t, k in used if k == "differs"])
    with open(out / "list_dividends.csv", "w", newline="") as f: w = csv.DictWriter(f, FIELDS); w.writeheader(); w.writerows(rows)
    by = defaultdict(Counter); [by[r["year"]].update([r["kind"]]) for r in rows]
    for y in sorted(by): print(y, dict(by[y]))
    if (out / "historical_all.csv").exists():
        c, off = compare(rows, [r for r in csv.DictReader(open(out / "historical_all.csv")) if r["use"] == "entitlement" and r["currency"] == "NGN"]); print(sorted(c.items(), key=lambda x: -x[1])); [print("  DIFFERS", *x) for x in off[:40]]


if __name__ == "__main__": main()
