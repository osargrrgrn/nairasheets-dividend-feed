"""Shadow acceptance run. Read-only. Reads each listed notice with the page-by-page reader, applies the independent proposal checks
(collector/proposal_audit.py) and prints one line per notice plus a summary. Nothing is written to docs/ and no income is ever recognised.
Usage: python -u -m collector.shadow_run <manifest.json> <out.json>  (manifest: list of {url,title,ticker?,group?})"""
import json, sys, csv
from concurrent.futures import ThreadPoolExecutor
from .pdf_extract import download_pdf_text_ex
from .proposal_audit import audit, official

def read(url):
    return download_pdf_text_ex(url, budget_s=240)


def screen(items, filing_date):
    # Deduplicate downloads. Evaluate all notices together for collision checks.
    # Retrospective batch only. Dates are used for the lifecycle check.
    urls = list(dict.fromkeys(i["url"] for i in items if official(i["url"])))
    def fetch(url):
        try:
            return read(url)
        except Exception as exc:
            return "", {"complete": False, "error": type(exc).__name__}
    with ThreadPoolExecutor(4) as ex:
        cache = dict(zip(urls, ex.map(fetch, urls)))
    return audit(items, cache.__getitem__, as_of=filing_date)

def main():
    items = json.load(open(sys.argv[1]))
    from types import SimpleNamespace
    from datetime import date
    from .reconcile import document_date
    def filing_date(item):
        return document_date(SimpleNamespace(announcement_date="", source_title=item.get("title", ""))) or date.today()
    rows = screen(items, filing_date)
    group = {i["url"]: i.get("group", "") for i in items}
    for r in rows:
        r["group"] = group.get(r["url"], "")
        if any("corroborating" in x or "status" in x for x in r.get("issues", [])):
            print("CTX", r["url"].split("/")[-1][:40], "|", r.get("amount"), "|", " ## ".join(r.get("ctx", []))[:420].replace("\n", " "), "|| STATUS:", " ## ".join(r.get("sctx", []))[:240], flush=True)
        print("SHADOW", r["group"], r.get("ticker"), r.get("amount"), r.get("qualification"), r.get("payment"), r["decision"], "|", "; ".join(r.get("issues", []))[:160], "|", r["url"].split("/")[-1][:60], flush=True)
    json.dump(rows, open(sys.argv[2], "w"), indent=1)
    n = len(rows); prev = sum(r["decision"] == "proposed_preview" for r in rows)
    print(f"SUMMARY notices={n} proposed_preview={prev} review={n - prev}", flush=True)

if __name__ == "__main__":
    main()
