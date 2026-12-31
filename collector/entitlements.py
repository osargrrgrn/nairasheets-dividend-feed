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
