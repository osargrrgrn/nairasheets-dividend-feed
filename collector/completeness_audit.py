"""Completeness audit: re-read documents the collector set aside and report any that hold a real dividend that never reached the feed.
Read-only. Nothing is written to docs/ and nothing is published.
Usage: python -u -m collector.completeness_audit <min_doc_id> [max_doc_id] [out.csv]
For every document in collector_state.json whose id is in range and whose recorded outcome is a rejection (not_dividend, statement_noise,
non_actionable_noise, error), the current parser is run on the original PDF. A document is a candidate miss when the parser finds a per-share amount
and that amount is not already delivered (same ticker and amount in dividends.csv, or the document is already in pending/published)."""
import csv, json, re, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .pdf_extract import download_pdf_text
from .parse import parse_dividend_pdf, classify_document
from .tickers import resolve_ticker

ROOT = Path(__file__).resolve().parents[1]
REJECTED = {"not_dividend", "statement_noise", "non_actionable_noise", "error"}

def doc_no(u):
    m = re.search(r"/(\d+)_", u); return int(m.group(1)) if m else 0

def rows(p):
    f = ROOT / "docs" / p
    return list(csv.DictReader(open(f, encoding="utf-8-sig"))) if f.exists() else []

def amt(x):
    try: return round(float(x), 4)
    except Exception: return 0.0

def audit_one(item, timeout=150):
    """Each document is read in its own process with a hard time limit, so one huge scan cannot stall the audit."""
    import subprocess, sys as _s
    url, title, state = item
    try:
        p = subprocess.run([_s.executable, "-m", "collector.completeness_audit", "--one", url, title, state], capture_output=True, text=True, timeout=timeout, cwd=str(ROOT))
        line = [l for l in p.stdout.splitlines() if l.startswith("{")]
        if line: return json.loads(line[-1])
        return {"doc": doc_no(url), "state_before": state, "title": title, "url": url, "result": "read_failed: no output " + p.stderr[-60:].replace("\n", " ")}
    except subprocess.TimeoutExpired:
        return {"doc": doc_no(url), "state_before": state, "title": title, "url": url, "result": f"read_failed: over {timeout}s"}

def read_one(item):
    url, title, state = item
    out = {"doc": doc_no(url), "state_before": state, "title": title, "url": url, "amount": "", "qualification": "", "payment": "", "type": "", "unverified": "", "doc_type": "", "result": ""}
    try:
        text = download_pdf_text(url)
        out["doc_type"] = classify_document(title, text)
        e = parse_dividend_pdf(text=text, source_url=url, source_title=title, ticker="")
        e.ticker = resolve_ticker(e.company, title) or ""
        out.update(ticker=e.ticker, amount=e.dividend_per_share or "", qualification=e.qualification_date, payment=e.payment_date, type=e.dividend_type, unverified="; ".join(e.unverified))
        out["result"] = "amount_found" if (e.dividend_per_share or 0) > 0 else "no_dividend_amount"
    except Exception as ex:
        out["result"] = "read_failed: " + str(ex)[:80]
    return out

def main():
    if sys.argv[1] == "--one":
        print(json.dumps(read_one((sys.argv[2], sys.argv[3], sys.argv[4])))); return
    lo = int(sys.argv[1]); hi = int(sys.argv[2]) if len(sys.argv) > 2 else 10**9
    outp = sys.argv[3] if len(sys.argv) > 3 else "completeness_audit.csv"
    state = json.load(open(ROOT / "collector_state.json"))["processed"]
    titles = {x["url"]: x.get("title", "") for x in json.load(open(ROOT / "disclosure_archive.json"))}
    items = [(u, titles.get(u, ""), st) for u, st in state.items() if st in REJECTED and lo <= doc_no(u) <= hi]
    items.sort(key=lambda x: -doc_no(x[0]))
    print(f"documents to re-read: {len(items)}", flush=True)
    pub, pend = rows("dividends.csv"), rows("pending_dividends.csv")
    delivered_urls = {r["source_url"] for r in pub + pend}
    delivered = {(r["ticker"], amt(r["dividend_per_share"])) for r in pub}
    res = []
    with ThreadPoolExecutor(4) as ex:
        for i, o in enumerate(ex.map(audit_one, items), 1):
            if o["result"] == "amount_found":
                key = (o.get("ticker", ""), amt(o["amount"]))
                o["delivered"] = "yes" if (o["url"] in delivered_urls or key in delivered) else "NO"
            else: o["delivered"] = ""
            res.append(o)
            if o["result"] == "amount_found": print(f"CANDIDATE doc {o['doc']} {o.get('ticker')} {o['amount']} q={o['qualification']} p={o['payment']} delivered={o['delivered']} | {o['title'][:80]}", flush=True)
            if i % 5 == 0: print(f"... {i}/{len(items)}", flush=True)
    fields = ["doc", "state_before", "ticker", "title", "doc_type", "result", "amount", "qualification", "payment", "type", "unverified", "delivered", "url"]
    with open(outp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); w.writeheader(); w.writerows(res)
    n = lambda f: sum(1 for r in res if f(r))
    print(f"SUMMARY re-read={len(res)} failed={n(lambda r: r['result'].startswith('read_failed'))} no_amount={n(lambda r: r['result']=='no_dividend_amount')} "
          f"amount_found={n(lambda r: r['result']=='amount_found')} already_delivered={n(lambda r: r['delivered']=='yes')} NOT_DELIVERED={n(lambda r: r['delivered']=='NO')}", flush=True)

if __name__ == "__main__":
    main()
