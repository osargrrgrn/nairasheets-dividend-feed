"""Draft: for every calendar year, what is known about the dividend of every company on the exchange, and what is not.

    python3 -m collector.coverage OUTFOLDER      (reads historical_all.csv, list_dividends.csv, dividend_years.csv; writes coverage.csv, one line per company and year, and coverage_matrix.csv)

One company has one state per year, the first that fits:
    verified      a company paper states the dividend, or the exchange recorded a proposal the company had filed
    exchange      only the exchange's own lists or weekly reports show it (amount agrees with company papers in 99 of 100 cases that can be checked)
    proposed      a results form proposed it and nothing shows it was approved
    unresolved    something happened, and amount or day is missing or the papers disagree
    no_dividend   the company's report says none for the accounts year before, and nothing above speaks against it
    list_silent   the exchange's lists carried the company that year, and the last dividend they print afterwards is from before it. A strong hint, not proof: a list can miss one. Each year is tested against company papers, and where the lists missed more than one in ten, their silence is not used
    missing       listed that year, and no record either way. Never read as "no dividend"."""
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from .historic_lists import newest, sane

ROOT = Path(__file__).resolve().parent.parent
STATES = ("verified", "exchange", "proposed", "unresolved", "no_dividend", "list_silent", "missing")
PAPER = {"one_document", "two_documents", "notice_and_form", "payment_open", "form_and_list", "paper_and_list", "report_and_list", "amount_only"}
EXCHANGE = {"exchange_list", "weekly_report"}
BLACKOUT = 75      # days without a single change in any company's line: no list, or lists whose dividend columns nobody kept up (all of 2019)


def misfiled(marks):
    """Days whose sheet is a page of another year, filed at the wrong place: most companies on it that were seen before jump back by a year or more, together. One company doing so is a correction; a whole page is not."""
    by = defaultdict(lambda: [0, 0])
    for states in marks.values():
        top = ""
        for day, v, _ in states:
            n = newest(v)
            if top and n:
                by[day][1] += 1
                if (date.fromisoformat(top) - date.fromisoformat(n)).days > 300: by[day][0] += 1; continue
            top = max(top, n)
    return {day for day, (back, seen) in by.items() if back >= 2 and back > seen / 2}


def tidy(marks, wrong): return {t: kept for t, states in marks.items() for kept in [sane([tuple(s) for s in states if s[0] not in wrong])] if kept}


def listed(names, marks, year, wrong=frozenset()):
    """Companies the exchange's lists carried in that year, by the first and last day it printed them. A first or last day that is a misfiled page is replaced by the first or last good entry."""
    out = set()
    for t, n in names.items():
        good = [s[0] for s in marks.get(t, [])]; first, last = n["first"], n["last"]
        if first in wrong: first = min(good, default="")
        if last in wrong: last = max(good, default="")
        if first and last and first[:4] <= str(year) <= last[:4]: out.add(t)
    return out


def blackouts(marks):
    """[(last day before, first day after)]: the stretches in which no list, or no list with a dividend column kept up, was printed."""
    days = sorted({s[0] for v in marks.values() for s in v}); return [(a, b) for a, b in zip(days, days[1:]) if (date.fromisoformat(b) - date.fromisoformat(a)).days > BLACKOUT]


def silent(states, last, year, dark):
    """Do the lists show that this company's dividend did not change in that year? Each line prints the company's latest dividend, so a line printed after the year, with a dividend from before it, covers the whole year.
    When the line jumps from before the year to after it, the year is covered only if lists were printed all the while: in a stretch without lists, a dividend could have come and been replaced."""
    a, z = f"{year}-01-01", f"{year}-12-31"; seen = [(day, [x for x in (v.get(k) for k in ("exDiv", "paid", "finalDate", "interimDate")) if x]) for day, v, _ in states]
    if not seen or seen[0][0] > z or last <= z or any(a <= x <= z for _, ds in seen for x in ds): return False
    for i, (day, ds) in enumerate(seen):
        if ds and max(ds) > z:      # the first line that is already about a later dividend
            if i == 0: return False
            held = [(x, y) for x, y in dark if x < day <= y and seen[i - 1][0] <= x]      # the change came to light after a stretch without lists
            return not any(x < z and y > a for x, y in held)
    return True


def when(r): return r.get("qualification_date") or r.get("payment_date") or r.get("filed") or ""


def states(companies, year, rows, lists, years, in_lists=frozenset()):
    y = str(year); got = {}
    mine = defaultdict(list); [mine[r["ticker"]].append(r) for r in rows if when(r)[:4] == y]
    bare = {l["ticker"] for l in lists if l["kind"] == "no_amount" and when(l)[:4] == y}
    said = {r["ticker"]: r["status"] for r in years if int(r["financial_year"]) == year - 1}
    for t in companies | set(mine):
        p = {r["proof"] for r in mine[t]}
        got[t] = ("verified" if p & PAPER else "exchange" if p & EXCHANGE else "proposed" if "proposed_form" in p else "unresolved" if "disputed" in p or t in bare or said.get(t) in ("conflict", "paid") else "no_dividend" if said.get(t) == "none" else "list_silent" if t in in_lists else "missing")
    return got


def reported(weekly, reports, year):
    """(companies whose price a weekly report marked down for a dividend that year, were the reports of that year there?) At least nine in ten weeks must have been read, or their silence means nothing."""
    weeks = {w for w in reports if w[:4] == str(year)}; return {w["ticker"] for w in weekly if (w["qualification_date"] or w["first_seen"])[:4] == str(year)}, len(weeks) >= 47


def false_silence(rows, marks, last, dark, quiet=None):
    """Of the company years in which a company paper states a dividend that qualified, how many would the lists (or the test given) have called silent? {year: [silent, all]}"""
    out = defaultdict(lambda: [0, 0]); quiet = quiet or (lambda t, y: silent(marks.get(t, []), last.get(t, ""), y, dark))
    for t, y in {(r["ticker"], r["qualification_date"][:4]) for r in rows if r["proof"] in PAPER and r["qualification_date"] and r["use"] == "entitlement"}:
        if t not in marks or last.get(t, "")[:4] < y: continue
        out[int(y)][1] += 1; out[int(y)][0] += bool(quiet(t, int(y)))
    return dict(out)


TRUSTED = 0.10


def heard(tested, year):
    """Silence counts in a year only where it was put to the test and held: at most one in ten of the dividends that company papers prove would have been missed. Years before company papers exist cannot be tested;
    there the lists were kept the same way as in the first tested years, and the state stays a hint."""
    n = tested.get(year, [0, 0]); first = min((y for y, v in tested.items() if v[1] >= 10), default=9999)
    return n[0] / n[1] <= TRUSTED if n[1] >= 10 else year < first


def main():
    out = Path(sys.argv[1]); read = lambda n: list(csv.DictReader(open(out / n))); load = lambda n: json.loads((ROOT / "data/official" / n).read_text(encoding="utf-8"))
    rows, lists, years, raw, names = read("historical_all.csv"), read("list_dividends.csv"), read("dividend_years.csv"), load("list_dates.json"), load("official_names.json"); every, table = [], []
    wrong = misfiled(raw); marks = tidy(raw, wrong); dark = blackouts(marks); last = {t: n["last"] if n["last"] not in wrong else max((s[0] for s in marks.get(t, [])), default="") for t, n in names.items()}
    weekly, reports = (read("weekly_dividends.csv"), json.loads((out / "weekly_reports.json").read_text())) if (out / "weekly_reports.json").exists() else ([], []); told = {y: reported(weekly, reports, y) for y in range(2000, 2028)}
    newest = max(max(s[0] for s in v) for v in marks.values())
    def quiet(t, y):
        """No dividend that year in the lists; and none in the weekly reports, where those are there. A year in which the lists' columns were not kept up (or that is not over) rests on the reports, which are complete."""
        named, whole = told[y]; by_list = silent(marks.get(t, []), last.get(t, ""), y, dark)
        if not whole: return by_list
        if t in named or any(str(y) == (v.get(k) or "")[:4] for _, v, _ in marks.get(t, []) for k in ("exDiv", "paid")): return False
        return by_list or last.get(t, "") >= min(f"{y}-12-01", newest[:8] + "01")
    tested = false_silence(rows, marks, last, dark, quiet); alone = false_silence(rows, marks, last, dark)
    for y in range(2000, 2027):
        s = states(listed(names, marks, y, wrong), y, rows, lists, years, {t for t in names if heard(tested, y) and quiet(t, y)}); c = Counter(s.values()); n = [r for r in rows if when(r)[:4] == str(y)]
        every += [dict(year=y, ticker=t, state=k) for t, k in sorted(s.items())]
        table.append(dict(year=y, companies=len(s), **{k: c[k] for k in STATES}, dividends_from_papers=sum(r["proof"] in PAPER for r in n), dividends_from_exchange_lists=sum(r["proof"] in EXCHANGE for r in n), ready_to_calculate=sum(bool(r["qualification_date"]) and r["use"] != "proposal" for r in n)))
    for name, data in (("coverage.csv", every), ("coverage_matrix.csv", table)):
        with open(out / name, "w", newline="") as f: w = csv.DictWriter(f, list(data[0])); w.writeheader(); w.writerows(data)
    print("#", *table[0], sep="\t")
    for t in table: print(*t.values(), sep="\t")
    print("misfiled sheets", sorted(wrong)); print("dividend columns not kept up between", dark); print("false silence, lists and weekly reports", sorted(tested.items())); print("false silence, lists alone", sorted(alone.items()))


if __name__ == "__main__": main()
