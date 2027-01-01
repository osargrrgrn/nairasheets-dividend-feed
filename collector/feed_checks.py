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


def disputed(published, readings):
    """Published rows that another official filing contradicts. `readings` is every document read on its own, so nothing here depends on the order the
    pipeline worked in. Same issuer, currency and amount; one date agrees and the other differs by 1 to 92 days. Also: a row still marked proposed
    although a document reports shareholder approval of those terms. Read-only: it lists, it never changes a row."""
    from .reconcile import is_shareholder_approval
    out, by = [], defaultdict(list)
    for r in readings:
        by[((r.get("ticker") or "").upper(), (r.get("currency") or "").upper())].append(r)
    for p in published:
        pq, pp = _d(p.get("qualification_date")), _d(p.get("payment_date"))
        for r in by[((p.get("ticker") or "").upper(), (p.get("currency") or "").upper())]:
            if abs(float(r.get("dividend_per_share") or 0) - float(p.get("dividend_per_share") or 0)) > 1e-6: continue
            rq, rp = _d(r.get("qualification_date")), _d(r.get("payment_date"))
            name = (r.get("source_url") or "").split("/")[-1][:70]
            if pq and pp and rq and rp:
                if pp == rp and 0 < abs((pq - rq).days) <= 92: out.append(("disputed_qualification_date", p, str(rq), name))
                if pq == rq and 0 < abs((pp - rp).days) <= 92: out.append(("disputed_payment_date", p, str(rp), name))
            elif pq and rq and not rp and 0 < abs((pq - rq).days) <= 21: out.append(("disputed_qualification_date", p, str(rq), name))
            if (p.get("status") or "").lower() == "proposed" and is_shareholder_approval(r) and rq and rq == pq: out.append(("approved_but_marked_proposed", p, str(rq), name))
    return out
