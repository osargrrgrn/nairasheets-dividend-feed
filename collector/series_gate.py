"""Run the identity registry inside the collector, on every run.

enforce(rows) records every published row in the registry (docs/dividend_series.csv), keeps ONE active revision per series (the newest filing)
and lists genuinely ambiguous pairs in docs/dividend_collisions.csv for review. Nothing is guessed: a different amount close in time is never
treated as a revision unless the filing says so.
"""
import csv, re
from pathlib import Path
from .identity import Registry, canonical, WINDOW_DAYS, _d, _same_amount
from .apply_corrections import DEFAULT_RENAMES

def _doc_no(r):
    m = re.search(r"/(\d{3,6})_", r.get("source_url") or "")
    return int(m.group(1)) if m else 0

def _order(r):
    return (r.get("announcement_date") or "", _doc_no(r), r.get("qualification_date") or "")

def collisions(rows, renames=None):
    """Pairs of rows for one instrument that are within WINDOW_DAYS but differ in amount."""
    out = []
    by = {}
    for r in rows: by.setdefault(canonical(r["ticker"], renames), []).append(r)
    for tk, rs in by.items():
        for i, a in enumerate(rs):
            for b in rs[i + 1:]:
                da, db = _d(a.get("payment_date", "")), _d(b.get("payment_date", ""))
                if da and db and abs((da - db).days) <= WINDOW_DAYS and not _same_amount(a["dividend_per_share"], b["dividend_per_share"]):
                    out.append((tk, a, b))
    return out

def enforce(rows, registry_path, today="", renames=None, collisions_path=None, superseded_path=None):
    renames = {**DEFAULT_RENAMES, **(renames or {})}
    reg = Registry.load(registry_path, renames)
    ordered = sorted(rows, key=_order)
    sid_of = {}
    for r in ordered:
        sid, _ = reg.record(r, today=today)
        sid_of[r["event_id"]] = sid
    newest = {}
    for r in ordered: newest[sid_of[r["event_id"]]] = r["event_id"]      # later filing wins
    kept = [r for r in rows if newest[sid_of[r["event_id"]]] == r["event_id"]]
    dropped = [dict(r, series_id=sid_of[r["event_id"]], kept_event=newest[sid_of[r["event_id"]]]) for r in rows if r not in kept]
    reg.save(registry_path)
    pairs = collisions(kept, renames)
    if superseded_path:
        Path(superseded_path).parent.mkdir(parents=True, exist_ok=True)
        with open(superseded_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["series_id", "ticker", "removed_event", "removed_amount", "removed_payment", "kept_event", "why"])
            for r in dropped:
                w.writerow([r["series_id"], r["ticker"], r["event_id"], r["dividend_per_share"], r["payment_date"], r["kept_event"], "same dividend, newer filing kept (revised date or duplicate)"])
    if collisions_path:
        Path(collisions_path).parent.mkdir(parents=True, exist_ok=True)
        with open(collisions_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["ticker", "event_a", "amount_a", "payment_a", "event_b", "amount_b", "payment_b", "note"])
            for tk, a, b in pairs:
                w.writerow([tk, a["event_id"], a["dividend_per_share"], a["payment_date"], b["event_id"], b["dividend_per_share"], b["payment_date"],
                            "different amounts within %d days: separate dividends or a conflict; a person must decide" % WINDOW_DAYS])
    return kept, dropped, pairs
