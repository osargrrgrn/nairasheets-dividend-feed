"""Two files beside the published feed. Neither changes it, so an app that knows nothing about them works exactly as before.

    docs/dividends_payment_unconfirmed.csv   amount and register day are official, the payment day is not. An app may show the entitlement with "payment date unconfirmed".
                                             It must not show a payment day, count the money as paid, or schedule it.
    docs/dividend_evidence.csv               for each published dividend: the ex-dividend day, what each date rests on, and what the exchange's list says about it
"""
import csv

WAITING = ("event_id", "ticker", "company", "dividend_per_share", "currency", "dividend_type", "qualification_date", "ex_dividend_date", "status", "qualification_basis", "payment_note", "evidence",
           "exchange_check", "source_url", "source_title")
EVIDENCE = ("event_id", "ticker", "qualification_date", "ex_dividend_date", "qualification_basis", "evidence", "exchange_check", "settled", "documents")


def _write(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); w.writeheader()
        for r in rows: w.writerow({k: "; ".join(map(str, r[k])) if isinstance(r.get(k), (list, tuple)) else r.get(k, "") for k in fields})


def canonical(row):
    from .symbol_changes import canonical_ticker
    return dict(row, ticker=canonical_ticker(row["ticker"]) or row["ticker"])


def write(docs, published, assembled, waiting, state):
    key = lambda r: (r["ticker"], round(float(r["dividend_per_share"]), 6), r["qualification_date"])
    mine = {key(canonical(e)): e for e in assembled}
    out = []
    for r in published:
        e = mine.get(key(r), {}); out.append(dict(event_id=r["event_id"], ticker=r["ticker"], qualification_date=r["qualification_date"], ex_dividend_date=e.get("ex_dividend_date", ""), qualification_basis=e.get("qualification_basis", "document"),
                                                  evidence=e.get("evidence", "documents"), exchange_check=state(r), settled=e.get("settled", []), documents=e.get("documents", [])))
    _write(docs / "dividend_evidence.csv", EVIDENCE, sorted(out, key=lambda r: r["event_id"]))
    have = {key(r) for r in published}
    rows = [canonical(e) for e in waiting]; rows = [r for r in rows if key(r) not in have]
    _write(docs / "dividends_payment_unconfirmed.csv", WAITING, sorted(rows, key=lambda r: (r["qualification_date"], r["ticker"], r["event_id"])))
