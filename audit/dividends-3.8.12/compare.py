"""Live feed against the draft feed, one line per dividend: python3 audit/dividends-3.8.12/compare.py live.csv draft.csv symbol_changes.csv out.csv
A dividend is the same one when the company (by its current symbol) and the register day agree, or the amount and a payment or register day do. Both symbols are shown."""
import csv, sys
from collections import Counter
R = lambda p: list(csv.DictReader(open(p, encoding="utf-8-sig")))
live, draft, now = R(sys.argv[1]), R(sys.argv[2]), {}
for r in R(sys.argv[3]): now[r["old_symbol"]] = r["current_symbol"]
def cur(t):
    seen = set()
    while t in now and t not in seen: seen.add(t); t = now[t]
    return t
A = lambda r: float(r["dividend_per_share"]); left = list(draft); out = []; pairs = {}
def take(test):
    for i, l in enumerate(live):
        if i in pairs: continue
        m = next((d for d in left if d["ticker"] == cur(l["ticker"]) and test(l, d)), None)
        if m: pairs[i] = m; left.remove(m)
same = lambda l, d: abs(A(l) - A(d)) < 1e-9 and l["currency"] == d["currency"]
near = lambda a, b, n: bool(a and b) and abs((__import__("datetime").date.fromisoformat(a) - __import__("datetime").date.fromisoformat(b)).days) <= n
take(lambda l, d: same(l, d) and l["qualification_date"] == d["qualification_date"]); take(lambda l, d: same(l, d) and near(l["payment_date"], d["payment_date"], 0)); take(lambda l, d: same(l, d) and near(l["qualification_date"], d["qualification_date"], 45))
take(lambda l, d: l["qualification_date"] == d["qualification_date"]); take(lambda l, d: near(l["payment_date"], d["payment_date"], 0)); take(lambda l, d: near(l["qualification_date"], d["qualification_date"], 20))
def row(l, d):
    ch = []
    if l and d:
        if l["ticker"] != d["ticker"]: ch.append("symbol")
        if l["currency"] != d["currency"]: ch.append("currency")
        if abs(A(l) - A(d)) > 1e-9: ch.append("amount")
        if l["qualification_date"] != d["qualification_date"]: ch.append("qualification date")
        if not d["payment_date"]: ch.append("payment date now unconfirmed")
        elif l["payment_date"] != d["payment_date"]: ch.append("payment date")
        what = "Changed: " + ", ".join(ch) if ch else "Same"
    else: what = "Added" if d and d["payment_date"] else "Added, payment date unconfirmed" if d else "Removed"
    g = lambda r, k: r[k] if r else ""
    return [what, g(l, "ticker"), g(d, "ticker"), g(l, "dividend_per_share"), g(d, "dividend_per_share"), g(l, "currency"), g(d, "currency"), g(l, "qualification_date"), g(d, "qualification_date"), g(l, "payment_date"), g(d, "payment_date") or (g(d, "payment_note") and "Not confirmed"), g(d, "payment_note"), g(d, "source_url") or g(l, "source_url")]
out = [row(l, pairs.get(i)) for i, l in enumerate(live)] + [row(None, d) for d in left]; out.sort(key=lambda r: (r[2] or r[1], r[8] or r[7]))
with open(sys.argv[4], "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f); w.writerow("Result,Live Symbol,Draft Symbol,Live Amount,Draft Amount,Live Currency,Draft Currency,Live Qualification Date,Draft Qualification Date,Live Payment Date,Draft Payment Date,Why Not Confirmed,Official Paper".split(",")); w.writerows(out)
print(len(live), len(draft), Counter(r[0] for r in out).most_common())
