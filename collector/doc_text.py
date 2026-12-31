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


def _page(session, folder, since, skip, web=""):
    url = (f"{sp.BASE}{web}/_api/web/GetFolderByServerRelativeUrl('{folder}')/Files?$select=Name,ServerRelativeUrl,TimeCreated"
           f"&$filter=TimeCreated ge datetime'{since}'&$top={sp.PAGE}&$skip={skip}")
    r = session.get(url, headers=sp.HEADERS, timeout=sp.TIMEOUT)
    if r.status_code != 200:
        return None, r.status_code
    return r.json().get("d", {}).get("results", []), 200


def listing(since="2024-01-01T00:00:00Z", folder=sp.FOLDER, web=""):
    out = []
    with requests.Session() as s:
        skip = 0
        for _ in range(200):
            rows, status = _page(s, folder, since, skip, web)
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
        if w == "stats":
            from collections import Counter
            keys = {"all": ".", "bonus": "BONUS", "reconstruction": "RECONSTRUCT|CONSOLIDATION_OF|SHARE_SPLIT|STOCK_SPLIT|SUB.?DIVISION|REVERSE", "scrip": "SCRIP", "listing": "LISTING", "cancel": "CANCEL|WITHDRAW|RESCI", "resolution": "RESOLUTION", "agm": "ANNUAL_GENERAL|AGM|GENERAL_MEETING", "dividend/action": "DIVIDEND|CORPORATE_ACTION_|CORPORATE_ACTIONS_ANN", "scheme": "SCHEME", "allot": "ALLOT", "credit": "CREDIT"}
            yr = lambda r: (r.get("TimeCreated") or "")[:4]
            for k, p in keys.items(): print("STATS", k, dict(sorted(Counter(yr(r) for r in rows if re.search(p, r["Name"].upper().replace(" ", "_"))).items())))
            for k in ("bonus", "reconstruction", "scrip", "allot", "scheme"):
                for r in rows:
                    if re.search(keys[k], r["Name"].upper().replace(" ", "_")): print("NAMED", k, (r.get("TimeCreated") or "")[:10], r["Name"][:120])
            f = "/market_data-site/other-market-information-site/Week Market Report"
            wk = listing("2003-01-01T00:00:00Z", f, f.rsplit("/", 1)[0]); print("STATS weekly by name year", dict(sorted(Counter((re.search(r"20\d\d", r["Name"]) or [None])[0] or "?" for r in wk).items())))
            for r in wk[:6] + wk[-3:]: print("WKNAME", r["Name"])
            continue
        if w == "libraries":
            # Which document libraries does NGX publish at all? A library nobody lists is a gap that no reader can close.
            with requests.Session() as sess:
                def ask(path):
                    try:
                        r = sess.get(sp.BASE + path, headers=sp.HEADERS, timeout=sp.TIMEOUT)
                        return r.json().get("d", {}).get("results", []) if r.status_code == 200 else f"status {r.status_code}"
                    except Exception as exc: return repr(exc)[:90]
                todo, seen = [""], set()
                while todo:
                    web = todo.pop(0)
                    if web in seen: continue
                    seen.add(web)
                    subs = ask(web + "/_api/web/webs?$select=ServerRelativeUrl,Title")
                    if isinstance(subs, list): todo += [x["ServerRelativeUrl"].rstrip("/") for x in subs]
                    ls = ask(web + "/_api/web/lists?$select=Title,ItemCount,Hidden,BaseTemplate,RootFolder/ServerRelativeUrl&$expand=RootFolder")
                    print(f"\n### web '{web}' subsites {len(subs) if isinstance(subs, list) else subs}")
                    if isinstance(ls, str): print("   lists", ls); continue
                    for l in ls:
                        if l.get("ItemCount") and not l.get("Hidden"): print("LIB", web or "/", "|", l["Title"], "|", l["ItemCount"], "|", l.get("BaseTemplate"), "|", l["RootFolder"]["ServerRelativeUrl"])
            continue
        if w.startswith("survey:"):
            # survey:<list title>|<how many examples>: names, folders and years only. Nothing is opened.
            from collections import Counter
            title, _, k = w[7:].partition("|"); k = int(k or 12)
            url = f"{sp.BASE}/_api/web/lists/getbytitle('{title}')/items?$select=FileLeafRef,FileRef,Created,Modified&$top=5000"
            got = []
            with requests.Session() as sess:
                while url and len(got) < 120000:
                    r = sess.get(url, headers=sp.HEADERS, timeout=(10, 120))
                    if r.status_code != 200: print("survey status", r.status_code, r.text[:200]); break
                    d = r.json()["d"]; got += d["results"]; url = d.get("__next")
            files = [g for g in got if re.search(r"\.\w{2,5}$", g.get("FileLeafRef") or "")]
            print(f"\n### survey {title}: {len(got)} items, {len(files)} files")
            print("  created", dict(sorted(Counter((g["Created"] or "")[:4] for g in files).items())))
            print("  modified", dict(sorted(Counter((g["Modified"] or "")[:4] for g in files).items())))
            print("  years in names", dict(sorted(Counter(y for g in files for y in set(re.findall(r"(?<!\d)(?:19[89]\d|20[0-2]\d)(?!\d)", g["FileLeafRef"]))).items())))
            print("  types", Counter(g["FileLeafRef"].rsplit(".", 1)[-1].lower() for g in files).most_common(8))
            print("  folders", Counter(g["FileRef"].rsplit("/", 1)[0] for g in files).most_common(25))
            step = max(1, len(files) // k)
            for g in files[::step][:k]: print("   EX", g["Created"][:10], g["FileRef"][:170])
            hits = [g for g in files if re.search(r"(?i)bonus|reconstruct|scrip|dividend|corporate.?action|daily.?official|price.?list|weekly.?(?:market)?.?report", g["FileLeafRef"])]
            print("  action or price titles", len(hits), dict(sorted(Counter((g["Created"] or "")[:4] for g in hits).items())))
            for g in hits[::max(1, len(hits) // 25)][:25]: print("   HIT", g["Created"][:10], g["FileRef"][:170])
            continue
        if w.startswith("look:"):
            # look:<path>|<pages, e.g. 0,1,40>: size, page count and the text of some pages of one public file, kept in columns
            import io
            from pypdf import PdfReader
            path, _, want = w[5:].partition("|")
            with requests.Session() as sess: r = sess.get(sp._to_url(path), headers=sp.HEADERS, timeout=(10, 300))
            print(f"\n### look {path} -> {r.status_code} {len(r.content)} bytes")
            try:
                pdf = PdfReader(io.BytesIO(r.content)); n = len(pdf.pages); print("  pages", n)
                for i in [int(x) for x in (want or "0").split(",")]:
                    i = i if i >= 0 else n + i
                    if i < n: print(f"--- page {i}\n" + (pdf.pages[i].extract_text(extraction_mode="layout") or "(no text)")[:3800])
            except Exception as exc: print("  cannot read", repr(exc)[:120])
            continue
        if w.startswith("heads:"):
            # heads:<path>: a wide sheet printed to PDF comes out in strips. The pages that carry column names show where each strip begins.
            import io
            from pypdf import PdfReader
            with requests.Session() as sess: r = sess.get(sp._to_url(w[6:]), headers=sp.HEADERS, timeout=(10, 300))
            pdf = PdfReader(io.BytesIO(r.content)); print(f"\n### heads {w[6:]} pages {len(pdf.pages)}")
            for i, pg in enumerate(pdf.pages):
                t = (pg.extract_text() or "").strip().split("\n"); first = t[0] if t else ""
                if re.search(r"(?i)[a-z]{4}", first) and not re.match(r"(?:Main Board|ASeM|Premium)", first): print("HEAD", i, "|", " / ".join(t[:14])[:420])
                if i % 47 == 0: print("AT", i, len(t), "|", re.sub(r"\s+", " ", first)[:110], "|", re.sub(r"\s+", " ", t[-1])[:110] if t else "")
            continue
        if w.startswith("near:"):
            # near:<number>|<words>: every place in one document where the words stand, and what the accounts reader makes of the whole
            from .accounts_evidence import read as paid_in, year_end
            num, _, find = w[5:].partition("|"); r = by_num.get(num)
            if not r: print("no document", num); continue
            t = re.sub(r"\s+", " ", download_pdf_text(sp._to_url(r["ServerRelativeUrl"])) or ""); last = -999; print(f"\n### near {num} chars={len(t)} year={year_end(t)} paid={paid_in(t)}")
            for m in re.finditer("(?i)" + find, t):
                if m.start() - last > 300: last = m.start(); print("  NEAR", m.start(), "||", t[max(0, m.start() - 200): m.end() + 330])
            continue
        if w.startswith("frags:"):
            # frags:<path>|<pages>: every piece of text with its place on the page, to learn where each column stands
            import io
            from pypdf import PdfReader
            path, _, want = w[6:].partition("|")
            with requests.Session() as sess: r = sess.get(sp._to_url(path), headers=sp.HEADERS, timeout=(10, 300))
            pdf = PdfReader(io.BytesIO(r.content)); print(f"\n### frags {path} pages {len(pdf.pages)}")
            for i in [int(x) for x in want.split(",")]:
                got = []
                pdf.pages[i].extract_text(visitor_text=lambda t, cm, tm, fd, fs: got.append((round(tm[5] * cm[3] + cm[5], 1), round(tm[4] * cm[0] + cm[4], 1), t.strip())) if t.strip() else None)
                print("--- page", i, "pieces", len(got))
                for y, x, t in got[:130]: print("FR", y, x, repr(t)[:80])
            continue
        if w.startswith("names:"):
            # names:<folder>|<web>: every file name of one library, to compare what each holds
            folder, _, web = w[6:].partition("|")
            alt = listing("2000-01-01T00:00:00Z", folder, web)
            print(f"\n### names {folder}: {len(alt)} files")
            for r in alt: print("NAME", (r.get("TimeCreated") or "")[:10], r.get("Name"))
            continue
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
        if w.startswith("weekly:"):
            # NGX's own weekly market report: price adjustments for bonus issues, and notices of bonus, reconstructed or additional shares being listed
            folder = w[7:]
            alt = [r for r in listing("2012-01-01T00:00:00Z", folder, folder.rsplit("/", 1)[0]) if (r.get("Name") or "").lower().endswith(".pdf")]
            print(f"\n### weekly folder {folder}: {len(alt)} files")
            alt = [r for r in alt if re.search(r"20(?:22|23|24|25|26)", r["Name"])]
            from concurrent.futures import ThreadPoolExecutor

            def read(r):
                try:
                    return r["Name"], re.sub(r"\s+", " ", download_pdf_text(sp._to_url(r["ServerRelativeUrl"])) or "")
                except Exception as exc:
                    return r["Name"], "ERROR " + repr(exc)[:80]
            with ThreadPoolExecutor(8) as ex:
                got = list(ex.map(read, alt))
            print("weekly reports read:", len(got), "empty or failed:", sum(1 for _, t in got if len(t) < 500))
            for n, t in sorted(got):
                for m in re.finditer(r"(?i)\b\d+\s+for\s+(?:every\s+)?\d+\b", t):
                    c = t[max(0, m.start() - 110): m.end() + 60]
                    if not re.search(r"(?i)proposed bonus", c): print("  WKADJ", n[-34:], "||", c)
                for m in re.finditer(r"(?i)bonus\s+(?:issue|shares?)|share\s+(?:capital\s+)?reconstruct\w+|share\s+split|scrip\s+dividend", t):
                    c = t[max(0, m.start() - 330): m.end() + 200]
                    if re.search(r"(?i)listed|delist|suspension|additional", c): print("  WKLIST", n[-34:], "||", c)
            continue
        if w.startswith("week:"):
            # week:<words in the file name>|<words to find>: every mention of a company in one of NGX's weekly reports
            folder = "/market_data-site/other-market-information-site/Week Market Report"
            files, _, find = w[5:].partition("|")
            if "_weekly" not in globals(): globals()["_weekly"] = listing("2012-01-01T00:00:00Z", folder, folder.rsplit("/", 1)[0])
            for r in globals()["_weekly"]:
                n = r.get("Name") or ""
                if files not in n or not n.lower().endswith(".pdf"): continue
                t = re.sub(r"\s+", " ", download_pdf_text(sp._to_url(r["ServerRelativeUrl"])) or "")
                last = -999
                for m in re.finditer("(?i)" + find, t):
                    if m.start() - last < 260: continue
                    last = m.start(); print("  WEEK", n[-34:], "||", t[max(0, m.start() - 160): m.end() + 260])
            continue
        if w.startswith("sample:"):
            # sample:<how many>:<from>:<to>: documents picked by a fixed random seed among all dividend filings of a period, with what the reader makes of them
            import random
            from concurrent.futures import ThreadPoolExecutor
            from .discover import _title_from_url
            from .parse import parse_dividend_pdf
            from .pdf_extract import compact as _c
            _, k, a, b, *rest = w.split(":"); skip = int(rest[0]) if rest else 0
            pool = sorted((r for r in rows if a <= (r.get("TimeCreated") or "")[:10] <= b and re.search(r"(?i)dividend|corporate_action|corporate action", r["Name"]) and re.search(r"(?i)divid|corporate_action_|corporate_actions_ann|corporate_action\b", r["Name"]) and r["Name"].lower().endswith(".pdf")), key=lambda r: r["Name"])
            pick = random.Random(20261229).sample(pool, min(int(k), len(pool)))
            print(f"\n### sample {w}: {len(pick)} of {len(pool)}")

            def read(r):
                try:
                    url = sp._to_url(r["ServerRelativeUrl"]); raw = download_pdf_text(url) or ""
                    return r["Name"], re.sub(r"\s+", " ", raw), parse_dividend_pdf(_c(raw), url, _title_from_url(url), "")
                except Exception as exc:
                    return r["Name"], "ERROR " + repr(exc)[:90], None
            with ThreadPoolExecutor(4) as ex:
                for n, t, e in ex.map(read, pick[skip:]):
                    got = f"{e.dividend_per_share} {e.currency} {e.dividend_type} Q {e.qualification_date or '-'} P {e.payment_date or '-'} conf={e.confidence} FLAG={','.join(e.unverified) if e.unverified else 'none'}" if e else "-"
                    at = re.search(r"(?i)(?:dividend|distribution)\s+(?:payment\s+)?(?:of|in the sum|at the rate|:)|proposed dividend|\d+\s*kobo|[N\u20a6]\s?\d", t)
                    i = max(0, at.start() - 120) if at else 0
                    print("SMP", n[:80], "=>", got, "||", t[i:i + 1100], flush=True)
            continue
        if w.startswith("fresh:"):
            # fresh:<how many>:<from>:<to>: a sample of dividend filings nobody has read or tuned the reader on. Leaves out every document in the archive and
            # in earlier samples, takes at most one document from an issuer, and puts issuers that appear nowhere in the archive first.
            import json, random
            from concurrent.futures import ThreadPoolExecutor
            from .discover import _title_from_url
            from .parse import parse_dividend_pdf
            from .pdf_extract import compact as _c
            from .share_actions import file_issuer, issuer
            _, k, a, b = w.split(":")
            old = {u["url"].rsplit("/", 1)[-1].lower() for u in json.loads((ROOT / "disclosure_archive.json").read_text())}
            numbers = {m[1] for m in (re.match(r"(\d{3,6})[_%]", x) for x in old) if m}
            before = [l[4:].split(" => ")[0].strip() for f in sorted((ROOT / "audit/proposals").glob("unseen_sample_*.txt")) for l in f.read_text().splitlines() if l.startswith("SMP ")]
            who = lambda n: issuer(file_issuer(n))[0] or issuer(file_issuer(n))[1]
            known = {who(u["url"].rsplit("/", 1)[-1].replace("%20", " ")) for u in json.loads((ROOT / "disclosure_archive.json").read_text())} | {who(n) for n in before}
            pool = []
            for r in rows:
                n = r.get("Name") or ""
                m = re.match(r"(\d{3,6})_", n)
                if not (n.lower().endswith(".pdf") and a <= (r.get("TimeCreated") or "")[:10] <= b): continue
                if not re.search(r"(?i)divid|corporate[_ ]action[_ ](?!s)|corporate[_ ]actions?[_ ]ann|declaration", n): continue
                if sp._to_url(r["ServerRelativeUrl"]).rsplit("/", 1)[-1].lower() in old or (m and m[1] in numbers) or any(n.startswith(x) for x in before): continue
                pool.append(r)
            pool.sort(key=lambda r: r["Name"]); random.Random("fresh-3810" + a).shuffle(pool)
            seen, new, rest = set(), [], []
            for r in pool:
                i = who(r["Name"])
                if i in seen: continue
                seen.add(i); (rest if i in known else new).append(r)
            pick = (new + rest)[:int(k)]
            print(f"\n### fresh {w}: {len(pick)} of {len(pool)} unread documents; issuers never seen before {sum(1 for r in pick if r in new)}")

            def read2(r):
                try:
                    url = sp._to_url(r["ServerRelativeUrl"]); raw = download_pdf_text(url) or ""
                    return r, re.sub(r"\s+", " ", raw), parse_dividend_pdf(_c(raw), url, _title_from_url(url), "")
                except Exception as exc:
                    return r, "ERROR " + repr(exc)[:90], None
            with ThreadPoolExecutor(3) as ex:
                for r, t, e in ex.map(read2, pick):
                    got = f"{e.dividend_per_share} {e.currency} {e.dividend_type} Q {e.qualification_date or '-'} P {e.payment_date or '-'} conf={e.confidence} FLAG={','.join(e.unverified) if e.unverified else 'none'}" if e else "-"
                    at = re.search(r"(?i)proposed\s+(?:\w+\s+)?dividend|(?:dividend|distribution)\s+(?:payment\s+)?(?:of|in the sum|at the rate|:)|\d+\s*kobo", t)
                    i = max(0, at.start() - 300) if at else 0
                    print("SMP", r["Name"][:80], "=>", got, "||", (r.get("TimeCreated") or "")[:10], "new" if r in new else "known", len(t), "||", t[i:i + 1700], flush=True)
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
