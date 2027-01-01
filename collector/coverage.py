"""Draft: for every calendar year, what is known about the dividend of every company on the exchange, and what is not.

    python3 -m collector.coverage OUTFOLDER      (reads historical_all.csv, list_dividends.csv, dividend_years.csv; writes coverage.csv, one line per company and year, and coverage_matrix.csv)

One company has one state per year, the first that fits:
    verified      a company paper states the dividend, or the exchange recorded a proposal the company had filed
    exchange      only the exchange's own list shows it (amount agrees with company papers in 99 of 100 cases that can be checked)
    proposed      a results form proposed it and nothing shows it was approved
    unresolved    something happened, and amount or day is missing or the papers disagree
    no_dividend   the company's report says none for the accounts year before, and nothing above speaks against it
    list_silent   the exchange's month-end lists carried the company that year and show no dividend. A strong hint, not proof: a list can miss one
    missing       listed that year, and no record either way. Never read as "no dividend"."""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATES = ("verified", "exchange", "proposed", "unresolved", "no_dividend", "list_silent", "missing")
WATCHED = range(2000, 2013)      # the years the month-end lists run through from January to December
PAPER = {"one_document", "two_documents", "notice_and_form", "payment_open", "form_and_list", "paper_and_list", "amount_only"}


def listed(marks, counts, year):
    """Companies the exchange's lists carried in that year. The lists keep changes only, so a company counts from its first entry to its last, and to the end of a source when it is still in the next one."""
    out = set()
    for t in set(marks) | set(counts):
        days = [s[0] for s in marks.get(t, [])] + [s[0] for s in counts.get(t, [])]
        if days and min(days)[:4] <= str(year) <= max(days)[:4]: out.add(t)
    return out


def when(r): return r.get("qualification_date") or r.get("payment_date") or r.get("filed") or ""


def states(companies, year, rows, lists, years, in_lists=frozenset()):
    y = str(year); got = {}
    mine = defaultdict(list); [mine[r["ticker"]].append(r) for r in rows if when(r)[:4] == y]
    bare = {l["ticker"] for l in lists if l["kind"] == "no_amount" and when(l)[:4] == y}
    said = {r["ticker"]: r["status"] for r in years if int(r["financial_year"]) == year - 1}
    for t in companies | set(mine):
        p = {r["proof"] for r in mine[t]}
        got[t] = ("verified" if p & PAPER else "exchange" if "exchange_list" in p else "proposed" if "proposed_form" in p else "unresolved" if t in bare or said.get(t) in ("conflict", "paid") else "no_dividend" if said.get(t) == "none" else "list_silent" if year in WATCHED and t in in_lists else "missing")
    return got


def main():
    out = Path(sys.argv[1]); read = lambda n: list(csv.DictReader(open(out / n))); load = lambda n: json.loads((ROOT / "data/official" / n).read_text(encoding="utf-8"))
    rows, lists, years, marks, counts = read("historical_all.csv"), read("list_dividends.csv"), read("dividend_years.csv"), load("list_dates.json"), load("share_counts.json"); every, table = [], []
    for y in range(2000, 2027):
        s = states(listed(marks, counts, y), y, rows, lists, years, listed(marks, {}, y)); c = Counter(s.values()); n = [r for r in rows if when(r)[:4] == str(y)]
        every += [dict(year=y, ticker=t, state=k) for t, k in sorted(s.items())]
        table.append(dict(year=y, companies=len(s), **{k: c[k] for k in STATES}, dividends_from_papers=sum(r["proof"] in PAPER for r in n), dividends_from_exchange_lists=sum(r["proof"] == "exchange_list" for r in n), ready_to_calculate=sum(bool(r["qualification_date"]) and r["use"] != "proposal" for r in n)))
    for name, data in (("coverage.csv", every), ("coverage_matrix.csv", table)):
        with open(out / name, "w", newline="") as f: w = csv.DictWriter(f, list(data[0])); w.writeheader(); w.writerows(data)
    for t in table: print(*t.values(), sep="\t")


if __name__ == "__main__": main()
