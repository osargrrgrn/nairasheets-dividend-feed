"""Read-only helper: print the text of NGX documents chosen by number (data/doc_ids.txt), or list file names that match a keyword.
Lines: `43702` prints that document's text; `name:FIDELITY` lists listing names containing it. No writes, no secrets."""
import re
import sys
import time
from pathlib import Path

import requests

from . import sharepoint_index as sp
from .pdf_extract import download_pdf_text

ROOT = Path(__file__).resolve().parents[1]


def listing(since="2024-01-01T00:00:00Z"):
    out = []
    with requests.Session() as s:
        skip = 0
        for _ in range(200):
            rows, status = sp._fetch_page(s, since, skip)
            if rows is None:
                print("listing error", status)
                break
            out.extend(rows)
            if len(rows) < sp.PAGE:
                break
            skip += sp.PAGE
    return out


def main():
    wants = [l.strip() for l in (ROOT / "data/doc_ids.txt").read_text().splitlines() if l.strip() and not l.startswith("#")]
    rows = listing()
    print("listing files:", len(rows))
    by_num = {}
    for r in rows:
        m = re.match(r"(\d+)_", r.get("Name") or "")
        if m:
            by_num.setdefault(m.group(1), r)
    for w in wants:
        if w.startswith("name:"):
            k = w[5:].upper()
            print(f"\n### names containing {k}")
            for r in rows:
                n = r.get("Name") or ""
                if k in n.upper() and n.lower().endswith(".pdf"):
                    print("  ", n[:150])
            continue
        r = by_num.get(w) or next((x for x in rows if (x.get("Name") or "").startswith(w)), None)
        if not r:
            print(f"\n### {w}: not in listing")
            continue
        url = sp._to_url(r.get("ServerRelativeUrl") or f"{sp.FOLDER}/{r['Name']}")
        t = re.sub(r"\s+", " ", download_pdf_text(url) or "")
        print(f"\n### {w} {r['Name'][:140]} chars={len(t)}")
        print(t[:4500])
        sys.stdout.flush()


if __name__ == "__main__":
    main()
