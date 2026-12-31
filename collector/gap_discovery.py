"""Look for a dividend because the exchange says it exists, not because a title mentions one.

For every ex-dividend day on the exchange's daily list with no dividend in the feed, every paper that company filed around that day is queued for reading, whatever it is called.
Only queues documents: what they say, and whether it is enough, is decided where every other document is decided.
"""
import csv
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = date.fromisoformat
NOT_A_NOTICE = re.compile(r"(?i)financial[_ -]*statement|annual[_ -]*report|unaudited|insider|share[_ ]dealing|closed?[_ -]*period|forecast")


def wanted(gaps, files, known):
    """`gaps` as evidence_run.gaps gives them; `files` are (name, url, filed, symbol)."""
    by = defaultdict(list); out = {}
    for f in files: by[f[3]].append(f)
    for who, ex, _ in gaps:
        for name, url, filed, _ in by[who]:
            if url not in known and filed and -200 <= (D(filed[:10]) - D(ex)).days <= 75 and not NOT_A_NOTICE.search(name): out[url] = dict(url=url, title=re.sub(r"\.pdf$", "", name, flags=re.I).replace("_", " "), source="exchange_list_gap", filed=filed[:10])
    return [out[u] for u in sorted(out)]


def discover_for_gaps(known, since="2024-01-01"):
    from . import sharepoint_index as sp
    from .doc_text import listing
    from .evidence_run import gaps
    from .share_actions import _current, file_issuer, issuer
    marks = ROOT / "data/official/list_dates.json"
    if not marks.exists(): return []
    feed = []
    for f in ("docs/dividends.csv", "docs/dividends_payment_unconfirmed.csv"):
        if (ROOT / f).exists(): feed += list(csv.DictReader((ROOT / f).open(encoding="utf-8-sig")))
    asked = gaps(feed, json.loads(marks.read_text(encoding="utf-8")), _current(), since)
    if not asked: return []
    start = f"{int(min(x[1] for x in asked)[:4]) - 1}-01-01T00:00:00Z"; files = []
    for folder, web in ((sp.FOLDER, ""), (sp.ALT_FOLDER, sp.ALT_WEB)):
        for r in listing(start, folder, web):
            n = r.get("Name") or ""
            if n.lower().endswith(".pdf"): files.append((n, sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10], issuer(file_issuer(n))[0]))
    found = wanted(asked, files, known); print(f"[Gaps] dividends on the exchange's list and not in the feed: {len(asked)}; papers to read: {len(found)}", flush=True)
    return found
