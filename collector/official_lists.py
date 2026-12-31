"""What the exchange's own lists say about every listed company, every trading day.

Three public NGX files, none of which is a company announcement:
    Shares Outstanding (daily since mid-2014)           how many shares each company has listed. A bonus or reconstruction that really happened changes it.
    Daily Official List - Equities (daily since 2014)   last ex-dividend date, last ex-scrip (bonus) date, dividend payment date, interim and final amounts
    Daily Official Listing, End of Month 2000 - 2013    the same columns for the years before the weekly reports

Every value is taken by its place under its own column heading, never by counting values in a row, so an empty cell cannot shift a date into the wrong column.
Prices are neither kept nor printed. Only changes are printed.

    python -m collector.official_lists daily <shard> <shards>
    python -m collector.official_lists monthend
"""
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date

import requests

from . import sharepoint_index as sp

FOLDER = "/DownloadsContent"
MONTHEND = "/Corporate Disclosure/Daily Official Listing Equities - End of Month 2000 - 2013.pdf"
SHARES = re.compile(r"(?i)^shares\s+outstanding\s+for\s+(\d{1,2})-(\d{1,2})-(20\d\d)\s*(?:\(\d+\))?\.pdf$")
LIST = re.compile(r"(?i)^daily\s+official\s+list\s*-\s*equities\s+for\s+(\d{1,2})-(\d{1,2})-(20\d\d)\s*(?:\(\d+\))?\.pdf$")
SYMBOL = re.compile(r"^(?=.*[A-Z])[A-Z0-9][A-Z0-9&.-]{1,14}$")


def iso(s, us=False):
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", (s or "").strip())
    if not m: return ""
    a, b, y = int(m[1]), int(m[2]), int(m[3])
    if y < 100: y += 1900 if y > 50 else 2000
    try: return (date(y, a, b) if us else date(y, b, a)).isoformat()
    except ValueError: return ""


def pieces(page):
    got = []
    page.extract_text(visitor_text=lambda t, cm, tm, fd, fs: got.append((tm[5] * cm[3] + cm[5], tm[4] * cm[0] + cm[4], t.strip())) if t.strip() else None)
    return got


def rows_of(got, tol=2.6):
    """Pieces on one line, top to bottom."""
    rows = []
    for y, x, t in sorted(got, key=lambda p: (-p[0], p[1])):
        if rows and abs(rows[-1][0] - y) <= tol: rows[-1][1].append((x, t))
        else: rows.append((y, [(x, t)]))
    return [(y, sorted(r)) for y, r in rows]


def shares_page(got):
    """{symbol: [shares, official name]} from one page. The number must sit under 'Shares Outstanding'."""
    out, col = {}, None
    for _, r in rows_of(got):
        h = next((x for x, t in r if re.fullmatch(r"(?i)shares\s+outstanding", t)), None)
        if h is not None: col = h; continue
        if col is None or not SYMBOL.match(r[0][1]) or r[0][0] > 80: continue
        n = [(abs(x - col), t) for x, t in r if re.fullmatch(r"\d{1,3}(?:,\d{3})+|\d{4,}", t) and -40 <= x - col <= 75]
        name = " ".join(t for x, t in r[1:] if x < col - 120)
        if len(n) == 1: out[r[0][1]] = [int(n[0][1].replace(",", "")), re.sub(r"\s*\[[A-Z ]+\]$", "", name)]
    return out


FIELDS = ("exDiv", "exScrip", "paid", "interim", "final")


def list_page(got):
    """{symbol: {exDiv, exScrip, paid, interim, final}} from one page of the daily list."""
    out, col = {}, None
    for _, r in rows_of(got):
        words = [t for _, t in r]
        if "Symbol" in words and "Paid" in words and "Final" in words:
            dates = [x for x, t in r if t == "Date"]          # business done, last ex-dividend, last ex-scrip
            if len(dates) != 3: col = None; continue
            at = {t: x for x, t in r if t in ("Paid", "Interim", "Final", "EPS", "Low")}
            col = dict(exDiv=dates[1], exScrip=dates[2], paid=at["Paid"], interim=at["Interim"], final=at["Final"], EPS=at.get("EPS", 9e9), Low=at.get("Low", 0)); continue
        if col is None or not SYMBOL.match(r[0][1]) or r[0][0] > 80: continue
        vals = {}
        for x, t in r[1:]:
            name, gap = min(((k, abs(x - c)) for k, c in col.items()), key=lambda p: p[1])
            if name in FIELDS and gap <= 14 and name not in vals: vals[name] = t
        out[r[0][1]] = dict(exDiv=iso(vals.get("exDiv")), exScrip=iso(vals.get("exScrip")), paid=iso(vals.get("paid")), interim=vals["interim"] if re.fullmatch(r"[\d,]*\.?\d+", vals.get("interim", "")) else "", final=vals["final"] if re.fullmatch(r"[\d,]*\.?\d+", vals.get("final", "")) else "")
    return out


def _get(path, tries=3):
    for k in range(tries):
        try:
            r = requests.get(sp._to_url(path), headers=sp.HEADERS, timeout=(10, 120))
            if r.status_code == 200: return r.content
        except requests.RequestException: pass
    return None


def _day(job):
    from pypdf import PdfReader
    day, kind, path = job
    raw = _get(path)
    if raw is None: return day, kind, None, "not downloaded"
    try:
        pdf = PdfReader(io.BytesIO(raw)); out = {}
        head = ""
        for p in pdf.pages:
            g = pieces(p); head = head or " ".join(t for _, _, t in g if re.search(r"\d\d/\d\d/20\d\d", t))
            out.update((shares_page if kind == "S" else list_page)(g))
        m = re.search(r"\d\d/\d\d/20\d\d", head)
        # the day printed in the file is the day; a file name can be wrong
        return (iso(m[0]) if m else day), kind, out, f"{len(pdf.pages)} pages"
    except Exception as exc:
        return day, kind, None, repr(exc)[:80]


def files():
    from .doc_text import listing
    out = {}
    for r in listing("2000-01-01T00:00:00Z", FOLDER):
        n = r.get("Name") or ""
        for kind, pat in (("S", SHARES), ("L", LIST)):
            m = pat.match(n)
            if m:
                try: out[(date(int(m[3]), int(m[2]), int(m[1])).isoformat(), kind, n)] = r["ServerRelativeUrl"]
                except ValueError: pass
    return [(d, k, p) for (d, k, _), p in sorted(out.items())]


def daily(shard, shards):
    every = files(); jobs = []
    for kind in "SL":
        mine = [j for j in every if j[1] == kind]; n = len(mine)
        print("FILES", kind, n, mine[0][0], mine[-1][0], flush=True)
        jobs += mine[n * shard // shards: n * (shard + 1) // shards]      # neighbouring days stay together, so a change is seen where it happens
    last = {"S": {}, "L": {}}; days = {"S": [], "L": []}
    with ProcessPoolExecutor(int(os.environ.get("READERS", "4"))) as ex:
        for day, kind, got, info in ex.map(_day, jobs, chunksize=4):
            if not got or len(got) < 100: print("DAYBAD", kind, day, 0 if got is None else len(got), info, flush=True); continue
            days[kind].append(day)
            for s, v in sorted(got.items()):
                was = last[kind].get(s)
                if was is None or was[1] != v: print("CHG", json.dumps([kind, s, was[0] if was else "", day, v]), flush=True)
                last[kind][s] = (day, v)
    for kind in "SL":
        for s, (d, v) in sorted(last[kind].items()): print("END", json.dumps([kind, s, d, v]))
        print("DAYS", kind, json.dumps(days[kind]), flush=True)


def monthend():
    raw = _get(MONTHEND)
    with tempfile.TemporaryDirectory() as d:
        open(d + "/a.pdf", "wb").write(raw); subprocess.run(["pdftotext", "-bbox", d + "/a.pdf", d + "/a.html"], check=True)
        text = open(d + "/a.html", encoding="utf-8", errors="replace").read()
    pages = []
    for part in text.split("<page ")[1:]:
        lines = defaultdict(list)
        for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', part): lines[round(float(m[2]) / 3)].append((float(m[1]), float(m[3]), html.unescape(m[5])))
        pages.append({y: sorted(v) for y, v in lines.items()})
    n = len(pages); k = n // 4; print("MONTHEND pages", n, "strip", k, flush=True)
    for i in range(4):
        for y in sorted(pages[i * k])[:3]: print("STRIP", i, y, [(round(a), round(b), w) for a, b, w in pages[i * k][y]])
    from collections import Counter
    spread = Counter(round(b / 4) * 4 for p in range(2 * k, 3 * k) for v in pages[p].values() for a, b, w in v if b > 330); print("RIGHT EDGES past 330", sorted(spread.items()), flush=True)
    shown = 0
    for p in range(2 * k, 3 * k):
        for y, v in sorted(pages[p].items()):
            if any(b > 335 for a, b, w in v) and shown < 25 and p % 7 == 0: shown += 1; print("SAMPLE", p, y, [(round(a), round(b), w) for a, b, w in v], flush=True)
    for l in monthend_changes(pages, k): print("ME", json.dumps(l), flush=True)


# right edge of each column in the wide sheet: values are right-aligned under their heading
EDGES = {2: (("exDiv", 245), ("exScrip", 325), ("interimDate", 432), ("interim", 531)), 3: (("finalDate", 158), ("final", 242), ("eps", 275), ("pe", 315))}


def monthend_changes(pages, k):
    """[symbol, name, first month seen, last month seen, {exDiv, exScrip, interimDate, interim, finalDate, final}], one line each time something changes.
    A row is the same line on the same page of each strip. The day of a list is the latest trade among the companies printed together."""
    rows = []
    for p in range(k):
        for y in sorted(pages[p]):
            ws = pages[p][y]
            if ws[0][2] == "Board": continue
            sym = next((w for a, b, w in ws if 110 <= a <= 120), ""); name = " ".join(w for a, b, w in ws if a >= 190)
            if not sym: continue
            traded = next((iso(w, True) for a, b, w in pages[k + p].get(y, []) if 465 <= b <= 480 and "/" in w), "")
            v = {}
            for strip, cols in EDGES.items():
                for a, b, w in pages[strip * k + p].get(y, []):
                    c, gap = min(((c, abs(b - e)) for c, e in cols), key=lambda q: q[1])
                    if gap <= 12 and c not in ("eps", "pe"): v[c] = iso(w, True) if c.startswith("ex") or c.endswith("Date") else w if re.fullmatch(r"[\d,]*\.?\d+", w) else ""
            rows.append((sym, name, traded, v))
    # companies printed together, until one comes round again, belong to one month
    # A new sector starts with a company never seen before while the last block's month is still open: its trades are years older than the block's, so it opens a new one.
    block, seen, months, met = [], set(), [], set()
    def close():
        m = max((rows[i][2] for i in block), default=""); months.extend((i, m) for i in block)
    for i, r in enumerate(rows):
        newest = max((rows[j][2] for j in block), default="")
        fresh = r[0] not in met and r[2] and newest and int(newest[:4]) - int(r[2][:4]) >= 2
        if r[0] in seen or fresh: close(); block, seen = [], set()
        block.append(i); seen.add(r[0]); met.add(r[0])
    close(); month = dict(months)
    out, last = [], {}
    for i, (sym, name, _, v) in enumerate(rows):
        l = last.get(sym)
        if l is not None and l[4] == v and l[1] == name: l[3] = max(l[3], month[i])
        else: l = [sym, name, month[i], month[i], v]; last[sym] = l; out.append(l)
    return out


if __name__ == "__main__":
    if sys.argv[1] == "daily": daily(int(sys.argv[2]), int(sys.argv[3]))
    else: monthend()
