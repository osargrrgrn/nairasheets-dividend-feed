"""Shadow acceptance run. Read-only. Reads each listed notice with the page-by-page reader, applies the independent proposal checks
(collector/proposal_audit.py) and prints one line per notice plus a summary. Nothing is written to docs/ and no income is ever recognised.
Usage: python -u -m collector.shadow_run <manifest.json> <out.json>  (manifest: list of {url,title,ticker?,group?})"""
import json, sys, csv
from concurrent.futures import ThreadPoolExecutor
from .pdf_extract import download_pdf_text_ex
from .proposal_audit import audit

def read(url):
    text, st = download_pdf_text_ex(url, budget_s=240)
    if not st["complete"]: text = text + "\nPARTLY_READ"   # a partly read page set is never a clean proposal
    return text

def main():
    items = json.load(open(sys.argv[1]))
    from types import SimpleNamespace
    from datetime import date
    from .reconcile import document_date
    def one(item):
        # judge each notice as of its own filing month, so a historical notice is tested as the proposal it was then
        d = document_date(SimpleNamespace(announcement_date="", source_title=item.get("title", ""))) or date.today()
        return audit([item], read, as_of=d)
    with ThreadPoolExecutor(4) as ex:
        parts = list(ex.map(one, items))
    rows = [r for p in parts for r in p]
    group = {i["url"]: i.get("group", "") for i in items}
    for r in rows:
        r["group"] = group.get(r["url"], "")
        if "PARTLY_READ" in " ".join(r.get("issues", [])): pass
        print("SHADOW", r["group"], r.get("ticker"), r.get("amount"), r.get("qualification"), r.get("payment"), r["decision"], "|", "; ".join(r.get("issues", []))[:160], "|", r["url"].split("/")[-1][:60], flush=True)
    json.dump(rows, open(sys.argv[2], "w"), indent=1)
    n = len(rows); prev = sum(r["decision"] == "proposed_preview" for r in rows)
    print(f"SUMMARY notices={n} proposed_preview={prev} review={n - prev}", flush=True)

if __name__ == "__main__":
    main()
