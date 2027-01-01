"""Draft: the dividend on the exchange's old results forms ("RESULT ANNOUNCEMENT ... Corporate Actions"), used until about 2017.

    python3 -m collector.historic_forms LOGFOLDER OUTFOLDER

The form gives the proposed dividend, the closure of the register and the payment day, sometimes with last year's in a second column. It is a proposal made before the annual meeting:
one form proves what was proposed, not that it was approved or paid. Where the form has no qualification day, the last weekday before the register closed is given and marked "derived":
a public holiday can move it. Whatever cannot be read one way only stays empty."""
import csv
import glob
import json
import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
M = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
ROWS = {"dividend": r"(?:proposed\s+|final\s+)?dividends?(?:\s+proposed)?(?!\s+(?:per\s+share-?\s*)?interim)", "qualification": r"qualification\s+date", "closure": r"(?:closure|closing)(?:\s+(?:date|of\s+register))?s?|register\s+clos\w+(?:\s+date)?", "payment": r"(?:date\s+of\s+payment|payment\s+date)"}


def kobo(cell):
    """Naira per share in one cell, 0.0 for nil, None when it is not one clear amount."""
    c = cell.strip()
    if re.fullmatch(r"(?i)nil|none|-|–|no\s+dividend", c): return 0.0
    c = re.sub(r"(?i)((?:₦|=?N=?|NGN)\s?\d+\.\d+)\s*k(?:obo)?\b", r"\1", c)      # "N2.40 Kobo": the naira sign and the decimals carry the amount
    got = [(round(float(m[1]) / 100, 6), m[2] or "") for m in re.finditer(r"(?i)(?<![\d.,])(\d+(?:\.0+)?)\s*k(?:obo)?\b(?:\s*\((\w+)\))?", c)]
    if re.search(r"(?i)\d*\.\d*[1-9]\d*\s*k(?:obo)?\b", c) or re.search(r"\d{1,3},\d{3}", c): return None
    got += [(float(m[1]), m[2] or "") for m in re.finditer(r"(?i)(?:₦|=?N=?|NGN)\s?(\d+(?:[.:]\d{1,4})?)(?![\d.,]|\s*(?:k\b|kobo|m\b|b\b|bn|million|billion))(?:\s*(?:per\s+share)?\s*\((\w+)\))?", c.replace(":", "."))]
    final = [a for a, w in got if w.lower() == "final"]
    if len(final) == 1: return final[0]
    vals = {a for a, _ in got}; return vals.pop() if len(vals) == 1 and not re.search(r"(?i)interim|total", c) else None


def order(text):
    """"dmy" or "mdy" of the numeric days on this form, when at least one of them can be read only one way and none the other way."""
    a = {("dmy" if int(m[1]) > 12 else "mdy") for m in re.finditer(r"(?<![\d/])(\d{1,2})/(\d{1,2})/\d{2,4}", text) if (int(m[1]) > 12) != (int(m[2]) > 12)}
    return a.pop() if len(a) == 1 else ""


def first_day(cell, how=""):
    """The first day a cell names: "3rd - 7th September, 2012" is 3 September. ISO, or "" when unclear."""
    def iso(y, m, d):
        try: return date(int(y) + (2000 if int(y) < 100 else 0), m, int(d)).isoformat()
        except ValueError: return ""
    m = re.search(rf"(?i)(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:(?:-|–|—|to|and|&)\s*(?:\w+day,?\s+)?\d{{1,2}}(?:st|nd|rd|th)?\s*)?(?:day\s+of\s+|of\s+)?{M}\s*,?\s*((?:19|20)\d\d)?", cell)
    if m and m[3]: return iso(m[3], MONTHS[m[2].lower()], m[1])
    if m: y = re.search(r"((?:19|20)\d\d)", cell[m.end():]); return iso(y[1], MONTHS[m[2].lower()], m[1]) if y else ""
    m = re.search(rf"(?i){M}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:\s*(?:-|–|to)\s*(?:[a-z]+\s+)?\d{{1,2}}(?:st|nd|rd|th)?)?\s*,?\s+((?:19|20)\d\d)", cell)
    if m: return iso(m[3], MONTHS[m[1].lower()], m[2])
    m = re.search(r"(?<!\d)(\d{1,2})\s*[-–]\s*\d{1,2}/(\d{1,2})/(\d{4})", cell)
    if m: return iso(m[3], int(m[2]), m[1])
    m = re.search(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})(?!\d)", cell)
    if m:
        a, b = int(m[1]), int(m[2]); w = "dmy" if a > 12 else "mdy" if b > 12 else how
        return iso(m[3], b, a) if w == "dmy" else iso(m[3], a, b) if w == "mdy" else ""
    return ""


def easter(y):
    a, b, c = y % 19, y // 100, y % 100; d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30; e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7; m = (a + 11 * d + 22 * e) // 451
    return date(y, (d + e - 7 * m + 114) // 31, (d + e - 7 * m + 114) % 31 + 1)
_CLOSED = set(json.loads((Path(__file__).resolve().parent.parent / "data/official/nigeria_holidays.json").read_text(encoding="utf-8"))["days"])
def holiday(d):
    """Was the exchange closed for a public holiday? From the calendar of declared days; outside its years only the holidays whose day is known in advance."""
    if 2000 <= d.year <= 2026: return d.isoformat() in _CLOSED
    e = easter(d.year); fixed = lambda x: (x.month, x.day) in {(1, 1), (5, 1), (6, 12), (10, 1), (12, 25), (12, 26)}
    return fixed(d) or d.weekday() == 0 and any(fixed(d - timedelta(n)) for n in (1, 2)) or d in (e - timedelta(2), e + timedelta(1))
def open_day(day):
    """The day itself, or the last trading day before it when the exchange was closed. A company may name a holiday as its qualification day: nobody can buy on it, so it is the same day as the last one open."""
    d = date.fromisoformat(day)
    while d.weekday() > 4 or holiday(d): d -= timedelta(1)
    return d.isoformat()
def before(day):
    """The trading day before the register closed, as far as fixed holidays and weekends tell."""
    d = date.fromisoformat(day) - timedelta(1)
    while d.weekday() > 4 or holiday(d): d -= timedelta(1)
    return d.isoformat()


def read(form):
    """[{amount, qualification, derived, closure, payment}] of a form: this year's, and last year's when every row that has a second cell has exactly two."""
    rows = {}
    for l in form:
        for k, p in ROWS.items():
            m = re.match(rf"(?i)\W*(?:{p})\b\s*[:\-]?\s*(.*)$", l)
            if m and k not in rows and m[1].strip(): rows[k] = m[1].strip()
    if "dividend" not in rows: return []
    how = order(" ".join(form)); cells = {k: [c for c in re.split(r"\s{2,}", v) if c.strip()] for k, v in rows.items()}
    unit = re.match(r"(?i)\(\s*(kobo|k|naira|n)\s*\)", cells["dividend"][0])      # "Proposed Dividend(kobo)  160  150  6.7%": the unit stands in the label, and the last cell is the change
    if unit:
        nums = [c for c in [cells["dividend"][0][unit.end():], *cells["dividend"][1:]] if c.strip() and not c.strip().endswith("%")]
        if all(re.fullmatch(r"\s*(?:\d+(?:\.\d+)?|-|nil)\s*", c, re.I) for c in nums): cells["dividend"] = [c if not re.search(r"\d", c) else f"{c.strip()} kobo" if unit[1].lower().startswith("k") else f"N{c.strip()}" for c in nums]; rows["dividend"] = "  ".join(cells["dividend"])
    if len(cells["dividend"]) == 2 and len(cells.get("closure", [])) == 2 and all(first_day(c, how) for c in cells["closure"]):      # a row that does not have two cells is left out of a two-year form, not guessed
        for k in [k for k, c in cells.items() if len(c) != 2]:
            day = first_day(rows[k], how) if k == "payment" and len(cells[k]) == 1 else ""; gaps = [(date.fromisoformat(day) - date.fromisoformat(first_day(c, how))).days if day else -1 for c in cells["closure"]]; fits = [i for i, g in enumerate(gaps) if 0 <= g <= 300]
            if len(fits) == 1: cells[k] = ["", ""]; cells[k][fits[0]] = rows[k]      # one payment day that can only belong to one of the two closures
            else: cells.pop(k); rows.pop(k)
    two = len(cells["dividend"]) == 2 and all(kobo(c) is not None for c in cells["dividend"]) and all(len(c) == 2 for k, c in cells.items() if k != "dividend")
    if not two and len(cells["dividend"]) > 2: return []
    if not two and len(cells["dividend"]) == 2 and not re.search(r"(?i)\(\w+\)", rows["dividend"]): rows["dividend"] = cells["dividend"][0] if kobo(cells["dividend"][1]) is None else ""
    if not two and any(len(re.findall(r"\d{1,2}/\d{1,2}/\d{2,4}", rows.get(k, ""))) > 1 and k == "payment" for k in rows): two = False; rows.pop("payment")
    out = []
    for i in range(2 if two else 1):
        g = lambda k: (cells[k][i] if two else rows[k]) if k in rows else ""
        a = kobo(g("dividend"))
        if a is None: continue
        q, c, p = (first_day(g(k), how) for k in ("qualification", "closure", "payment")); derived = bool(not q and c)
        if derived: q = before(c)
        if c and q and q >= c or p and c and p < c or p and q and not 0 <= (date.fromisoformat(p) - date.fromisoformat(q)).days <= 300: q = c = p = ""; derived = False
        out.append(dict(amount=a, qualification=q, derived=derived, closure=c, payment=p, column=i))
    return out


PLAIN = set("PLC LTD LIMITED NIG NIGERIA NIGERIAN OF THE COMPANY COMPANIES COY CO CORPORATION AND GROUP INC INCORPORATED HOLDINGS HOLDING NAME SUBSIDIARY SUBSIDIARIES CONSOLIDATED STATEMENT COMPREHENSIVE INCOME FOR OTHER AUDITED RESULTS RESULT FINANCIAL STATEMENTS PLCS".split())
def words(name): return {w for w in re.findall(r"[A-Z0-9]+", name.upper().replace("&", " ")) if w not in PLAIN}
def alike(a, b): return a == b or min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a))      # "DEV." is DEVELOPMENT
def official():
    d = json.loads((Path(__file__).parent.parent / "data/official/official_names.json").read_text()); return {k: [words(n) for n in v["names"] + [k, *v.get("symbols", [])]] for k, v in d.items() if isinstance(v, dict) and v.get("names")}


def squash(t): return re.sub(r"[^A-Z0-9]", "", t.upper())
def reviewed():
    """Names on old forms that a person matched to a company, one by one, each with its reason."""
    return {squash(k): v["symbol"] for k, v in json.loads((Path(__file__).parent.parent / "data/official/form_names.json").read_text()).items()}


def company(b, names=None, known=None):
    """The company of a form: the one its first lines name, when the exchange has exactly one company of that whole name. "Zenda Assurance Plc" is not Zenda Plc.
    The title of the file decides only when the form names nobody, or uses no word that is foreign to that company's own names."""
    names = names or official(); known = reviewed() if known is None else known; told = []
    sure = {known[squash(l)] for l in b.get("head") or [] if squash(l) in known}
    if len(sure) == 1: return sure.pop()
    for l in b.get("head") or []:
        l = re.split(r"\s{3,}|\d{2,4}\b", l)[0] if not re.match(r"\s*\d", l) else ""
        if re.search(r"(?i)\bplc\b|\blimited\b|\bltd\b", l) and words(l): told.append(words(l))
    title = {v for k, v in known.items() if squash(re.sub(r"^\d+_", "", b.get("name") or "")).startswith(k)}
    if len(title) == 1: return title.pop()
    if not told: return b["who"] or ""
    whole = lambda a, n: bool(n) and all(any(alike(x, y) for y in n) for x in a) and all(any(alike(x, y) for x in a) for y in n)
    hits = {k for t in told for k, ns in names.items() if t in ns} or {k for t in told for k, ns in names.items() if any(whole(t, n) for n in ns)}      # the exact words first, then shortened ones
    if len(hits) == 1: k = hits.pop(); return k if b["who"] in (k, "", None) or b["who"] not in names else ""
    own = {w for n in names.get(b["who"] or "", []) for w in n}
    return b["who"] if own and not hits and all(any(alike(x, y) for y in own) for t in told for x in t) else ""


def main():
    out = Path(sys.argv[2]); out.mkdir(exist_ok=True); rows, seen, lost = {}, 0, []; names = official()
    for f in sorted(glob.glob(str(Path(sys.argv[1]) / "*.log"))):
        for l in open(f, encoding="utf-8", errors="ignore"):
            if not l.startswith("BOOK {"): continue
            b = json.loads(l[5:])
            if not b.get("form"): continue
            seen += 1; t = company(b, names); got = read(b["form"])
            if not t: lost.append((b["name"], (b.get("head") or [""])[1:2])); continue
            for e in got:
                if e["amount"]: rows.setdefault((t, e["amount"], e["qualification"], e["payment"]), dict(ticker=t, dividend_per_share=e["amount"], qualification_date=e["qualification"], qualification_from="derived" if e["derived"] else "stated" if e["qualification"] else "", payment_date=e["payment"], column="this year" if not e["column"] else "last year", source_title=b["name"], source_url=b["url"]))
    rows = [rows[k] for k in sorted(rows)]
    with open(out / "dividend_forms.csv", "w", newline="") as f: w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    print("forms", seen, "dividends", len(rows), "with qualification", sum(bool(r["qualification_date"]) for r in rows), "with payment", sum(bool(r["payment_date"]) for r in rows), "company not known", len(lost)); print(sorted(Counter((r["qualification_date"] or r["payment_date"] or "none")[:4] for r in rows).items()))
    for n in lost: print("NOBODY", *n)


if __name__ == "__main__": main()
