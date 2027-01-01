"""Dividend Feed Health Monitor. Read-only: it reads the files the collector already writes, calls no network, no paid service and no AI.

Usage: python -m collector.feed_health [--out docs/feed_health.md] [--csv docs/feed_health_items.csv] [--holdings tickers.txt] [--state data/feed_health_state.json] [--now ISO]

It covers every NGX security the collector sees, whether or not anyone holds it. Per run it reports:
  counts of discovered documents by outcome, published events, pending records, review queue, rejected potential dividends, processing failures,
  conflicting amounts (different amounts for one security within 45 days), items unresolved for more than 24 and 48 hours (from the first time this monitor saw them),
  and, for the securities listed in --holdings, every pending or quarantined dividend. Each item carries its source link and a reason.
First-seen times live in the state file, so ages are exact once the monitor has run for a day. Without --state nothing is written except the report."""
import argparse, csv, json, re
from datetime import datetime, timezone
from pathlib import Path
from .series_gate import collisions

ROOT = Path(__file__).resolve().parents[1]
DIVIDEND_TITLE = re.compile(r"dividend|distribution|agm|annual general|resolution|board meeting|outcome|corporate action|closure|qualif|scrip|annual report|financial statement", re.I)
REJECTED = {"not_dividend", "statement_noise", "non_actionable_noise"}

def rows(name):
    p = ROOT / "docs" / name
    return list(csv.DictReader(open(p, encoding="utf-8-sig"))) if p.exists() else []

def doc_no(u):
    m = re.search(r"/(\d+)_", u or ""); return int(m.group(1)) if m else 0

def why_pending(r):
    why = []
    if not r.get("qualification_date"): why.append("no qualification date")
    if not r.get("payment_date"): why.append("no payment date")
    if r.get("unverified"): why.append("unverified: " + r["unverified"])
    if (r.get("confidence") or "") != "high": why.append(f"confidence {r.get('confidence')}")
    return "; ".join(why) or "waiting for corroboration"

def build(now, state, holdings=None):
    st = json.load(open(ROOT / "collector_state.json"))["processed"] if (ROOT / "collector_state.json").exists() else {}
    arch = {x["url"]: x.get("title", "") for x in json.load(open(ROOT / "disclosure_archive.json"))} if (ROOT / "disclosure_archive.json").exists() else {}
    pub, pend = rows("dividends.csv"), rows("pending_dividends.csv")
    review = json.load(open(ROOT / "review_queue.json")) if (ROOT / "review_queue.json").exists() else []
    items = []
    def add(kind, key, ticker, amount, url, reason):
        fs = state.setdefault("first_seen", {}).setdefault(f"{kind}|{key}", now.isoformat())
        age = (now - datetime.fromisoformat(fs)).total_seconds() / 3600
        items.append({"kind": kind, "ticker": ticker, "amount": amount, "age_hours": round(age, 1), "reason": reason, "source": url})
    for r in pend: add("pending", r["event_id"], r["ticker"], r["dividend_per_share"], r["source_url"], why_pending(r))
    for r in review:
        p = r.get("parsed", {}); add("review_queue", r["url"], p.get("ticker", ""), p.get("dividend_per_share", ""), r["url"], "; ".join(r.get("reason_codes", [])) or "needs review")
    for u, s in st.items():
        t = arch.get(u, "")
        if s == "error": add("processing_failure", u, "", "", u, "document could not be processed")
        elif s in REJECTED and DIVIDEND_TITLE.search(t) and doc_no(u) >= (max((doc_no(x) for x in st), default=0) - 1000):
            add("rejected_possible_dividend", u, "", "", u, f"set aside as {s}; title looks dividend-related: {t[:90]}")
    pairs = collisions(pub)
    for tk, a, b in pairs: add("conflicting_amounts", a["event_id"] + b["event_id"], tk, f"{a['dividend_per_share']} vs {b['dividend_per_share']}", a["source_url"], f"two amounts within 45 days; other source {b['source_url']}")
    counts = {"discovered_documents": len(st), "published_events": len(pub), "pending_records": len(pend), "review_queue": len(review),
              **{f"outcome_{k}": sum(1 for v in st.values() if v == k) for k in sorted(set(st.values()))}}
    return items, counts

def render(items, counts, now, holdings):
    L = [f"# Dividend Feed Health, {now:%d %b %Y %H:%M} UTC", "", "## Counts", ""]
    L += [f"- {k.replace('_', ' ').title()}: {v}" for k, v in counts.items()]
    for label, h in (("Older Than 24 Hours", 24), ("Older Than 48 Hours", 48)):
        old = [i for i in items if i["age_hours"] >= h and i["kind"] in ("pending", "review_queue", "conflicting_amounts", "processing_failure")]
        L += ["", f"## Unresolved {label} ({len(old)})", ""] + [f"- {i['ticker'] or '?'} {i['amount']}: {i['reason']} [{i['kind']}] <{i['source']}>" for i in old[:60]]
    for kind in ("conflicting_amounts", "processing_failure", "rejected_possible_dividend"):
        sel = [i for i in items if i["kind"] == kind]
        L += ["", f"## {kind.replace('_', ' ').title()} ({len(sel)})", ""] + [f"- {i['ticker'] or '?'} {i['amount']}: {i['reason']} <{i['source']}>" for i in sel[:60]]
    if holdings:
        mine = [i for i in items if i["ticker"] in holdings and i["kind"] in ("pending", "review_queue")]
        L += ["", f"## Pending Or Quarantined For Your Holdings ({len(mine)})", ""] + [f"- {i['ticker']} {i['amount']}: {i['reason']} <{i['source']}>" for i in mine]
    return "\n".join(L) + "\n"

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--out"); ap.add_argument("--csv"); ap.add_argument("--holdings"); ap.add_argument("--state"); ap.add_argument("--now")
    a = ap.parse_args()
    now = datetime.fromisoformat(a.now) if a.now else datetime.now(timezone.utc)
    state = json.load(open(a.state)) if a.state and Path(a.state).exists() else {}
    holdings = {l.strip().upper() for l in open(a.holdings)} if a.holdings else None
    items, counts = build(now, state, holdings)
    md = render(items, counts, now, holdings)
    if a.out: Path(a.out).write_text(md, encoding="utf-8")
    else: print(md)
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["kind", "ticker", "amount", "age_hours", "reason", "source"]); w.writeheader(); w.writerows(items)
    if a.state: Path(a.state).write_text(json.dumps(state, indent=1), encoding="utf-8")
