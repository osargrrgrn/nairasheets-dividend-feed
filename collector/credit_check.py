"""Independent credit check: could the feed make a holder receive a dividend twice, or the wrong dividend?

For every reference event (ticker, amount, qualification, payment) the feed is searched for OTHER rows of the same ticker on the same
qualification date or the same payment date. Those rows are suspicious unless the reference list itself holds them too (for example
PRESCO's two 2025 interims). Reports exact coverage and conflict-free coverage separately. Uses no document text."""
import csv
from pathlib import Path


def _f(x):
    try:
        return float(x)
    except Exception:
        return None


def _norm(r):
    """The benchmark file uses amount/qual/pay; the feed uses the long names."""
    return {"ticker": r["ticker"], "dividend_per_share": r.get("dividend_per_share", r.get("amount")),
            "qualification_date": r.get("qualification_date", r.get("qual")), "payment_date": r.get("payment_date", r.get("pay"))}


def check(reference, feed):
    reference = [_norm(r) for r in reference]
    ref = [(r["ticker"], _f(r["dividend_per_share"]), r["qualification_date"], r["payment_date"]) for r in reference]
    ref_set = {(t, round(a or 0, 6), q, p) for t, a, q, p in ref}
    out = []
    for t, a, q, p in ref:
        same = [r for r in feed if r.get("ticker") == t and (r.get("qualification_date") == q or r.get("payment_date") == p)]
        exact = [r for r in same if _f(r["dividend_per_share"]) is not None and abs(_f(r["dividend_per_share"]) - a) < 1e-6 and r.get("qualification_date") == q and r.get("payment_date") == p]
        extra = [r for r in same if (t, round(_f(r["dividend_per_share"]) or 0, 6), r.get("qualification_date"), r.get("payment_date")) not in ref_set]
        out.append({"ticker": t, "amount": a, "qualification": q, "payment": p, "exact": bool(exact), "extra": [(r["dividend_per_share"], r.get("dividend_type", ""), r.get("source_url", "").split("/")[-1][:50]) for r in extra]})
    return out


def summary(results):
    n = len(results)
    exact = sum(1 for r in results if r["exact"])
    clean = sum(1 for r in results if r["exact"] and not r["extra"])
    return {"reference": n, "exact": exact, "conflict_free": clean, "exact_with_extra_rows": exact - clean}


def load(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))
