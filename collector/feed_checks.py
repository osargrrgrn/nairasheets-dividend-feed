"""Event-level checks on a feed (read-only). Each check returns (code, event_id, detail) lines for a person to read."""
from collections import defaultdict
from datetime import date


def _d(v):
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        return None


def check(rows):
    out = []
    by = defaultdict(list)
    for r in rows:
        by[(r["ticker"], r["qualification_date"], r["payment_date"])].append(r)
    for k, g in by.items():
        if len(g) > 1:
            amts = {r["dividend_per_share"] for r in g}
            out.append(("same_dates_" + ("same_amount_duplicate" if len(amts) == 1 else "different_amounts"), g[0]["event_id"],
                        f"{k[0]} {k[1]}/{k[2]} amounts {sorted(amts)}: one credit counted {len(g)} times, or two dividends that need separate periods"))
    by_pay = defaultdict(list)
    for r in rows:
        by_pay[(r["ticker"], r["dividend_per_share"], r["dividend_type"])].append(r)
    for k, g in by_pay.items():
        if len(g) > 1:
            for a in g:
                for b in g:
                    if a is not b and a["event_id"] < b["event_id"]:
                        da, db = _d(a["payment_date"]), _d(b["payment_date"])
                        if da and db and abs((da - db).days) <= 120:
                            out.append(("same_amount_and_type_within_120_days", a["event_id"], f"{k[0]} {k[1]} {k[2]} pays {a['payment_date']} and {b['payment_date']}"))
    src = defaultdict(list)
    for r in rows:
        src[r["source_url"]].append(r)
    for u, g in src.items():
        if len(g) > 1:
            out.append(("one_source_feeds_several_events", g[0]["event_id"], f"{u.split('/')[-1][:60]} -> {len(g)} events {[r['dividend_per_share'] for r in g]}"))
    for r in rows:
        q, p = _d(r["qualification_date"]), _d(r["payment_date"])
        if q and p and p < q:
            out.append(("payment_before_qualification", r["event_id"], f"{r['ticker']} {r['qualification_date']} -> {r['payment_date']}"))
        if r["currency"] != "NGN":
            out.append(("non_ngn_currency", r["event_id"], f"{r['ticker']} {r['dividend_per_share']} {r['currency']}"))
        if r["currency"] == "NGN" and r["ticker"] in {"AIRTELAFRI"} :
            out.append(("foreign_issuer_amount_labelled_ngn", r["event_id"], f"{r['ticker']} {r['dividend_per_share']} NGN: Airtel Africa pays in US cents"))
        title = (r.get("source_title") or "").lower()
        if r["status"] != "received" and title and not any(w in title for w in ("dividend", "distribution", "corporate action", "agm", "annual general", "resolutions", "financial", "interim", "final", "notice", "announcement", "report")):
            out.append(("source_title_not_about_dividends", r["event_id"], f"{r['ticker']} {title[:80]}"))
    return out
