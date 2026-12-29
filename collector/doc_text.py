"""Read-only helper: print the text of NGX documents chosen by number (data/doc_ids.txt), or list file names that match a keyword.
Lines: `43702` prints that document's text; `name:FIDELITY` lists listing names containing it. No writes, no secrets."""
import os
import re
import sys
import time
from pathlib import Path

import requests

from . import sharepoint_index as sp
from .pdf_extract import download_pdf_text

ROOT = Path(__file__).resolve().parents[1]


def _page(session, folder, since, skip):
    url = (f"{sp.BASE}/_api/web/GetFolderByServerRelativeUrl('{folder}')/Files?$select=Name,ServerRelativeUrl,TimeCreated"
           f"&$filter=TimeCreated ge datetime'{since}'&$top={sp.PAGE}&$skip={skip}")
    r = session.get(url, headers=sp.HEADERS, timeout=sp.TIMEOUT)
    if r.status_code != 200:
        return None, r.status_code
    return r.json().get("d", {}).get("results", []), 200


def listing(since="2024-01-01T00:00:00Z", folder=sp.FOLDER):
    out = []
    with requests.Session() as s:
        skip = 0
        for _ in range(200):
            rows, status = _page(s, folder, since, skip)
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
    rows = listing(os.environ.get("DOC_SINCE","2024-01-01T00:00:00Z"))
    print("listing files:", len(rows))
    by_num = {}
    for r in rows:
        m = re.match(r"(\d+)_", r.get("Name") or "")
        if m:
            by_num.setdefault(m.group(1), r)
    for w in wants:
        if w.startswith("probe:"):
            with requests.Session() as sess:
                for path in w[6:].split("|"):
                    try:
                        r = sess.get(sp.BASE + path, headers=sp.HEADERS, timeout=sp.TIMEOUT)
                        body = r.text[:600].replace("\n", " ")
                        print(f"\n### probe {path} -> {r.status_code} {len(r.content)} bytes {body}")
                    except Exception as exc:
                        print(f"\n### probe {path} -> {exc!r}")
            continue
        if w.startswith("alt:"):
            folder, _, k = w[4:].partition("|")
            alt = listing("2023-01-01T00:00:00Z", folder)
            print(f"\n### folder {folder}: {len(alt)} files; names containing {k}")
            for r in alt:
                n = r.get("Name") or ""
                if k.upper() in n.upper():
                    print("  ", n[:150], (r.get("TimeCreated") or "")[:10])
            continue
        if w.startswith("url:"):
            try:
                if w.lower().endswith(".pdf"):
                    from .parse import parse_dividend_pdf
                    t = re.sub(r"\s+", " ", download_pdf_text(w[4:]) or "")
                    print(f"\n### {w} chars={len(t)}\n  FULLTEXT {t[:5000]}")
                    e = parse_dividend_pdf(t, w[4:], w.rsplit("/", 1)[-1], "")
                    print(f"  PARSED amount={e.dividend_per_share} {e.currency} type={e.dividend_type} qual={e.qualification_date} pay={e.payment_date} {e.unverified}")
                else:
                    r = requests.get(w[4:], headers={"User-Agent": "Mozilla/5.0"}, timeout=40)
                    print(f"\n### {w} -> {r.status_code} {len(r.content)} bytes")
                    for u in sorted(set(re.findall(r"https?:[^\s\"'<>]+?\.pdf", r.text.replace("\\/", "/"))))[:200]: print("  PDF", u)
            except Exception as exc:
                print(f"\n### {w} -> {exc!r}")
            continue
        if w.startswith("name:"):
            k = w[5:].upper()
            print(f"\n### names containing {k}")
            for r in rows:
                n = r.get("Name") or ""
                if k in n.upper() and n.lower().endswith(".pdf"):
                    print("  ", n[:150], (r.get("TimeCreated") or "")[:10])
            continue
        r = by_num.get(w) or next((x for x in rows if (x.get("Name") or "").startswith(w)), None)
        if not r:
            print(f"\n### {w}: not in listing")
            continue
        url = sp._to_url(r.get("ServerRelativeUrl") or f"{sp.FOLDER}/{r['Name']}")
        t = re.sub(r"\s+", " ", download_pdf_text(url) or "")
        print(f"\n### {w} {r['Name'][:140]} chars={len(t)}")
        try:
            from .parse import parse_dividend_pdf
            from .tickers import resolve_ticker
            title = sp._title_from_url(url) if hasattr(sp, "_title_from_url") else r["Name"]
            from .discover import _title_from_url
            title = _title_from_url(url)
            ev = parse_dividend_pdf(t, url, title, resolve_ticker("", title) or "")
            from .pdf_extract import compact as _compact
            _raw = download_pdf_text(url) or ""
            _ev2 = parse_dividend_pdf(_compact(_raw), url, title, "")
            print(f"  PIPELINEPATH amount={_ev2.dividend_per_share} {_ev2.currency} type={_ev2.dividend_type} conf={_ev2.confidence} newlines={_raw.count(chr(10))} title={title[:90]!r}")
            for _m in list(re.finditer(r"(?i)cents?|kobo", _raw))[:3]:
                print("  RAWWIN " + repr(_raw[max(0,_m.start()-80):_m.end()+40]))
            if os.environ.get("DOC_TEXT_FULL"): print("  FULLTEXT " + t[:12000])
            print(f"  PARSED amount={ev.dividend_per_share} {ev.currency} type={ev.dividend_type} qual={ev.qualification_date} pay={ev.payment_date} status={ev.status} conf={ev.confidence} unverified={ev.unverified}")
            from .parse import infer_currency_and_dps, normalize_ngx_dividend_text, classify_document
            tr = []
            nt = normalize_ngx_dividend_text(t)
            infer_currency_and_dps(nt, classify_document(title, nt), tr)
            for c in sorted(tr, key=lambda x: -x["score"])[:6]:
                print(f"    CAND {c['score']} {c['currency']} {c['value']} :: {c.get('match','')[:150]}")
        except Exception as exc:
            print("  PARSE ERROR", repr(exc))
        if w.endswith("!") or True:
            seen = -999
            for m in re.finditer(r"(?i)dividend|distribution", t):
                if m.start() - seen < 700 or seen > 2000:
                    continue
                seen = m.start()
                print("  ..", t[max(0, m.start() - 250): m.start() + 450])
        sys.stdout.flush()


if __name__ == "__main__":
    main()
