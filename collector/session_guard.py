"""
collector/session_guard.py  (Pass 3.7A)

Download time alone must never decide which trading session a set of prices belongs to.

The price source gives no session date. Until now the session was worked out from when we downloaded: a download after 16:30 Lagos on a trading
day was filed as that day's close. On 23-24 Dec 2026 the source page lagged by a session: it served the 22 Dec close all of 23 Dec, then switched
to the 23 Dec close in the middle of the 24 Dec session and stayed there. The download after the 24 Dec close was filed as the 24 Dec close.

The evidence that was available at the time: those prices were already on the page at 13:48 Lagos, two hours before the 24 Dec close, so they could
not have been the 24 Dec close. This module keeps a short memory of every distinct download ("sightings") so the recorder can check that.

Session statuses (price_sessions.csv `status`):
  VERIFIED    the source gave the session date, or independent published figures matched (collector.session_correction)
  INFERRED    worked out from download time and calendar, and passed every check including this one
  DELAYED     published late: filed under the earlier session it belongs to after independent corroboration
  UNRESOLVED  never filed: held in quarantine (docs/price_quarantine.csv) until it can be placed

A quarantined download changes nothing: the last validated session stays the last validated session.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .sessions import LAGOS, hours_on

ROOT = Path(__file__).resolve().parents[1]
SIGHTINGS_JSON = ROOT / "data" / "price_sightings.json"

# Prices that were already on the page this long before a session's close cannot be that session's close.
# The source settles its close for hours afterwards, so a real close differs from a snapshot taken 90 minutes earlier in many tickers.
EARLY_MARGIN = timedelta(minutes=90)
# "The same prices": at least this share of shared tickers equal. 100% for a frozen page; the tiny allowance covers one ticker refined.
SAME_SHARE = 0.995
# Memory: this many distinct downloads, no older than this many days.
KEEP_SIGHTINGS = 60
KEEP_DAYS = 10
# Full price maps are kept only for the newest few (near-identical matching); older ones keep their fingerprint only, so the file stays small.
KEEP_PRICES = 12


def fingerprint(prices: dict) -> str:
    return hashlib.sha256("\n".join(f"{t}={prices[t]}" for t in sorted(prices)).encode()).hexdigest()[:16]


def same_share(a: dict, b: dict) -> float:
    shared = set(a) & set(b)
    if not shared:
        return 0.0
    return sum(1 for t in shared if float(a[t]) == float(b[t])) / len(shared)


def close_cutoff(session: date) -> datetime:
    """UTC moment before which prices cannot be the close of `session`: the close minus EARLY_MARGIN."""
    hrs = hours_on(session)
    return datetime.combine(session, hrs.close, tzinfo=LAGOS).astimezone(timezone.utc) - EARLY_MARGIN


def _fmt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)


def load(path: Path = SIGHTINGS_JSON) -> list:
    if not Path(path).exists():
        return []
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{"fp": r["fp"], "first_seen": _parse(r["first_seen"]), "last_seen": _parse(r["last_seen"]), "prices": r.get("prices", {})} for r in raw.get("sightings", [])]


def save(sightings: list, path: Path = SIGHTINGS_JSON) -> None:
    newest = max((s["last_seen"] for s in sightings), default=None)
    keep = [s for s in sightings if newest is None or s["last_seen"] >= newest - timedelta(days=KEEP_DAYS)]
    keep = sorted(keep, key=lambda s: s["first_seen"])[-KEEP_SIGHTINGS:]
    for i, s_ in enumerate(keep):
        s_["_keep_prices"] = i >= len(keep) - KEEP_PRICES
    out = {"schema": 1, "note": "Every distinct price download the recorder has seen, with when it was first and last seen. Used only to check that a 'close' was not already on the page before the market closed.",
           "sightings": [{"fp": s["fp"], "first_seen": _fmt(s["first_seen"]), "last_seen": _fmt(s["last_seen"]), "prices": s["prices"] if s["_keep_prices"] else {}} for s in keep]}
    text = json.dumps(out, sort_keys=True, separators=(",", ":")) + "\n"
    p = Path(path)
    if p.exists() and p.read_text(encoding="utf-8") == text:
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def record(sightings: list, prices: dict, at: datetime) -> list:
    """Add this download: a repeat of an earlier one only moves its last_seen, a new one is remembered with its first-seen time."""
    fp = fingerprint(prices)
    for s in sightings:
        if s["fp"] == fp:
            s["last_seen"] = max(s["last_seen"], at)
            s["first_seen"] = min(s["first_seen"], at)
            return sightings
    sightings.append({"fp": fp, "first_seen": at, "last_seen": at, "prices": dict(prices)})
    return sightings


def earliest_sighting(sightings: list, prices: dict):
    """Earliest time prices essentially identical to these were seen on the page, or None."""
    times = [s["first_seen"] for s in sightings if s["fp"] == fingerprint(prices) or same_share(prices, s["prices"]) >= SAME_SHARE]
    return min(times) if times else None


def published_before_close(sightings: list, prices: dict, session: date):
    """Return the time these prices were first seen if that was too early for them to be the close of `session`, else None."""
    first = earliest_sighting(sightings, prices)
    if first is not None and first < close_cutoff(session):
        return first
    return None


def lagged_previous_session(sightings: list, history: dict, session: date, cal):
    """
    Evidence that the source page was a whole session behind on the trading day before `session`:
    that day's close was never filed, and the page was still showing the older close after that day's market had closed.
    Returns a short text for the log, or None. A set of prices first seen after this kind of lag cannot be dated by timing alone.
    """
    p = cal.previous_trading_day(session)
    if p.isoformat() in history:
        return None
    older = sorted(d for d in history if d < p.isoformat())
    if not older:
        return None
    base = history[older[-1]]
    closed_at = close_cutoff(p) + EARLY_MARGIN
    base_fp = fingerprint(base)
    for s in sightings:
        if s["last_seen"] < closed_at:
            continue
        if s["fp"] == base_fp or (s.get("prices") and same_share(s["prices"], base) >= SAME_SHARE):
            return f"on {p.isoformat()} the page still showed the {older[-1]} close after the market closed, and {p.isoformat()} was never filed"
    return None


def confidence(status: str) -> str:
    """How far a session's date can be trusted, by status. Documented in audit/2026-12-25-session-confidence.md."""
    return {"VERIFIED": "HIGH (the source states the date)", "CORRECTED": "HIGH (independent published figures)", "DELAYED": "HIGH (independent published figures)",
            "RECOVERED": "MEDIUM (rebuilt from a stored download; timing only)", "INFERRED": "MEDIUM (timing only)", "UNRESOLVED": "NONE (quarantined, not published)"}.get(status, "UNKNOWN")
