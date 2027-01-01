"""Ask the exchange's library a precise question, instead of hoping a title was recognised.

    python -m collector.evidence_run <shard> <shards>        read-only; prints JSON lines

    MISSING   a dividend the exchange's daily list shows and the feed does not have: every paper that company filed around the day is read
    RULE      what official papers say about parts of a share, for every company with a bonus or reconstruction
    IDENTITY  what official papers say about a company around the day its symbol changed
    TABLE     the lines of a share capital history table, for companies with a bonus day and no ratio

The questions come from the data (data/official, the draft evidence). No company, document or amount is named here.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

OFFERS = "/Listings-site/Offer Documents"
ROOT = Path(__file__).resolve().parent.parent
D = date.fromisoformat
ACCOUNTS = re.compile(r"(?i)financial[_ -]*statement|annual[_ -]*report|unaudited|quarter|half[_ -]*year|insider|dealing|closed?[_ -]*period|vacanc|appoint|resign")
FRACTION = re.compile(r"(?i)fraction\w*|round\w*\s*-?\s*(?:up|down|to\s+the\s+nearest|off)")
IDENTITY = re.compile(r"(?i)change\s+(?:of|in)\s+(?:the\s+)?(?:corporate\s+)?name|name\s+change|chang\w+\s+(?:its|the|their)\s+(?:corporate\s+)?name|trading\s+symbol|ticker|scheme\s+of\s+(?:arrangement|merger)|holding\s+company|holdco|merg(?:er|ed)\b|acqui(?:red|sition)|delist\w*|share[- ]for[- ]share|exchange\s+(?:of|ratio)|formerly")


def around(text, pattern, before=220, after=420, most=6):
    out = []
    for m in pattern.finditer(text):
        a, b = max(0, m.start() - before), min(len(text), m.end() + after)
        if out and a <= out[-1][1]: out[-1][1] = b
        else: out.append([a, b])
        if len(out) > most: break
    return [text[a:b] for a, b in out[:most]]


def gaps(feed, marks, current, since):
    """[(company, ex day, {amounts})] on the exchange's daily list with no dividend in the feed near that day."""
    have = defaultdict(list); out = []
    for r in feed:
        if r["qualification_date"]: have[current.get(r["ticker"], r["ticker"])].append(D(r["qualification_date"]))
    for who, seq in sorted(marks.items()):
        days = defaultdict(set)
        for _, v, kind in seq:
            if kind in ("daily", "weekly") and v.get("exDiv", "") >= since:
                for f in ("final", "interim"):
                    try: days[v["exDiv"]].add(float(v.get(f, "").replace(",", "")))
                    except ValueError: pass
        for ex, amounts in sorted(days.items()):
            if not any(-1 <= (D(ex) - q).days <= 7 for q in have[who]): out.append((who, ex, sorted(a for a in amounts if a)))
    return out


def _text(url):
    from .pdf_extract import download_pdf_text
    return re.sub(r"\s+", " ", download_pdf_text(url) or "")


def _job(j):
    kind = j[0]
    try:
        if kind == "TABLE":
            import requests
            from . import sharepoint_index as sp
            from .share_actions import document_issuer, issuer
            _, name, url, day, wanted = j
            g = requests.get(url, headers=sp.HEADERS, timeout=120); g.raise_for_status()
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                f.write(g.content); f.flush(); t = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=180).stdout.decode("utf-8", "replace")
            if len(t.strip()) < 2000: return None
            who = issuer(document_issuer(name, t))[0]
            if who not in wanted: return None
            keep = []
            for page in t.split("\f"):
                ls = page.splitlines(); hit = [l for l in ls if re.search(r"\b(?:19|20)\d\d\b", l) and len(re.findall(r"\d{1,3}(?:,\d{3})+", l)) >= 1]
                if len(hit) >= 3 and re.search(r"(?i)bonus|scrip", page) and re.search(r"(?i)authori[sz]ed|issued|share\s+capital", page): keep.append([re.sub(r"\s{2,}", "  ", l).strip()[:200] for l in ls if l.strip()][:90])
            return dict(kind=kind, who=who, name=name, url=url, filed=day, pages=keep[:3]) if keep else None
        if kind == "OUTSIDE":
            from .share_actions import document_issuer, issuer
            t = _text(j[2]); dates = re.findall(r"(?i)\b\d{1,2}(?:st|nd|rd|th)?\s+(?:january|february|march|april|may|june|july|august|september|october|november|december),?\s+20\d\d|(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+20\d\d", t)
            return dict(kind=kind, who=issuer(document_issuer(j[1], t))[0], about="", name=j[1], url=j[2], filed=j[3], chars=len(t), dates=dates[:12], said=around(t, FRACTION, 900, 420, 8))
        if kind == "OFFER":       # prospectuses, rights circulars and scheme documents: rounding rules and share capital history
            import requests
            from . import sharepoint_index as sp
            from .share_actions import document_issuer, issuer
            _, name, url, day = j; g = requests.get(url, headers=sp.HEADERS, timeout=180); g.raise_for_status()
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                f.write(g.content); f.flush(); t = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=240).stdout.decode("utf-8", "replace")
            who = issuer(document_issuer(name, re.sub(r"\s+", " ", t[:20000])))[0]; keep = []
            for page in t.split("\f"):
                ls = page.splitlines(); hit = [l for l in ls if re.search(r"\b(?:19|20)\d\d\b", l) and re.search(r"\d{1,3}(?:,\d{3})+", l)]
                if len(hit) >= 3 and re.search(r"(?i)bonus|scrip", page) and re.search(r"(?i)authori[sz]ed|issued|share\s+capital", page): keep.append([re.sub(r"\s{2,}", "  ", l).strip()[:200] for l in ls if l.strip()][:90])
            return dict(kind=kind, who=who, about="", name=name, url=url, filed=day, chars=len(t), pages=keep[:3], said=around(re.sub(r"\s+", " ", t), re.compile(r"(?i)(?<![a-z])fraction\w*"), 900, 420, 8))
        _, name, url, day, who, about = j
        t = _text(url)
        if kind == "MISSING":
            from .parse import parse_dividend_pdf
            from .sharepoint_index import _tier
            said = around(t, re.compile(r"(?i)dividend"), 160, 420, 5) if about[2] else around(t, re.compile(r"(?i)dividend"), 160, 420, 5)
            try:
                e = parse_dividend_pdf(t, url, name); got = {k: getattr(e, k, "") for k in ("ticker", "dividend_per_share", "currency", "dividend_type", "qualification_date", "payment_date", "status", "confidence", "unverified")} if e else None
            except Exception as exc: got = dict(error=repr(exc)[:120])
            return dict(kind=kind, who=who, ex=about[0], amounts=about[1], name=name, url=url, filed=day, tier=_tier(name), chars=len(t), read=got, said=said)
        found = around(t, FRACTION if kind == "RULE" else IDENTITY, 260, 420, 5)
        return dict(kind=kind, who=who, about=about, name=name, url=url, filed=day, said=found) if found else None
    except Exception as exc: return dict(kind="FAILED", what=kind, name=j[1], why=repr(exc)[:100])


def jobs():
    import csv
    from . import sharepoint_index as sp
    from .capital_history import ANNUAL, NOT_ANNUAL
    from .doc_text import listing
    from .share_action_docs import WEEKLY
    from .share_actions import _current, file_issuer, issuer
    load = lambda f: json.loads((ROOT / f).read_text(encoding="utf-8")); current = _current(); files = []
    for folder, web in ((sp.FOLDER, ""), (sp.ALT_FOLDER, sp.ALT_WEB), ("/CompanyAnnouncements", "")):
        for r in listing("2003-01-01T00:00:00Z", folder, web):
            n = r.get("Name") or ""
            if n.lower().endswith(".pdf"): files.append((n, sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10], issuer(file_issuer(n))[0]))
    mine = defaultdict(list)
    for f in files: mine[f[3]].append(f)
    weekly = [((r.get("Name") or ""), sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10]) for r in listing("2003-01-01T00:00:00Z", WEEKLY, WEEKLY.rsplit("/", 1)[0]) if (r.get("Name") or "").lower().endswith(".pdf")]
    out = []
    feed = list(csv.DictReader((ROOT / "audit/dividends-3.8.11/draft_feed_before.csv").open(encoding="utf-8")))
    for who, ex, amounts in gaps(feed, load("data/official/list_dates.json"), current, "2024-01-01"):
        near = [f for f in mine[who] if -200 <= (D(f[2]) - D(ex)).days <= 75]; first = [f for f in near if not ACCOUNTS.search(f[0])]
        money = [f for f in near if re.search(r"(?i)audited|full[_ -]*year|year[_ -]*end|financial[_ -]*statement|half|quarter", f[0]) and not re.search(r"(?i)insider|dealing|closed", f[0])]
        print("ASKED", json.dumps([who, ex, amounts, len(near), len(first), [f[0] for f in near][:40]]), flush=True)
        for f in first[:30] + money[:6]: out.append(("MISSING", f[0], f[1], f[2], who, (ex, amounts, len(near))))
    acts = load("audit/share-actions-3.8.10/share_actions_draft.json")
    for a in acts["actions"]:
        if a["stage"] not in ("CONFIRMED", "ESTIMATED") or a["qualificationDate"] < "2013" and a["exDate"] < "2013" and not a["effectiveDate"]: continue
        day = a["effectiveDate"] or a["qualificationDate"] or a["exDate"]; label = f"{a['kind']} {a['ratio']} {day}"
        for f in mine[a["issuer"]]:
            if -500 <= (D(f[2]) - D(day)).days <= 250 and not re.search(r"(?i)insider|dealing|closed?[_ -]*period|quarter|unaudited", f[0]): out.append(("RULE", f[0], f[1], f[2], a["issuer"], label))
    for c in load("data/official/symbol_changes.json"):
        for f in {f for f in mine[current.get(c["new"], c["new"])]}:
            if -540 <= (D(f[2]) - D(c["day"])).days <= 200 and not re.search(r"(?i)insider|dealing|closed?[_ -]*period|quarter|unaudited", f[0]): out.append(("IDENTITY", f[0], f[1], f[2], c["new"], c["old"]))
        for n, u, d in weekly:
            if -20 <= (D(d) - D(c["day"])).days <= 21: out.append(("IDENTITY", n, u, d, c["new"], c["old"]))
    # official papers a company or its adviser published on its own site, because the exchange's library does not hold them: "address | day it was filed"
    for l in (ROOT / "data/outside_documents.txt").read_text(encoding="utf-8").splitlines():
        if l.strip() and not l.startswith("#"): u, d = [x.strip() for x in l.split("|")]; out.append(("OUTSIDE", u.rsplit("/", 1)[-1], u, d))
    for r in listing("2000-01-01T00:00:00Z", OFFERS, "/Listings-site"):
        n = r.get("Name") or ""
        if n.lower().endswith(".pdf"): out.append(("OFFER", n, sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10]))
    wanted = sorted({l["issuer"] for l in acts["leads"]})
    for n, u, d, w in files:
        k = "_" + re.sub(r"[^A-Z0-9]+", "_", n.upper()) + "_"
        if ANNUAL.search(k) and not NOT_ANNUAL.search(k) and (not w or w in wanted): out.append(("TABLE", n, u, d, wanted))
    return sorted(set(map(lambda j: json.dumps(j), out)))


def main():
    shard, shards = int(sys.argv[1]), int(sys.argv[2]); only = set(filter(None, os.environ.get("ONLY", "").split(","))); every = [j for j in map(json.loads, jobs()) if not only or j[0] in only]; mine = [j for i, j in enumerate(every) if i % shards == shard]
    print("JOBS", shard, len(mine), "of", len(every), {k: sum(j[0] == k for j in every) for k in ("MISSING", "RULE", "IDENTITY", "OUTSIDE", "OFFER", "TABLE")}, flush=True)
    with ProcessPoolExecutor(int(os.environ.get("READERS", "4"))) as ex:
        for r in ex.map(_job, mine, chunksize=2):
            if r: print("EV", json.dumps(r, ensure_ascii=False), flush=True)
    print("SHARDDONE", shard, flush=True)


if __name__ == "__main__": main()
