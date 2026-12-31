"""Audited accounts as a second source for a dividend's amount.

When a company's own notice is damaged or missing, its audited accounts still say what it paid: "a dividend of 12 kobo per share was paid during the year". That proves an amount and a
year. It proves no register day and no payment day, so it is only ever used together with the exchange's list (which gives the ex-dividend day) and never on its own.

    python -m collector.accounts_evidence [feed.csv]     reads accounts for dividends on the exchange's list that the feed still lacks; writes data/official/accounts_dividends.json
"""
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/official/accounts_dividends.json"
D = date.fromisoformat
ACCOUNTS = re.compile(r"(?i)audited|annual[_ -]*report|quarter[_ -]*5|year[_ -]*end|_afs\b|_fs_|financial[_ -]*statements?_for_\d{4}")
INTERIM = re.compile(r"(?i)quarter[_ -]*[1-4](?!\d)|_q[1-4](?![a-z0-9])|unaudited|half[_ -]*year|notice[_ -]*of[_ -]*(?:full[_ -]*year[_ -]*)?results")
AMOUNT = r"(?:(?P<cur>₦|NGN|N)\s*)?(?P<v>\d{1,4}(?:\.\d{1,4})?)\s*(?P<u>kobo|k)?\b"
SAID = re.compile(rf"(?i)dividends?\b[^.;]{{0,160}}?(?<![\d.,]){AMOUNT}\s*(?:per|for\s+(?:every|each))\s+(?:\d+\s*(?:kobo|k)\s+)?(?:ordinary\s+)?share")
PAID = re.compile(r"(?i)\b(?:was|were|been|and)\s+(?:duly\s+)?paid\b|\bpaid\s+(?:during|in|to|out)\b|\bpaid\s+(?:a\s+)?(?:final\s+|interim\s+)?dividend|dividends?\s+(?:declared\s+and\s+)?paid\b")
NOT_PAID = re.compile(r"(?i)\b(?:propos\w*|recommend\w*|not\s+(?:yet\s+)?(?:been\s+)?paid|unclaimed|will\s+be)\b")
FULL_YEAR = re.compile(r"(?i)(?<!un)audited|quarter[_ -]*5|annual[_ -]*report|_afs\b")
YEAR_END = re.compile(r"(?i)(?:year|period)\s+ended\s+(?:on\s+)?(?:the\s+)?(?:\d{1,2}(?:st|nd|rd|th)?\s+(\w+)|(\w+)\s+\d{1,2}(?:st|nd|rd|th)?)\s*,?\s*(20\d\d)")
MONTHS = "january february march april may june july august september october november december".split()


def year_end(text):
    """(year, month) the accounts are for: the one stated most often near the front."""
    from collections import Counter
    c = Counter()
    for m in YEAR_END.finditer(text[:60000]):
        w = (m[1] or m[2] or "").lower()
        if w in MONTHS: c[(int(m[3]), MONTHS.index(w) + 1)] += 1
    return max(c, key=lambda k: (c[k], k)) if c else None


FIGURE = r"\(?(\d[\d,]*(?:\.\d+)?)\)?"
ROW_EACH = re.compile(rf"(?i)dividends?\s+paid\s+per\s*(?:ordinary\s+)?(?:share\s*)?\(\s*(kobo|k|naira|₦|N)\s*\)\s*{FIGURE}(?!\s*%)")
ROW_TOTAL = re.compile(rf"(?i)(?:total\s+)?dividends?\s+paid\s+(?:during|in|for)\s+the\s+year\s*{FIGURE}")
ROW_SHARES = re.compile(rf"(?i)number\s+of\s+(?:ordinary\s+)?shares\s+(?:in\s+issue|issued|ranking)[^\d]{{0,60}}{FIGURE}")


def table(t):
    """[(naira per share, words)] from a dividend table: "Dividend paid per share (kobo) 12 10". This year's column comes first. The row counts only if the total paid, divided by the shares, gives
    the same amount, in the accounts' own units or in thousands."""
    out = []; num = lambda x: float(x.replace(",", ""))
    for m in ROW_EACH.finditer(t):
        each = num(m[2]) / (100 if m[1].lower() in ("kobo", "k") else 1); near = t[max(0, m.start() - 900): m.end()]; totals = [num(x[1]) for x in ROW_TOTAL.finditer(near)]; shares = [num(x[1]) for x in ROW_SHARES.finditer(near)]
        if each and any(s and abs(a * k / s / each - 1) <= .01 for a in totals for s in shares for k in (1, 1000, .001)): out.append((round(each, 6), t[max(0, m.start() - 200): m.end()].strip()))
    return out


def read(text):
    """[(naira per share, words)] for dividends the accounts say were paid. A sentence that only proposes one is not evidence of payment."""
    t = re.sub(r"\s+", " ", text or ""); out = {}
    for m in SAID.finditer(t):
        a = max(t.rfind(". ", 0, m.start()) + 1, m.start() - 160); b = t.find(". ", m.end()); s = t[a:(b if 0 <= b - m.end() < 260 else m.end() + 200)]
        if not PAID.search(s) or NOT_PAID.search(s): continue
        v = float(m["v"]); naira = v if m["cur"] else v / 100 if m["u"] and v >= 1 else None
        if naira: out.setdefault(round(naira, 6), s.strip()[:320])
    for v, w in table(t): out.setdefault(v, w)
    return sorted(out.items())


def fits(entry, ex):
    """The accounts cover the twelve months in which this ex-dividend day falls."""
    y, m = entry["yearEnd"]; e = D(ex); months = (y - e.year) * 12 + m - e.month
    return 0 <= months < 12


def supporting(entries, symbol, ex, amount):
    from .official_check import agrees
    return [x for x in entries if x["ticker"] == symbol and fits(x, ex) and any(agrees(a, amount) for a, _ in x["paid"])]


def load():
    try: return json.loads(OUT.read_text(encoding="utf-8"))
    except Exception: return []


def choose(asked, files, seen, limit, each=3):
    """[(company, address, name, filed)] to read this run. Every missing dividend gets its first paper before any gets a second, full-year accounts come before other papers, and no
    company can use up the run. `files` = [(name, address, filed, company)]."""
    turns = []
    for i, (who, ex, _) in enumerate(asked):
        mine = [(not FULL_YEAR.search(n), abs((D(f) - D(ex)).days), n, u, f) for n, u, f, w in files if w == who and u not in seen and f and 30 <= (D(f) - D(ex)).days <= 560]
        turns += [(k, i, who, u, n, f) for k, (_, _, n, u, f) in enumerate(sorted(mine)[:each])]
    out, taken = [], set()
    for _, _, who, u, n, f in sorted(turns):
        if u not in taken and len(out) < limit: taken.add(u); out.append((who, u, n, f))
    return out


def main(limit=8):
    from . import sharepoint_index as sp
    from .doc_text import listing
    from .evidence_run import gaps
    from .pdf_extract import download_pdf_text
    from .share_actions import _current, file_issuer, issuer
    feed = list(csv.DictReader(open(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs/dividends.csv", encoding="utf-8-sig")))
    known = load(); seen = {x["url"] for x in known}; current = _current(); marks = json.loads((ROOT / "data/official/list_dates.json").read_text(encoding="utf-8"))
    asked = [g for g in gaps(feed, marks, current, "2024-01-01") if g[2] and not any(supporting(known, g[0], g[1], a) for a in g[2])]
    print("ACCOUNTS dividends still missing", [(w, e, a) for w, e, a in asked][:12], flush=True)
    if not asked: return
    files = []
    for folder, web in ((sp.FOLDER, ""), (sp.ALT_FOLDER, sp.ALT_WEB)):
        for r in listing(f"{min(g[1] for g in asked)[:4]}-01-01T00:00:00Z", folder, web):
            n = r.get("Name") or ""
            if n.lower().endswith(".pdf") and ACCOUNTS.search(n) and not INTERIM.search(n): files.append((n, sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10], issuer(file_issuer(n))[0]))
    for who, u, n, f in choose(asked, files, seen, limit):
        try: text = download_pdf_text(u) or ""
        except Exception as exc: print("ACCOUNTS failed", n[:70], repr(exc)[:80], flush=True); continue
        y = year_end(re.sub(r"\s+", " ", text)); paid = read(text); print("ACCOUNTS", who, n[:90], y, paid, flush=True)
        if y: known.append(dict(ticker=who, document=n, url=u, filed=f, yearEnd=list(y), audited=bool(re.search(r"(?i)independent\s+auditor", text)), paid=[list(p) for p in paid]))
    OUT.write_text(json.dumps(sorted(known, key=lambda x: x["url"]), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__": main()
