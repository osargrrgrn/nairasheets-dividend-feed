"""Dividends whose amount and register day are official but whose payment day is not, and the small files beside the feed.

They are rows of docs/dividends.csv like any other, with an empty payment_date, payment_date_status "unconfirmed" and the reason in payment_note. A reader that asks for a payment
date finds none, so it can neither schedule the money nor count it as paid.

    docs/symbol_changes.csv      old symbol, current symbol: lets a holding typed under an old symbol find its dividends
    docs/dividend_evidence.csv   for each dividend: the ex-dividend day, what its dates rest on, and what the exchange's list says about it
"""
import csv
import re

EVIDENCE = ("event_id", "ticker", "qualification_date", "ex_dividend_date", "qualification_basis", "evidence", "exchange_check", "settled", "payment_note", "documents")
SYMBOLS = ("old_symbol", "current_symbol", "changed_on", "kind", "company", "evidence")


def _write(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); w.writeheader()
        for r in rows: w.writerow({k: "; ".join(map(str, r[k])) if isinstance(r.get(k), (list, tuple)) else r.get(k, "") for k in fields})


def canonical(row):
    from .symbol_changes import canonical_ticker
    return dict(row, ticker=canonical_ticker(row["ticker"]) or row["ticker"])


def _key(r): return r["ticker"], (r.get("currency") or "NGN").upper(), round(float(r["dividend_per_share"]), 6), r["qualification_date"]


FACTS = ("payment_date", "dividend_per_share", "qualification_date")
def _says(paper, row):
    """What one paper says about the dividend shown: {fact: True when it states the same, False when it states another}. A fact the reader itself doubts says nothing."""
    doubt = {u.split(":", 1)[0] for u in paper.get("unverified") or []}; out = {}
    for f in FACTS:
        a, b = paper.get(f), row.get(f)
        if f in doubt or not a: continue
        if f == "dividend_per_share":
            if float(a) > 0: out[f] = abs(float(a) - float(b)) < 1e-6 and (paper.get("currency") or "NGN").upper() == (row.get("currency") or "NGN").upper()
        elif b: out[f] = a == b
    return out


def supporting_paper(row, papers):
    """The paper to link beside a dividend: the one that bears out what is shown, the payment day first, then the amount and the qualification day. A paper that gives another day or amount is never linked when one without a contradiction exists.
    The paper chosen so far stays unless another one bears out more; between equals the latest. Returns None when nothing better is on record."""
    mine = {row["source_url"], *(row.get("documents") or [])}; best = None; now = None
    for p in papers:
        same = _says(p, row); linked = p["source_url"] in mine
        # A paper from outside the group only when it names this very dividend: its amount or its qualification day, and the payment day.
        if not linked and not (same.get("payment_date") and (same.get("dividend_per_share") or same.get("qualification_date"))): continue
        right = [f for f in FACTS if same.get(f)]; wrong = any(v is False for v in same.values())
        rank = (not wrong, "payment_date" in right, len(right), p["source_url"] == row["source_url"], p.get("filed") or "", p["source_url"])
        if p["source_url"] == row["source_url"]: now = rank
        if best is None or rank > best[0]: best = (rank, p)
    return best[1] if best and best[1]["source_url"] != row["source_url"] and best[0][2] and (now is None or best[0][:3] > now[:3]) else None


def link_papers(rows, papers):
    """Every row with its supporting paper. Only the link and its title change, never a figure."""
    from .symbol_changes import canonical_ticker
    by = {}
    for p in papers: by.setdefault(canonical_ticker(p["ticker"]) or p["ticker"], []).append(p)
    out = []
    for r in rows:
        p = supporting_paper(r, by.get(r["ticker"], [])) if float(r.get("dividend_per_share") or 0) > 0 and r.get("source_url") else None
        out.append(dict(r, source_url=p["source_url"], source_title=p["source_title"]) if p else r)
    return out


def plain_note(note):
    """Why there is no payment day, in words a user of the sheet or the app can read. The documents behind it are in dividend_evidence.csv."""
    days = list(dict.fromkeys(re.findall(r"\b20\d\d-\d\d-\d\d\b", note or "")))
    return "official papers give different dates: " + ", ".join(days) if len(days) > 1 else "no official paper found that states it clearly"


def rows_without_payment_day(waiting, published):
    """Feed rows for the entitlements that wait for a payment day. One that is also published with a day is left out: the day is known after all."""
    from .feed_integrity import _clean_company
    have = {_key(r) for r in published}; out = {}
    for e in map(canonical, waiting):
        if not e["qualification_date"] or not float(e["dividend_per_share"] or 0) > 0 or _key(e) in have: continue
        out.setdefault(_key(e), dict(e, company=_clean_company(e) or f"{e['ticker']} Plc", payment_date="", payment_date_status="unconfirmed", payment_note=plain_note(e.get("payment_note")), date_evidence="", confidence=e.get("confidence") or "medium"))
    return sorted(out.values(), key=lambda r: (r["qualification_date"], r["ticker"], r["event_id"]))


def symbols():
    from .symbol_changes import register, symbol_map
    by = {c["old"]: c for c in register()}; out = []
    for old, new in sorted(symbol_map().items()):
        c = by.get(old, {}); out.append(dict(old_symbol=old, current_symbol=new, changed_on=c.get("day", ""), kind=c.get("class", "SYMBOL_CHANGE").lower(), company=c.get("name", ""), evidence=(c.get("papers") or [{}])[0].get("url") or (c.get("papers") or [{}])[0].get("document", "")))
    return out


def write(docs, feed, assembled, state):
    mine = {_key(canonical(e)): e for e in assembled}; out = []
    for r in feed:
        e = mine.get(_key(r), {}); out.append(dict(event_id=r["event_id"], ticker=r["ticker"], qualification_date=r["qualification_date"], ex_dividend_date=e.get("ex_dividend_date", ""), qualification_basis=e.get("qualification_basis", "document"),
                                                  evidence=e.get("evidence", "documents"), exchange_check=state(r), settled=e.get("settled", []), payment_note="" if r.get("payment_date") else e.get("payment_note", ""), documents=e.get("documents", [])))
    _write(docs / "dividend_evidence.csv", EVIDENCE, sorted(out, key=lambda r: r["event_id"])); _write(docs / "symbol_changes.csv", SYMBOLS, symbols())
