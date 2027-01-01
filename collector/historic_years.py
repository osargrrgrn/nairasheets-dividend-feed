"""Draft: what the annual reports say about each company's dividend for each financial year. Amounts and "no dividend" only: a five-year table gives no days, so nothing here says who qualified.

    python3 -m collector.historic_years LOGFOLDER OUTFOLDER

    paid       an amount per share is stated for that financial year
    none       the report says no dividend, or its table shows a dash for that year
    conflict   two reports differ (paid during the year against proposed for it, or an amount restated after a bonus). Kept, never chosen between
A financial year is the year the accounts end in; the dividend is usually paid the year after. A company-year that is not listed has no record: that is not the same as no dividend."""
import csv
import glob
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

YEAR = r"(?:19[89]\d|20[0-3]\d)"
LINE = re.compile(r"(?i)^\W*(?:(?:declared|proposed|gross|total|ordinary|actual)\s+)*dividends?\s*(?:declared|proposed|paid|payable)?\s*(?:per\s+(?:ordinary\s+)?(?:\w+\s+)?share)?(?P<rest>.*)$")
OUT = re.compile(r"(?i)cover|pay-?\s*out|yield|adjusted|interim|final|reserve|receiv|unclaimed|income|revenue|based|calculated|computed|represent|preference")
CELL = re.compile(r"(?i)(?<![\w.,])(?:N|₦)?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(k(?:obo)?)?(?![\w,])|(?<![\w.])(-|–|—|nil)(?![\w.])")


def header(lines):
    """The years over the columns: the first line naming at least three years that run down or up one at a time. A second set for the parent company has to repeat the first."""
    for l in lines:
        ys = [int(y) for y in re.findall(rf"(?<!\d){YEAR}(?!\d)", l)]
        for n in ([len(ys)] if len(ys) < 6 else [len(ys), len(ys) // 2]):
            if n < 3 or len(ys) % n or ys != ys[:n] * (len(ys) // n): continue
            if len({b - a for a, b in zip(ys, ys[1:n])}) == 1 and abs(ys[1] - ys[0]) == 1: return ys[:n]
    return []


def table(lines):
    """{year: naira per share, 0.0 for a dash} of one five-year page; {} unless the columns, the row and its unit are all clear."""
    ys = header(lines); found = []
    if not ys: return {}
    near = ""
    for l in lines:
        if re.search(r"(?i)per\s+share\s+data|per\s+(?:50\s*k(?:obo)?\s+)?(?:ordinary\s+)?share[^\d]{0,20}\(", l) and not re.search(r"\d{2}", l): near = l
        m = LINE.match(l)
        if not m or OUT.search(l) or not re.search(r"(?i)per\s+(?:\w+\s+){0,2}share|kobo", l): continue
        label = l[:m.start("rest")]; rest = m["rest"]; u = re.match(r"\s*[^\d]*?[({\[]\s*(kobo|k|naira|n|₦)\s*[)}\]]", rest, re.I) or re.match(r"\s*(?:in\s+)?(kobo)\b", rest, re.I)
        cells = list(CELL.finditer(rest[u.end():] if u else rest)); vals = [0.0 if c[3] else float(c[1].replace(",", "")) for c in cells]
        if len(vals) == 2 * len(ys) and vals[:len(ys)] == vals[len(ys):]: vals = vals[:len(ys)]
        if len(vals) != len(ys): continue
        unit = (u[1].lower() if u else "") or ("kobo" if any(c[2] for c in cells) else "") or ("naira" if re.search(r"(?i)naira|₦|(?<!\w)N\d", l) else "") or ("kobo" if re.search(r"(?i)kobo", re.sub(r"(?i)50\s*k(?:obo)?", "", near + label)) else "")
        if not unit and any(vals) or unit not in ("naira", "n", "₦") and any(0 < v < 1 for v in vals): continue      # less than one kobo: the unit was read wrongly
        found.append(tuple(v if unit in ("naira", "n", "₦") else round(v / 100, 6) for v in vals))
    return dict(zip(ys, found[0])) if len(set(found)) == 1 else {}


LOOSE = re.compile(r"(?i)^\W*(?:(?:declared|proposed|gross|ordinary|actual|paid)\s+)*dividends?\b")
def unitless(lines):
    """[(years, values)] of the rows that could be a dividend per share, where the page does not say in what unit, or not that it is per share. Nothing is taken from them alone."""
    ys = header(lines); out = []
    if not ys: return out
    for l in lines:
        m = LOOSE.match(l)
        if not m or OUT.search(l.replace("adjusted", "").replace("Adjusted", "")) or re.search(r"(?i)adjusted", l): continue
        vals = [0.0 if c[3] else float(c[1].replace(",", "")) for c in CELL.finditer(re.sub(r"(?i)\(\s*kobo\s*\)|\b50\s*k(?:obo)?\b|[-–—]\s*(?=[a-z])", " ", l[m.end():]))]
        if len(vals) == 2 * len(ys) and vals[:len(ys)] == vals[len(ys):]: vals = vals[:len(ys)]
        if len(vals) == len(ys) and sum(v > 0 for v in vals) >= 2 and max(vals) < 100000: out.append((ys, vals))
    return out


def by_the_list(rows, paid):
    """The unit of such a row, settled by the exchange: the amounts it printed for this company must fit at least two different amounts of the row, in kobo or in naira but not in both, and contradict none (one year at most, when three or more agree).
    `paid` is {calendar year: amounts and sums the exchange shows}; a year's dividend is paid in that year or the next. {year: naira per share}."""
    good = []
    for ys, vals in rows:
        for div in (100, 1):
            hit, seen, miss = set(), set(), 0
            for y, v in zip(ys, vals):
                near = [a for k in (y, y + 1) for a in paid.get(k, ())]
                if not v or not near: continue
                at = [k for k in (y + 1, y) if any(abs(a - v / div) <= 0.0051 for a in paid.get(k, ()))]
                if at: hit.add(v); seen.add(next((k for k in at if k not in seen), at[0]))      # one dividend of the exchange can stand for one year of the table only
                elif y in paid and y + 1 in paid: miss += 1      # the exchange shows both years a dividend could fall in, and neither has it
            if len(hit) >= 2 and len(seen) >= 2 and (not miss or miss == 1 and len(seen) >= 3): good.append({y: round(v / div, 6) for y, v in zip(ys, vals)})
    return good[0] if good and all(g == good[0] for g in good) else {}


def stated_none(sentence):
    """Years a report states a dividend was not recommended for. Never from a sentence that only rules out a final or further dividend: an interim may have been paid."""
    if re.search(r"(?i)\b(?:final|further|additional|interim)\s+dividend", sentence): return {}
    s = sentence[[m.start() for m in re.finditer(r"(?i)\bdividends?\b|\bdirectors?\b|\bboard\b", sentence)][0]:] if re.search(r"(?i)\bdividends?\b", sentence) else ""
    out = {}
    now = re.search(rf"(?i)(?:year|period)\s+(?:ended|ending)?\W*(?:\d{{1,2}}(?:st|nd|rd|th)?\s+)?(?:[A-Za-z]+\W+)?(?:\d{{1,2}}(?:st|nd|rd|th)?\W+)?({YEAR})|\b({YEAR})\s+financial\s+year", s)
    if now: out[int(now[1] or now[2])] = 0.0
    before = re.search(rf"(?i)\(\s*({YEAR})\s*[:;\-–]\s*(nil|-|(\d+(?:\.\d+)?)\s*k(?:obo)?\b|(?:N|₦)\s?(\d+(?:\.\d+)?))", s)
    if before and now and int(before[1]) == int(now[1] or now[2]) - 1: out[int(before[1])] = 0.0 if not (before[3] or before[4]) else float(before[3]) / 100 if before[3] else float(before[4])
    return out


def settle(says):
    """One company-year from [(amount, source)]."""
    amounts = {round(a, 4) for a, _ in says}
    if len(amounts) > 1: return "conflict", " / ".join(f"{a:g}" for a in sorted(amounts))
    a = amounts.pop(); return ("paid", f"{a:g}") if a else ("none", "")


def collect(folder, paid=None):
    says, books = defaultdict(list), 0
    for f in sorted(glob.glob(str(Path(folder) / "*.log"))):
        for l in open(f, encoding="utf-8", errors="ignore"):
            if not l.startswith("BOOK {"): continue
            b = json.loads(l[5:]); books += 1
            if not b["who"]: continue
            settled = by_the_list([r for p in b["summary"] for r in unitless(p)], (paid or {}).get(b["who"], {}))
            for y, a in {**settled, **{y: a for s in b["none"] for y, a in stated_none(s).items()}, **{y: a for p in b["summary"] for y, a in table(p).items()}}.items():
                if y <= int(b["filed"][:4] or 9999): says[b["who"], y].append((a, b["url"]))
    return says, books


def exchange_years(path):
    """{company: {calendar year: amounts of its dividends, and their sum}} from the exchange's lists."""
    from itertools import combinations
    by = defaultdict(lambda: defaultdict(list))
    if path.exists():
        for r in csv.DictReader(open(path)):
            if r["dividend_per_share"]: by[r["ticker"]][int(r["year"])].append(float(r["dividend_per_share"]))
    return {t: {y: {round(sum(c), 4) for n in range(1, min(len(v), 3) + 1) for c in combinations(v, n)} for y, v in ys.items()} for t, ys in by.items()}


def main():
    out = Path(sys.argv[2]); out.mkdir(exist_ok=True); rows = []; paid = exchange_years(out / "list_dividends.csv"); says, books = collect(sys.argv[1], paid)
    for (t, y), s in sorted(says.items()): k, a = settle(s); rows.append(dict(ticker=t, financial_year=y, status=k, dividend_per_share=a, currency="NGN", reports=len({u for _, u in s}), source_url=s[0][1]))
    with open(out / "dividend_years.csv", "w", newline="") as f: w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    print("reports", books, "company-years", len(rows), "companies", len({r["ticker"] for r in rows}))
    for y in sorted({r["financial_year"] for r in rows}): print(y, dict(Counter(r["status"] for r in rows if r["financial_year"] == y)))


if __name__ == "__main__": main()
