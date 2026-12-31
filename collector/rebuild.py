"""Isolated full rebuild of the dividend feed, with publication disabled. Read-only to the outside world.

Runs only in a throwaway CI checkout (REBUILD_ISOLATED=1, never on main, no secrets, no commit step). It blanks the feed, the pending list, the
archive and the collector state in that checkout, then runs the normal collector from discovery onward, repeatedly, with the per-run caps lifted.
It does NOT run the manual corrections, forced reprocessing or amount auto-repair, and it is never given any benchmark value: the benchmark is
read only at the very end, to grade the result.
"""
import csv, json, os, random, re, sys, time
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def guard():
    if os.environ.get("REBUILD_ISOLATED") != "1":
        sys.exit("refusing: set REBUILD_ISOLATED=1 (CI throwaway checkout only)")
    if os.environ.get("GITHUB_REF", "").endswith("/main"):
        sys.exit("refusing to run on main")


def blank():
    from .publish import write_csv
    write_csv(ROOT / "docs/dividends.csv", [])
    write_csv(ROOT / "docs/pending_dividends.csv", [], with_provenance=True)
    (ROOT / "disclosure_archive.json").write_text("[]")
    (ROOT / "collector_state.json").write_text("{}")
    (ROOT / "review_queue.json").write_text("[]")
    for f in ("forced_reprocess.json", "data/revision_notices.json", "data/document_readings.json", "docs/dividend_revisions.csv", "docs/dividend_series.csv", "docs/dividend_collisions.csv", "docs/dividend_superseded.csv", "docs/dividends_payment_unconfirmed.csv", "docs/dividend_evidence.csv"):
        (ROOT / f).unlink(missing_ok=True)


def rows(path):
    p = Path(path)
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def run_collector(max_rounds=40, per_round=400, budget_s=17400):
    """Repeat the normal collector the way the live schedule does. One run finds at most MAX_NEW_PDFS (80) new documents, so a rebuild needs
    many rounds to reach the whole backlog; stop when a round finds nothing new and nothing is left to read."""
    from . import run, discover
    # The live schedule caps new documents at 80 per run; an isolated rebuild may take them faster. Still the same discovery code, same sources.
    discover.MAX_NEW_PDFS = 600
    started = time.time()
    run.MAX_HISTORICAL_RECHECK = per_round
    run.MAX_BACKFILL_PROCESS_PER_RUN = per_round
    run.MAX_PRIORITY_RECHECK = per_round
    prev_archive = -1
    for n in range(1, max_rounds + 1):
        t = time.time()
        print(f"##### ROUND {n} (cap {per_round})", flush=True)
        run.main()
        st = json.loads((ROOT / "collector_state.json").read_text()).get("processed", {})
        arch = json.loads((ROOT / "disclosure_archive.json").read_text())
        todo = [a["url"] for a in arch if a.get("url") and a["url"] not in st]
        print(f"##### ROUND {n} done in {time.time()-t:.0f}s: archive {len(arch)} processed {len(st)} unprocessed {len(todo)}", flush=True)
        if not todo and len(arch) == prev_archive:
            break
        if time.time() - started > budget_s:
            print(f"##### TIME BUDGET REACHED after round {n}: archive {len(arch)} unprocessed {len(todo)}; grading what exists", flush=True)
            break
        prev_archive = len(arch)


# ---- Frozen input: the same document list, the same outside dates and the same order, so a difference between two runs can only come from code ----
SIDE_FILES = ("known_dates.json", "data/aliases_dynamic.json", "data/ticker_renames.json")


def _frozen_dir():
    return Path(os.environ.get("PDF_TEXT_CACHE_DIR") or ROOT / ".pdf_text_cache") / "_frozen"


def freeze():
    """After a live rebuild: keep its document list (added to any earlier list) and the outside tables it used."""
    d = _frozen_dir(); d.mkdir(parents=True, exist_ok=True)
    f = d / "manifest.json"
    items = {a["url"]: a for a in (json.loads(f.read_text()) if f.exists() else []) if a.get("url")}
    items.update({a["url"]: a for a in json.loads((ROOT / "disclosure_archive.json").read_text()) if a.get("url")})
    f.write_text(json.dumps([items[u] for u in sorted(items)]))
    for name in SIDE_FILES:
        if (ROOT / name).exists():
            (d / Path(name).name).write_bytes((ROOT / name).read_bytes())
    print(f"FROZEN input saved: {len(items)} documents")


def run_frozen(order="document", max_rounds=8):
    import hashlib
    os.environ["REBUILD_FROZEN"] = "1"
    d = _frozen_dir()
    items = json.loads((d / "manifest.json").read_text())
    # notices the title filter never let through, found by reading the whole library once (collector.historic_dividends); and the day each document was filed
    extra = ROOT / "data/gap_documents.json"
    if extra.exists():
        have = {a["url"]: a for a in items}
        for name, url, filed, wanted in json.loads(extra.read_text(encoding="utf-8")):
            if url in have: have[url]["filed"] = filed
            elif wanted: have[url] = dict(url=url, title=name.rsplit(".", 1)[0].replace("_", " "), source="exchange_list_gap", filed=filed)
        items = [have[u] for u in sorted(have)]
    for name in SIDE_FILES:
        if (d / Path(name).name).exists():
            (ROOT / name).write_bytes((d / Path(name).name).read_bytes())
    from . import run, symbol_changes      # only now: company aliases are read when the module loads
    normal = run.document_order
    if order == "reverse":
        pos = {a["url"]: -i for i, a in enumerate(sorted(items, key=normal))}
        run.document_order = lambda a: pos.get(a.get("url"), 0)
    elif order.startswith("shuffle"):
        mixed = sorted(items, key=normal); random.Random(int(order.split(":")[1])).shuffle(mixed)
        pos = {a["url"]: i for i, a in enumerate(mixed)}
        run.document_order = lambda a: pos.get(a.get("url"), 0)
    first = [True]

    def documents():
        out, first[0] = (items if first[0] else []), False
        return list(out)
    run.discover_official_pdfs = documents
    run.BACKFILL_YEARS = ()
    run.discover_ngx_api_backfill = lambda *a, **k: ([], {})
    run.update_known_dates_from_trw = lambda *a, **k: 0
    symbol_changes.update_ticker_renames = lambda *a, **k: 0
    run.MAX_HISTORICAL_RECHECK = run.MAX_BACKFILL_PROCESS_PER_RUN = run.MAX_PRIORITY_RECHECK = 10 ** 6
    ih = hashlib.sha1("\n".join(sorted(a["url"] for a in items)).encode()).hexdigest()[:16]
    print(f"##### FROZEN order={order} documents={len(items)} inputhash={ih}", flush=True)
    before = None
    for n in range(1, max_rounds + 1):
        t = time.time(); run.main()
        now = hashlib.sha1((ROOT / "docs/dividends.csv").read_bytes()).hexdigest()[:16]
        print(f"##### FROZEN order={order} round {n} feed {now} {time.time()-t:.0f}s", flush=True)
        if now == before:
            break
        before = now


def grade():
    from .check_coverage import compare
    ref = rows(ROOT / "audit/proposals/benchmark.csv")
    pub = rows(ROOT / "docs/dividends.csv")
    pend = rows(ROOT / "docs/pending_dividends.csv")
    arch = {a["url"]: a for a in json.loads((ROOT / "disclosure_archive.json").read_text())}
    state = json.loads((ROOT / "collector_state.json").read_text()).get("processed", {})
    print(f"RESULT published={len(pub)} pending={len(pend)} archive={len(arch)} processed={Counter(state.values())}")
    for name, feed in (("published", pub), ("published+pending", pub + [dict(p, event_id=p.get("event_id", "")) for p in pend])):
        out = list(compare(ref, feed))
        c = Counter(r[4] for r in out)
        print(f"BENCHMARK {name}: {dict(c)}")
        if name == "published":
            for r in out:
                u = r[6]
                found = "discovered" if u in arch else "NOT-DISCOVERED"
                print("BENCH", r[0], r[1], r[2], r[3], r[4], found, state.get(u, "-"), u.split("/")[-1][:55])
    return pub, pend, ref


def sample(pub, ref, n=30, seed=int(os.environ.get("SAMPLE_SEED", "387"))):
    from .pdf_extract import download_pdf_text
    bench = {r["ticker"] for r in ref}
    pool = [r for r in pub if r["ticker"] not in bench]
    random.Random(seed).shuffle(pool)
    print(f"OUTSIDE published events for tickers outside the benchmark: {len(pool)}; sampling {min(n, len(pool))}")
    for r in pool[:n]:
        try:
            t = re.sub(r"\s+", " ", download_pdf_text(r["source_url"]) or "")
        except Exception as exc:
            t = f"(download failed {type(exc).__name__})"
        m = re.search(r"dividend|distribution", t, re.I)
        ctx = t[max(0, m.start() - 120): m.end() + 260] if m else t[:200]
        print("SAMPLE", r["ticker"], r["dividend_per_share"], r["currency"], r["dividend_type"], r["qualification_date"], r["payment_date"], r["status"], r["confidence"],
              r["source_url"].split("/")[-1][:50], "||", ctx, flush=True)


def stale(pub):
    """Rows of the 3.8.4 corrected draft that the clean rebuild did not produce: legacy rows to review."""
    old = rows(ROOT / "audit/dividend-integrity-3.8.4/dividends.corrected.csv")
    key = lambda r: (r["ticker"], r["dividend_per_share"], r["qualification_date"], r["payment_date"])
    new = {key(r) for r in pub}
    gone = [r for r in old if key(r) not in new]
    added = [r for r in pub if key(r) not in {key(o) for o in old}]
    print(f"DRIFT old_draft={len(old)} rebuilt={len(pub)} in_draft_not_rebuilt={len(gone)} rebuilt_not_in_draft={len(added)}")
    arch = {a["url"] for a in json.loads((ROOT / "disclosure_archive.json").read_text())}
    for r in gone:
        print("GONE", "in-archive" if r["source_url"] in arch else "not-discovered", r["ticker"], r["dividend_per_share"], r["dividend_type"], r["qualification_date"], r["payment_date"], r["status"], r["source_url"].split("/")[-1][:50])
    for r in added:
        print("NEW", r["ticker"], r["dividend_per_share"], r["dividend_type"], r["qualification_date"], r["payment_date"], r["status"], r["source_url"].split("/")[-1][:50])


MONEY = r"(?:₦|=N=|NGN|\bN|#)\s?"


def currency_words(text, amount, currency):
    """Does the document itself write this amount in this currency? A separate, simple check that shares nothing with the reader."""
    t = re.sub(r"\s+", " ", text or "")
    a = float(amount); forms = {f"{a:.2f}", f"{a:g}", f"{a:,.2f}"}
    if currency == "NGN":
        kobo = {f"{a*100:g}", f"{a*100:.2f}"}
        pats = [MONEY + re.escape(f) + r"(?!\d)" for f in forms] + [r"(?<![\d.])" + re.escape(k) + r"\s*k(?:obo)?\b" for k in kobo]
    else:
        cents = {f"{a*100:g}", f"{a*100:.2f}"}
        pats = [r"(?:US\s?\$|USD|\$)\s?" + re.escape(f"{a:g}") + r"(?!\d)"] + [r"(?<![\d.])" + re.escape(c) + r"\s*(?:US\s*)?cents?\b" for c in cents]
    for pat in pats:
        m = re.search(pat, t, re.I)
        if m: return t[max(0, m.start() - 50): m.end() + 40]
    return ""


def verify_currencies(ref, pub):
    """For every benchmark event: the words in an official document that state the amount and its currency."""
    from .pdf_extract import download_pdf_text
    from .assemble import load
    docs = {}
    for r in load().values(): docs.setdefault(r["ticker"], []).append(r["source_url"])
    feed = {(r["ticker"], float(r["dividend_per_share"]), r["payment_date"]): r for r in pub}
    n = 0
    for b in ref:
        row = feed.get((b["ticker"], float(b["amount"]), b["pay"])) or {}
        found = {}
        for cur in ("NGN", "USD"):
            for u in [b["url"], row.get("source_url")] + sorted(docs.get(b["ticker"], [])):
                if not u or cur in found: continue
                try: w = currency_words(download_pdf_text(u), b["amount"], cur)
                except Exception: w = ""
                if w: found[cur] = (u.split("/")[-1][:40], w)
        verdict = "VERIFIED" if len(found) == 1 else ("BOTH" if found else "NONE")
        n += verdict == "VERIFIED"
        print("CURRENCY", b["ticker"], b["amount"], b["pay"], verdict, " || ".join(f"{c}: {d}: {w}" for c, (d, w) in found.items()))
    print(f"CURRENCIES verified={n} of {len(ref)}")


def independent_sample(pub, n=40):
    """Every dividend of companies nobody has looked at yet, with the words around the amount in its own document."""
    from .pdf_extract import download_pdf_text
    seen = {l.strip() for l in (ROOT / "audit/reviewed_companies.txt").read_text().splitlines() if l and not l.startswith("#")}
    pool = [r for r in pub if r["ticker"] not in seen]
    print(f"INDEPENDENT companies={len({r['ticker'] for r in pool})} events={len(pool)} (companies already reviewed are left out)")
    for r in pool[:n]:
        try: t = re.sub(r"\s+", " ", download_pdf_text(r["source_url"]) or "")
        except Exception as exc: t = type(exc).__name__
        spots = [m.start() for m in re.finditer(r"(?i)(?:dividend|distribution)[^.]{0,80}?(?:₦|N|kobo|k\b|cent|\d)", t)][:2]
        print("IND", r["ticker"], r["dividend_per_share"], r["currency"], r["dividend_type"], r["qualification_date"], r["payment_date"], r["status"], r["source_url"].split("/")[-1][:60], "||",
              " .. ".join(t[max(0, i - 40): i + 330] for i in spots), flush=True)


def unseen_documents(n=60):
    """Documents about dividends paid before the feed starts (2024). They never enter the feed, so nobody has checked them or tuned the reader on them."""
    from .assemble import load
    from .pdf_extract import download_pdf_text
    pool = [r for r in load().values() if r["dividend_per_share"] > 0 and (r["payment_date"] or r["qualification_date"]) and max(r["payment_date"], r["qualification_date"]) < "2024-01-01"]
    pool.sort(key=lambda r: r["source_url"])
    print(f"UNSEEN documents={len(pool)}")
    for r in pool[:n]:
        try: t = re.sub(r"\s+", " ", download_pdf_text(r["source_url"]) or "")
        except Exception as exc: t = type(exc).__name__
        def words(pattern, width):
            m = re.search(pattern, t, re.I)
            return t[max(0, m.start() - 30): m.end() + width] if m else "-"
        print("UNSEEN", r["ticker"], r["dividend_per_share"], r["currency"], r["dividend_type"], "Q", r["qualification_date"], "P", r["payment_date"], "FLAG" if r["unverified"] else "ok", r["source_url"].split("/")[-1][:46], "|| A:",
              words(r"(?:dividend|distribution)\s+(?:payment\s+)?(?:of|in the sum|at the rate)", 90), "|| Q:", words(r"close of business", 45), "|| P:", words(r"payment date|will be paid (?:on|by)|payable on|credited (?:on|by)", 70), flush=True)


def audit_against_documents(pub):
    """Read every known document on its own and list published rows that another official filing contradicts."""
    from .pdf_extract import compact, download_pdf_text
    from .parse import parse_dividend_pdf
    from .tickers import resolve_ticker
    from .feed_checks import disputed
    readings = []
    for a in json.loads((ROOT / "disclosure_archive.json").read_text()):
        try:
            t = compact(download_pdf_text(a["url"]) or "")
            if "dividend" not in t.lower() and "distribution" not in t.lower(): continue
            e = parse_dividend_pdf(t, a["url"], a.get("title", ""), "")
        except Exception:
            continue
        if e.dividend_per_share > 0:
            readings.append(dict(e.to_dict(), ticker=resolve_ticker(e.company, a.get("title", "")) or e.ticker or a.get("ticker") or ""))
    out = disputed(pub, readings)
    print(f"DISPUTES readings={len(readings)}", dict(Counter(c for c, *_ in out)), "rows", len({(p['ticker'], p['dividend_per_share'], p['qualification_date']) for _, p, *_ in out}))
    for c, p, v, name in out:
        print("DISPUTE", c, p["ticker"], p["dividend_per_share"], p["qualification_date"], p["payment_date"], p["status"], "| other:", v, name)


def main():
    guard()
    if "--grade-only" not in sys.argv:
        blank()
        if "--frozen" in sys.argv:
            run_frozen(sys.argv[sys.argv.index("--frozen") + 1])
        else:
            run_collector()
            freeze()
    pub, pend, ref = grade()
    stale(pub)
    sample(pub, ref)
    if "--frozen" in sys.argv and sys.argv[-1] == "document":
        audit_against_documents(pub)
        verify_currencies(ref, pub)
        independent_sample(pub)
        unseen_documents()
        from .assemble import load
        for u, r in sorted(load().items()):
            print("READING", json.dumps({k: v for k, v in r.items() if v and k not in ("company", "registrar")}, ensure_ascii=False))
    from .feed_checks import check
    findings = check(pub)
    from collections import Counter as C
    print("CHECKS", dict(C(c for c, _, _ in findings)))
    for c, i, d in findings:
        print("CHECK", c, i, d)
    from . import credit_check
    res = credit_check.check(ref, pub)
    print("CREDITCHECK", credit_check.summary(res))
    for r in res:
        if r["extra"]:
            print("CREDITEXTRA", r["ticker"], r["amount"], r["qualification"], r["payment"], "exact" if r["exact"] else "NOT-EXACT", "extra rows:", r["extra"])
    for r in pub:
        print("ROW", r["ticker"], r["dividend_per_share"], r["currency"], r["dividend_type"], r["qualification_date"], r["payment_date"], r["status"], r["confidence"], r["source_url"].split("/")[-1][:60])
    for r in pend:
        print("PENDROW", r.get("ticker"), r.get("dividend_per_share"), r.get("currency"), r.get("dividend_type"), r.get("qualification_date"), r.get("payment_date"), r.get("status"), r.get("confidence"), (r.get("source_url") or "").split("/")[-1][:60], "|", (r.get("unverified") or "")[:120])
    if sys.argv[-1] == "document":
        for f, tag in (("dividends_payment_unconfirmed.csv", "WAITLINE"), ("dividend_evidence.csv", "EVIDLINE")):
            for l in (ROOT / "docs" / f).read_text(encoding="utf-8-sig").splitlines(): print(tag, l)
        for l in (ROOT / "docs/dividends.csv").read_text(encoding="utf-8-sig").splitlines(): print("CSVLINE", l)   # the whole rebuilt feed, so it can be tested with the app before anything is published
    import hashlib
    hh = lambda xs: hashlib.sha1("\n".join(sorted(xs)).encode()).hexdigest()[:16]
    st = json.loads((ROOT / "collector_state.json").read_text()).get("processed", {}); rq = json.loads((ROOT / "review_queue.json").read_text())
    print("WAITHASH", hashlib.sha1((ROOT / "docs/dividends_payment_unconfirmed.csv").read_bytes()).hexdigest()[:16], "EVIDHASH", hashlib.sha1((ROOT / "docs/dividend_evidence.csv").read_bytes()).hexdigest()[:16])
    print("HELDHASH", hh(json.dumps({k: v for k, v in r.items() if k != "last_verified"}, sort_keys=True) for r in pend), "rows", len(pend), "LABELHASH", hh(f"{u}|{s}" for u, s in st.items()), dict(sorted(Counter(st.values()).items())), "REVIEWHASH", hh(json.dumps(i, sort_keys=True) for i in rq), "items", len(rq))
    lines = sorted(f"{r['ticker']}|{r['dividend_per_share']}|{r['currency']}|{r['dividend_type']}|{r['qualification_date']}|{r['payment_date']}|{r['status']}" for r in pub)
    print("ROWHASH", hashlib.sha1("\n".join(lines).encode()).hexdigest()[:16], "rows", len(lines), "(same value on two runs over the same cached text = repeatable)")
    for f in ("docs/dividend_revisions.csv",):
        for r in rows(ROOT / f):
            print("REVISION", r)


if __name__ == "__main__":
    main()
