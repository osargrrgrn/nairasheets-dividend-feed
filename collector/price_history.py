"""
collector/price_history.py — Patch 58 (session-date correction)

Records one closing price per ticker per NGX trading SESSION.

docs/prices.csv holds only "now". Each close is filed under the trading
session it belongs to, worked out from the download time and the NGX trading
calendar (collector/sessions.py), never from the calendar date of the
download. A Tuesday 02:00 download is Monday's close and is filed as Monday.

Rules (a wrong close is worse than a missing one):

  * A download made during trading hours is intraday, not a close: not filed.
  * A session is filed once. Running again with the same prices does nothing.
    Different prices for a session that is already filed are NOT written over
    it: the conflict is logged to docs/price_flags.csv and needs an explicit
    correction (python -m collector.price_history --correct YYYY-MM-DD).
  * Prices that are essentially identical to the previous session on a
    trading day (stale upstream data) are not filed; this is logged. Real
    sessions leave 50-75% of tickers unchanged, so near-total sameness is a
    data fault. An unchanged price from a genuinely new session is filed.

Files (existing columns are unchanged, so the Google Sheet keeps working):

  docs/price_history.csv    date,ticker,close
  docs/price_sparkline.csv  ticker,c1..cN
  docs/price_sessions.csv   one row per filed session: how it was identified
  docs/price_flags.csv      log of conflicts and rejected post-close downloads

Usage:
    python -u -m collector.price_history
    python -u -m collector.price_history --correct 2026-11-23   # replace a filed session with the current prices.csv, logged
"""

from __future__ import annotations

import csv
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from .sessions import Calendar, assign_session, parse_stamp


ROOT = Path(__file__).resolve().parents[1]
PRICES_CSV = ROOT / "docs" / "prices.csv"
HISTORY_CSV = ROOT / "docs" / "price_history.csv"
SPARK_CSV = ROOT / "docs" / "price_sparkline.csv"
SESSIONS_CSV = ROOT / "docs" / "price_sessions.csv"
FLAGS_CSV = ROOT / "docs" / "price_flags.csv"

# How much archive to keep. ~250 trading days a year.
KEEP_DAYS = 400

# How many closes each sparkline row carries, oldest first.
SPARK_DAYS = 90

# Below this many tickers the file is assumed broken and nothing is recorded.
MIN_TICKERS = 50

# The source settles its closing prices some hours after 14:30 (a first download at 16:18 Lagos differed from the final
# one in up to 23% of tickers). Later downloads in the same window (until the next open) therefore refine the session,
# as long as they are newer and do not rewrite more than this share of tickers. After the next open nothing is
# assigned to the session any more, so it is frozen.
REFINE_MAX_CHANGED = 0.40

# A trading-day download this similar to the previous session is treated as stale upstream data.
STALE_RATIO = 0.995

SESSION_COLUMNS = ["session", "status", "downloaded_at_utc", "basis", "tickers", "changed_vs_previous", "note"]
FLAG_COLUMNS = ["logged_at_utc", "session", "kind", "detail"]


def _read_prices():
    """Return (downloaded_at, {ticker: 'price string'}) from docs/prices.csv."""
    if not PRICES_CSV.exists():
        return None, {}
    prices = {}
    stamp = None
    with PRICES_CSV.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            ticker = (row.get("ticker") or "").strip().upper()
            raw = (row.get("price") or "").strip()
            if not ticker or not raw:
                continue
            try:
                value = float(raw.replace(",", ""))
            except ValueError:
                continue
            if value <= 0:
                continue
            prices[ticker] = f"{value:.2f}"
            if stamp is None:
                stamp = parse_stamp(row.get("updated_at") or "")
    return stamp, prices


def _read_history():
    """Return {date: {ticker: 'close'}} from the archive."""
    history = {}
    if not HISTORY_CSV.exists():
        return history

    with HISTORY_CSV.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            day = (row.get("date") or "").strip()
            ticker = (row.get("ticker") or "").strip().upper()
            close = (row.get("close") or "").strip()
            if not day or not ticker or not close:
                continue
            history.setdefault(day, {})[ticker] = close

    return history


def _write_history(history):
    HISTORY_CSV.parent.mkdir(parents=True, exist_ok=True)
    days = sorted(history)[-KEEP_DAYS:]

    with HISTORY_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["date", "ticker", "close"])
        for day in days:
            for ticker in sorted(history[day]):
                writer.writerow([day, ticker, history[day][ticker]])

    return len(days)


def _write_sparkline(history):
    """
    Pivot the archive so each ticker is one row of closes, oldest first.

    A ticker with no trade on a given day carries its previous close forward,
    which is what a price line should do. Days before a ticker's first close
    are left blank so the sparkline starts where the data does.
    """
    days = sorted(history)[-SPARK_DAYS:]
    if not days:
        return 0, 0

    tickers = sorted({t for day in days for t in history[day]})

    SPARK_CSV.parent.mkdir(parents=True, exist_ok=True)
    with SPARK_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["ticker"] + days)
        for ticker in tickers:
            row = [ticker]
            last = ""
            for day in days:
                close = history[day].get(ticker, "")
                if close:
                    last = close
                row.append(last)
            writer.writerow(row)

    return len(tickers), len(days)


def unchanged_ratio(a, b):
    """Share of tickers present in both that have the same price, and how many were compared."""
    shared = set(a) & set(b)
    if not shared:
        return 0.0, 0
    same = sum(1 for t in shared if float(a[t]) == float(b[t]))
    return same / len(shared), len(shared)


@dataclass
class Decision:
    action: str            # 'RECORD' | 'UPDATE' (refines a session in its own window) | 'NOOP' | 'REJECT' | 'CONFLICT'
    session: date | None
    status: str = ""       # INFERRED (session worked out from time + calendar) | VERIFIED (source gave the session)
    reason: str = ""
    log: bool = False      # worth writing to price_flags.csv
    changed: int = 0


def decide(downloaded_at, prices, history, cal, source_session=None, recorded_at=None):
    """
    Pure decision: should these downloaded prices be filed, and under which session?
    history is {iso date: {ticker: close}}; recorded_at is {iso date: download time of the filed prices} (missing for old rows).
    """
    if downloaded_at is None:
        return Decision("REJECT", None, reason="prices.csv has no readable download time: session cannot be established", log=True)
    if len(prices) < MIN_TICKERS:
        return Decision("REJECT", None, reason=f"only {len(prices)} tickers (need {MIN_TICKERS})")
    a = assign_session(downloaded_at, cal)
    if a.kind == "INTRADAY":
        return Decision("REJECT", a.session, reason=a.reason)
    session = a.session
    status = "INFERRED"
    if source_session is not None:
        if source_session != session:
            return Decision("REJECT", session, reason=f"source says session {source_session}, time rule says {session}", log=True)
        status = "VERIFIED"
    iso = session.isoformat()
    earlier = sorted(d for d in history if d < iso)
    prev = history.get(earlier[-1], {}) if earlier else {}
    ratio, n = unchanged_ratio(prices, prev) if prev else (0.0, 0)
    changed = n - round(ratio * n) if n else 0
    if iso in history:
        same = set(history[iso]) == set(prices) and all(float(history[iso][t]) == float(prices[t]) for t in prices)
        if same:
            return Decision("NOOP", session, status, "already filed with identical prices", changed=changed)
        filed_at = (recorded_at or {}).get(iso)
        moved = sum(1 for t in set(history[iso]) | set(prices) if history[iso].get(t) != prices.get(t) and not (t in history[iso] and t in prices and float(history[iso][t]) == float(prices[t])))
        share = moved / max(len(prices), 1)
        if filed_at is not None and downloaded_at > filed_at and set(history[iso]) == set(prices) and share <= REFINE_MAX_CHANGED:
            return Decision("UPDATE", session, status, f"closing prices settled after the earlier download: {moved} tickers refined", changed=changed)
        why = "no download time on record for the filed session" if filed_at is None else ("older than the filed download" if downloaded_at <= filed_at else "changes too many tickers to be a refinement")
        return Decision("CONFLICT", session, status, f"session is already filed with different prices ({why}); not overwritten", log=True, changed=changed)
    if n >= MIN_TICKERS and ratio >= STALE_RATIO:
        return Decision("REJECT", session, reason=f"{ratio:.1%} of prices equal the previous session: stale source data, not filed", log=True, changed=changed)
    return Decision("RECORD", session, status, a.reason, changed=changed)


def _read_sessions():
    rows = {}
    if SESSIONS_CSV.exists():
        with SESSIONS_CSV.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                rows[r["session"]] = r
    return rows


def _write_sessions(rows):
    SESSIONS_CSV.parent.mkdir(parents=True, exist_ok=True)
    with SESSIONS_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=SESSION_COLUMNS)
        w.writeheader()
        for k in sorted(rows):
            w.writerow({c: rows[k].get(c, "") for c in SESSION_COLUMNS})


def _log_flag(session, kind, detail):
    """Append once: the same flag is never written twice."""
    FLAGS_CSV.parent.mkdir(parents=True, exist_ok=True)
    existing = set()
    if FLAGS_CSV.exists():
        with FLAGS_CSV.open(encoding="utf-8-sig", newline="") as fh:
            existing = {(r["session"], r["kind"], r["detail"]) for r in csv.DictReader(fh)}
    key = (session, kind, detail)
    if key in existing:
        return
    new = not FLAGS_CSV.exists()
    with FLAGS_CSV.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(FLAG_COLUMNS)
        w.writerow([datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), session, kind, detail])


def main(argv=None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    correct = argv[argv.index("--correct") + 1] if "--correct" in argv else None
    downloaded_at, prices = _read_prices()
    cal = Calendar.load()

    if not prices:
        print("[History] docs/prices.csv is missing or unreadable — nothing recorded", flush=True)
        return

    history = _read_history()
    sessions = _read_sessions()
    recorded_at = {k: parse_stamp(v.get("downloaded_at_utc", "")) for k, v in sessions.items()}
    d = decide(downloaded_at, prices, history, cal, recorded_at=recorded_at)
    stamp_txt = downloaded_at.strftime("%Y-%m-%d %H:%M") if downloaded_at else ""

    if correct:
        # an explicit, logged replacement of a filed session (never automatic)
        if not d.session or d.session.isoformat() != correct:
            print(f"[History] --correct {correct}: current prices.csv belongs to session {d.session}, not {correct}; nothing changed", flush=True)
            return
        history[correct] = prices
        _log_flag(correct, "CORRECTED", f"replaced by prices.csv downloaded {stamp_txt} UTC")
        d = Decision("RECORD", d.session, "CORRECTED", "explicit correction", changed=d.changed)
    elif d.action not in ("RECORD", "UPDATE"):
        print(f"[History] {d.action}: {d.reason}", flush=True)
        if d.log:
            _log_flag(d.session.isoformat() if d.session else "", d.action, d.reason)
        return
    else:
        history[d.session.isoformat()] = prices

    iso = d.session.isoformat()
    days_kept = _write_history(history)
    spark_tickers, spark_days = _write_sparkline(history)
    note = sessions.get(iso, {}).get("note", "") if d.action == "UPDATE" else ""
    if d.action == "UPDATE":
        note = (note + "; " if note else "") + f"{d.reason} (download {stamp_txt} UTC)"
    sessions[iso] = {"session": iso, "status": d.status, "downloaded_at_utc": stamp_txt, "basis": d.reason if d.action == "RECORD" else sessions.get(iso, {}).get("basis", d.reason),
                     "tickers": len(prices), "changed_vs_previous": d.changed, "note": note}
    _write_sessions(sessions)
    print(f"[History] {'refined' if d.action == 'UPDATE' else 'recorded'} {len(prices)} closes for session {iso} ({d.status})", flush=True)
    print(f"[History] archive now holds {days_kept} trading sessions", flush=True)
    print(f"[History] sparkline file: {spark_tickers} tickers x {spark_days} days", flush=True)


if __name__ == "__main__":
    main()
