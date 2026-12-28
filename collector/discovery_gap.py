"""Read-only discovery gap check. Lists the NGX document library (names only, no downloads) from a chosen start date and reports, for each
reference file: is it in the library listing, would the SharePoint tier filter keep it, would the irrelevance filter drop it, is it in our archive.
Also lists unnumbered or fund-like files the filters discard, as leads. Usage: python -u -m collector.discovery_gap [since YYYY-MM-DD]"""
import csv, json, re, sys
from pathlib import Path
import requests
from .sharepoint_index import _fetch_page, _tier, _title_of, _to_url, PAGE, MAX_PAGES
from .discover import _looks_strongly_irrelevant, _title_from_url

ROOT = Path(__file__).resolve().parents[1]
FUND = re.compile(r"NIDF|REIT|FUND|ETF|UNIT|TRUST|DISTRIBUTION|UNITHOLDER|CHAPEL|DENHAM|SFS|VETIVA|STANBIC.*ETF", re.I)

def main():
    since = (sys.argv[1] if len(sys.argv) > 1 else "2024-01-01") + "T00:00:00Z"
    files = []
    with requests.Session() as s:
        skip = 0
        for _ in range(MAX_PAGES):
            rows, status = _fetch_page(s, since, skip)
            if rows is None: print("listing failed", status); break
            files += rows
            if len(rows) < PAGE: break
            skip += PAGE
    pdfs = [r for r in files if (r.get("Name") or "").lower().endswith(".pdf")]
    print(f"LISTING files={len(files)} pdfs={len(pdfs)} since={since[:10]}", flush=True)
    archive = {x["url"] for x in json.load(open(ROOT / "disclosure_archive.json"))}
    byname = {r["Name"]: r for r in pdfs}
    for line in csv.DictReader(open(ROOT / "audit/proposals/benchmark.csv")):
        name = line["url"].split("/")[-1]
        inlist = name in byname or name.replace("%20", " ") in byname
        url = line["url"]
        t = _tier(name)
        print(f"REF {line['ticker']:10} {name[:60]:60} listed={inlist} tier={t} irrelevant={_looks_strongly_irrelevant(_title_from_url(url), url)} archived={url in archive} created={(byname.get(name) or {}).get('TimeCreated','')[:10]}", flush=True)
    miss = [r for r in pdfs if _tier(r["Name"]) is not None and _to_url(r.get("ServerRelativeUrl") or "") not in archive]
    print(f"COVERAGE tier_matching_files={sum(1 for r in pdfs if _tier(r['Name']) is not None)} not_in_archive={len(miss)} (numbered={sum(1 for r in miss if re.match(r'^[0-9]{3,6}_', r['Name']))})", flush=True)
    for r in sorted(miss, key=lambda r: r["TimeCreated"], reverse=True)[:70]: print(f"MISSING tier={_tier(r['Name'])} {r['TimeCreated'][:10]} {r['Name'][:120]}", flush=True)
    unnum = [r for r in pdfs if not re.match(r"^\d{3,6}_", r["Name"])]
    print(f"UNNUMBERED pdfs={len(unnum)} dropped_by_tier={sum(1 for r in unnum if _tier(r['Name']) is None)} not_in_archive={sum(1 for r in unnum if _to_url(r.get('ServerRelativeUrl') or '') not in archive)}", flush=True)
    for r in unnum:
        u = _to_url(r.get("ServerRelativeUrl") or "")
        if u not in archive and FUND.search(r["Name"]): print(f"LEAD tier={_tier(r['Name'])} {r['TimeCreated'][:10]} {r['Name'][:110]}", flush=True)

if __name__ == "__main__":
    main()
