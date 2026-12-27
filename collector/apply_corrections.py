"""Apply data/dividend_corrections.csv to a dividends CSV, keep revision history, and write a before-and-after report.
Usage: python3 -m collector.apply_corrections <in dividends.csv> <corrections.csv> <out dividends.csv> <series registry.csv> <report.csv>
Actions: reassign (new ticker), amend (non-empty fields replace), remove, supersede (remove, replaced by a later announcement), flag (no change).
event_id is a content hash, so a corrected event gets a new event_id; its series_id stays the same."""
import csv, json, sys, os
from .parse import make_event_id
from .identity import Registry

DEFAULT_RENAMES = {"WAPCO": "HBMNG"}

def _renames():
    p = os.path.join(os.path.dirname(__file__), "..", "data", "ticker_renames.json")
    try:
        d = json.load(open(p)); return d.get("renames", d) if isinstance(d, dict) else {}
    except Exception: return dict(DEFAULT_RENAMES)

def apply(rows, corrections, today="2026-12-27"):
    reg = Registry(renames={**DEFAULT_RENAMES, **{k: v for k, v in _renames().items() if isinstance(v, str)}})
    for r in sorted(rows, key=lambda r: (r["payment_date"], r["ticker"])): reg.record(r, today, "seeded from the feed")
    by_id = {r["event_id"]: dict(r) for r in rows}
    company = {}
    for r in rows: company.setdefault(r["ticker"], r["company"])
    changes = []
    for c in corrections:
        old = c["old_event_id"]; a = c["action"]
        if a == "flag":
            changes.append({"action": "flag", "old_event_id": old, "new_event_id": old, "ticker": by_id[old]["ticker"], "before": "", "after": "", "evidence": c["evidence"], "note": c["note"]}); continue
        if old not in by_id: raise SystemExit(f"unknown event {old}")
        r = by_id.pop(old); sid = reg.series_for_event(old)
        before = f"{r['ticker']} {r['dividend_per_share']} {r['dividend_type']} {r['status']} pay {r['payment_date']}"
        if a in ("remove", "supersede"):
            reg.withdraw(old, c["note"]); after = "removed"; new = ""
        else:
            if a == "reassign":
                r["ticker"] = c["new_ticker"]; r["company"] = company.get(c["new_ticker"], r["company"])
            for k in ("dividend_per_share", "dividend_type", "status", "payment_date", "qualification_date", "confidence", "source_url", "source_title"):
                if c.get(k): r[k] = c[k]
            if c.get("evidence"): r["last_verified"] = today
            r["event_id"] = make_event_id(r["ticker"], r["company"], r["qualification_date"], r["payment_date"], float(r["dividend_per_share"]), r["dividend_type"])
            assert r["event_id"] not in by_id, "collides with an existing event"
            by_id[r["event_id"]] = r
            reg.record(r, today, c["note"], series_id=sid)
            new = r["event_id"]; after = f"{r['ticker']} {r['dividend_per_share']} {r['dividend_type']} {r['status']} pay {r['payment_date']}"
        changes.append({"action": a, "old_event_id": old, "new_event_id": new, "ticker": r["ticker"], "before": before, "after": after, "evidence": c["evidence"], "note": c["note"]})
    out = sorted(by_id.values(), key=lambda r: (r["payment_date"], r["ticker"], r["event_id"]))
    return out, reg, changes

if __name__ == "__main__":
    src, corr, out, regp, rep = sys.argv[1:6]
    raw = open(src, encoding="utf-8-sig").read()
    rows = list(csv.DictReader(raw.splitlines()))
    fields = list(rows[0].keys())
    new, reg, changes = apply(rows, list(csv.DictReader(open(corr))))
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(new)
    reg.save(regp)
    with open(rep, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(changes[0].keys())); w.writeheader(); w.writerows(changes)
    print(len(rows), "->", len(new), "events;", len(changes), "changes;", len({r['series_id'] for r in reg.rows}), "series")
