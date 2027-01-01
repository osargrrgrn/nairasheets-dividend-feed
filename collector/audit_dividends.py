"""Read-only audit of docs/dividends.csv for the extraction and mapping defects found in Pass 3.8.3.
Usage: python3 -m collector.audit_dividends [docs/dividends.csv] [out.csv]
Each finding names the check, the event(s) and why it is suspicious. A finding is a lead for a person to verify against the original notice,
never an automatic correction."""
import csv, re, sys, collections
from datetime import date

FUND = re.compile(r"\b(ETF|FUND|REIT|UNIT TRUST|ASSET MANAGEMENT)\b", re.I)
FUND_TICKER = re.compile(r"(ETF|REIT|FUND|NIDF|SFSREIT|UPDCREIT)", re.I)

def _d(s):
    try: return date.fromisoformat(s)
    except Exception: return None

def audit(rows):
    out = []
    def add(check, r, why, others=()):
        out.append({"check": check, "event_id": r["event_id"], "ticker": r["ticker"], "payment_date": r["payment_date"], "per_share": r["dividend_per_share"],
                    "status": r["status"], "related": ";".join(o["event_id"] for o in others), "why": why})
    by_t = collections.defaultdict(list)
    for r in rows: by_t[r["ticker"]].append(r)
    for r in rows:
        title = r.get("source_title", "")
        if FUND.search(title) and not FUND_TICKER.search(r["ticker"]):
            add("fund_notice_on_operating_company", r, f"source title names a fund or ETF but the ticker is {r['ticker']}: {title[:90]}")
        if r["currency"] == "NGN" and 0 < float(r["dividend_per_share"] or 0) < 0.05 and r["ticker"] in ("AIRTELAFRI", "ETI"):
            add("currency_label_conflict", r, "dollar-sized amount labelled NGN")
        q, p = _d(r["qualification_date"]), _d(r["payment_date"])
        if q and p and (p - q).days > 120: add("long_qualification_to_payment_gap", r, f"{(p - q).days} days between qualification and payment")
        if q and p and p < q: add("payment_before_qualification", r, "payment date is before the qualification date")
        t = title.upper()
        if "INTERIM" in t and r["dividend_type"] == "final": add("type_conflicts_with_title", r, "title says interim, type says final")
        if "FINAL" in t and r["dividend_type"] == "interim": add("type_conflicts_with_title", r, "title says final, type says interim")
        from types import SimpleNamespace
        from .reconcile import document_date
        dd = document_date(SimpleNamespace(announcement_date="", source_title=title))
        if dd and p and ((p - dd).days < -150 or (p - dd).days > 400 or (q and (q - dd).days < -150)):
            add("source_period_mismatch", r, f"source titled {title[-18:]} (about {dd:%b %Y}) but payment is {r['payment_date']}: the notice may belong to another financial year")
        a = float(r["dividend_per_share"] or 0)
        if a >= 100 or (0 < a < 0.005): add("implausible_amount", r, f"amount {a}")
    for t, rs in by_t.items():
        rs = sorted(rs, key=lambda x: x["payment_date"])
        for i, a in enumerate(rs):
            for b in rs[i + 1:]:
                pa, pb = _d(a["payment_date"]), _d(b["payment_date"])
                if not pa or not pb or (pb - pa).days > 45: continue
                x, y = float(a["dividend_per_share"] or 0), float(b["dividend_per_share"] or 0)
                if x and y and abs(x - y) < 1e-9:
                    if a["payment_date"] != b["payment_date"] or a["dividend_type"] != b["dividend_type"] or a["event_id"] != b["event_id"]:
                        add("same_amount_nearby_dates", b, f"same amount as {a['event_id']} within {(pb - pa).days} days (a revised date can leave the old row behind)", [a])
                elif x and y and (abs(x * 2 - y) < 1e-9 or abs(y * 2 - x) < 1e-9):
                    add("half_or_double_of_neighbour", b, f"{y} against {x} within {(pb - pa).days} days (possible nominal-value halving or doubling)", [a])
                else:
                    add("different_amounts_nearby_dates", b, f"{y} against {x} within {(pb - pa).days} days (revision, a second distribution or an error)", [a])
    return out

if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "docs/dividends.csv"
    rows = list(csv.DictReader(open(src, encoding="utf-8-sig")))
    res = audit(rows)
    cnt = collections.Counter(x["check"] for x in res)
    print(len(rows), "rows;", dict(cnt))
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(res[0].keys())); w.writeheader(); w.writerows(res)
