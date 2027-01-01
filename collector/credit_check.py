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
    return {"ticker": r["ticker"], "currency": (r.get("currency") or "").upper(), "currency_known": bool(r.get("currency")), "dividend_per_share": r.get("dividend_per_share", r.get("amount")),
            "qualification_date": r.get("qualification_date", r.get("qual")), "payment_date": r.get("payment_date", r.get("pay"))}


def check(reference, feed):
    reference = [_norm(r) for r in reference]
    ref = [(r["ticker"], _f(r["dividend_per_share"]), r["qualification_date"], r["payment_date"], r["currency"], r["currency_known"]) for r in reference]
    ref_set = {(t, round(a or 0, 6), q, p) for t, a, q, p, _c, _k in ref}
    # How many times each (ticker, amount, dates) is listed in the reference itself: PRESCO's two 2025 interims are different amounts, so
    # each is listed once. A feed row beyond the listed multiplicity is an identical duplicate.
    listed = {}
    for t, a, q, p, _c, _k in ref:
        listed[(t, round(a or 0, 6), q, p)] = listed.get((t, round(a or 0, 6), q, p), 0) + 1
    out = []
    for t, a, q, p, cur, cur_known in ref:
        same = [r for r in feed if r.get("ticker") == t and (r.get("qualification_date") == q or r.get("payment_date") == p)]
        exact = [r for r in same if _f(r["dividend_per_share"]) is not None and abs(_f(r["dividend_per_share"]) - a) < 1e-6 and r.get("qualification_date") == q and r.get("payment_date") == p]
        # The benchmark states no currency; its issuers are Nigerian and paid in naira. A row in another currency is not an exact match.
        want = cur or "NGN"
        right_currency = [r for r in exact if (r.get("currency") or "NGN").upper() == want]
        extra = [r for r in same if (t, round(_f(r["dividend_per_share"]) or 0, 6), r.get("qualification_date"), r.get("payment_date")) not in ref_set]
        copies = len(right_currency)
        out.append({"ticker": t, "amount": a, "qualification": q, "payment": p, "exact": bool(right_currency), "wrong_currency_only": bool(exact) and not right_currency,
                    "copies": copies, "duplicate_copies": max(0, copies - listed[(t, round(a or 0, 6), q, p)]), "currency_verified": cur_known,
                    "extra": [(r["dividend_per_share"], r.get("dividend_type", ""), r.get("source_url", "").split("/")[-1][:50]) for r in extra]})
    return out


def summary(results):
    n = len(results)
    exact = sum(1 for r in results if r["exact"])
    clean = sum(1 for r in results if r["exact"] and not r["extra"] and not r["duplicate_copies"])
    return {"reference": n, "exact": exact, "conflict_free": clean, "exact_with_extra_rows": sum(1 for r in results if r["exact"] and r["extra"]),
            "identical_duplicates": sum(1 for r in results if r["duplicate_copies"]), "wrong_currency_only": sum(1 for r in results if r["wrong_currency_only"]),
            "reference_currency_unverified": sum(1 for r in results if not r["currency_verified"])}


def load(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))
