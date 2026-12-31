"""Every dividend any company notice on the exchange's site speaks of, whatever its year. The daily feed only looks back to last year; this looks at everything.

    python -m collector.historic_dividends <shard> <shards>       read-only; prints JSON lines

    READ    one notice: what the feed's own reader takes from it, and the sentences about the dividend
    TABLE   the dividend history or unclaimed dividend table of an annual report: number, amount, year, day paid

Same documents and same shards as the share-action reader, so its saved text is used again and no page is fetched or scanned twice.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

# Papers that never announce a dividend. Everything else is read: what a title fails to say has cost whole dividends ("CORPORATE_DISCLOSURE", "..._PLC_CORPORATE_ACTIONS_JULY_2018").
NEVER = re.compile(r"FINANCIAL_STATEMENT|ANNUAL_REPORT|UNAUDITED|_UFS|EARNINGS?_FORECAST|FORECAST|INSIDER|SHARE_DEALING|CLOSED?_PERIOD|NOTICES?_OF_BOARD_MEETING|SHAREHOLDING_PATTERN|FREE_FLOAT|DIRECTORS?_DEALING|APPOINTMENT|RESIGNATION|RETIREMENT|COMMERCIAL_PAPER|VOTING_RIGHTS")
HISTORY = re.compile(r"(?i)unclaimed\s+dividend|dividend\s+(?:payment\s+)?(?:history|record|track)|(?:ten|five|10|5)[- ]year\s+dividend|history\s+of\s+dividend")


def _notice(r):
    from .evidence_run import _text, around
    from .parse import parse_dividend_pdf
    from .share_actions import document_issuer, issuer
    from .sharepoint_index import _tier
    name, url, day, _ = r
    try:
        t = _text(url)
        if not re.search(r"(?i)dividend|distribution", t): return None
        e = parse_dividend_pdf(t, url, name)
        got = {k: getattr(e, k, "") for k in ("ticker", "dividend_per_share", "currency", "dividend_type", "qualification_date", "payment_date", "closure_date", "announcement_date", "status", "confidence", "unverified")} if e else None
        return "READ", dict(name=name, url=url, filed=day, who=issuer(document_issuer(name, t))[0], tier=_tier(name), read=got, said=around(t, re.compile(r"(?i)dividend\s+(?:of|per|for|payment|payable|will|warrant|recommend|declared|-|:)|kobo\s+(?:per|for)|qualification\s+date|payment\s+date|closure\s+of\s+register"), 120, 260, 4))
    except Exception as exc: return "FAILED", dict(name=name, url=url, why=repr(exc)[:100])


def _report(r):
    import requests
    from . import sharepoint_index as sp
    from .share_actions import document_issuer, issuer
    name, url, day = r
    try:
        g = requests.get(url, headers=sp.HEADERS, timeout=120); g.raise_for_status()
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(g.content); f.flush(); t = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=180).stdout.decode("utf-8", "replace")
        keep = []
        for page in t.split("\f"):
            if not HISTORY.search(page): continue
            ls = [re.sub(r"\s{2,}", "  ", l).strip()[:180] for l in page.splitlines() if l.strip()]
            if sum(bool(re.search(r"\b(?:19|20)\d\d\b", l) and re.search(r"\d\.\d|\bkobo|\d\s*k\b", l)) for l in ls) >= 3: keep.append(ls[:80])
        return ("TABLE", dict(name=name, url=url, filed=day, who=issuer(document_issuer(name, t))[0], pages=keep[:3])) if keep else None
    except Exception as exc: return "FAILED", dict(name=name, url=url, why=repr(exc)[:100])


LIMIT_MB, LIMIT_S = 3000, 900


def guard(mb=LIMIT_MB):
    """One paper may not take the machine down: memory and file size are capped for the reader and for every program it starts."""
    import resource
    for what, n in ((resource.RLIMIT_AS, mb << 20), (resource.RLIMIT_FSIZE, 1 << 30)):
        hard = resource.getrlimit(what)[1]; n = n if hard == resource.RLIM_INFINITY else min(n, hard); resource.setrlimit(what, (n, hard))


def bounded(job, r, seconds=LIMIT_S):
    """The job's result, or a FAILED line that names the paper. Nothing is lost without a trace."""
    import signal
    def late(*_): raise TimeoutError(f"more than {seconds} seconds")
    signal.signal(signal.SIGALRM, late); signal.alarm(seconds)
    try: return job(r)
    except BaseException as exc: return "FAILED", dict(name=r[0], url=r[1], why=repr(exc)[:100])
    finally: signal.alarm(0)


def _notice_b(r): return bounded(_notice, r)
def _report_b(r): return bounded(_report, r)


def wanted(shard):
    """Later lines of the trigger file may name the shards to read again; without any, all are read."""
    try: only = [int(x) for l in open("data/historic_dividends_trigger.txt").read().split("\n")[1:] if l.startswith("only ") for x in l[5:].split()]
    except OSError: only = []
    return not only or shard in only


def other_notices(known):
    """Every filing whose title does not rule it out and which the share-action reader does not already cover."""
    from . import sharepoint_index as sp
    from .doc_text import listing
    out = {}
    for r in listing("2003-01-01T00:00:00Z"):
        n = r.get("Name") or ""; u = sp._to_url(r["ServerRelativeUrl"])
        if n.lower().endswith(".pdf") and u not in known and not NEVER.search(re.sub(r"[^A-Z0-9]+", "_", n.upper())): out[u] = (n, u, (r.get("TimeCreated") or "")[:10], False)
    return [out[u] for u in sorted(out)]


def main():
    from . import sharepoint_index as sp
    from .capital_history import ANNUAL, NOT_ANNUAL
    from .doc_text import listing
    from .share_action_docs import candidates
    shard, shards = int(sys.argv[1]), int(sys.argv[2])
    if not wanted(shard): print("SHARDSKIPPED", shard); return
    every = candidates()
    mine = [c for i, c in enumerate(every) if i % shards == shard and not c[3]]
    more = other_notices({c[1] for c in every}); mine += [c for i, c in enumerate(more) if i % shards == shard]; print("NOTICES", len(every), "and", len(more), "others", flush=True)
    books = []
    for folder, web in ((sp.FOLDER, ""), (sp.ALT_FOLDER, sp.ALT_WEB)):
        for r in listing("2003-01-01T00:00:00Z", folder, web):
            n = r.get("Name") or ""; k = "_" + re.sub(r"[^A-Z0-9]+", "_", n.upper()) + "_"
            if n.lower().endswith(".pdf") and ANNUAL.search(k) and not NOT_ANNUAL.search(k): books.append((n, sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10]))
    books = [b for i, b in enumerate(sorted(set(books), key=lambda b: b[1])) if i % shards == shard]
    print("JOBS", shard, len(mine), len(books), flush=True)
    with ProcessPoolExecutor(int(os.environ.get("READERS", "4")), initializer=guard) as ex:
        for job, work in ((_notice_b, mine), (_report_b, books)):
            for r in ex.map(job, work, chunksize=2):
                if r: print(r[0], json.dumps(r[1], ensure_ascii=False), flush=True)
    print("SHARDDONE", shard, flush=True)


if __name__ == "__main__": main()
