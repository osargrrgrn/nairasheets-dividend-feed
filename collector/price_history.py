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
    python -u -m collector.price_history --correct 2026-11-23 --reason "why"   # replace a filed session with the current prices.csv; same checks, original kept, logged
"""

from __future__ import annotations

import csv
import hashlib
import math
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from . import session_guard
from .sessions import LAGOS, Calendar, assign_session, parse_stamp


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

# With no earlier session to compare with, a download needs at least this many tickers (the feed normally has ~146).
MIN_TICKERS = 100

# Otherwise it must contain at least this share of the previous session's tickers. A session with a third of the
# market missing is a broken download, not a close.
COMPLETENESS = 0.95

# Gradual-erosion guard: the previous session alone could shrink a little every day. A download must also hold this
# share of every ticker seen in the last UNIVERSE_SESSIONS sessions. A real delisting needs an explicit correction.
UNIVERSE_SHARE = 0.90
UNIVERSE_SESSIONS = 20

# The source settles its closing prices some hours after the close (under the old 14:30 close, a first download at 16:18 Lagos differed from the final
# one in up to 23% of tickers). Later downloads in the same window (until the next open) therefore refine the session,
# as long as they are newer and do not rewrite more than this share of tickers. After the next open nothing is
# assigned to the session any more, so it is frozen.
REFINE_MAX_CHANGED = 0.40

# A download this similar to a recent session is EVIDENCE of stale source data (a real session leaves 50-75% of
# tickers unchanged), not proof: it is held out and logged unless the source itself confirms the session date.
# It is checked before anything is filed, refined or replaced.
STALE_RATIO = 0.995
STALE_LOOKBACK = 5

QUARANTINE_CSV = ROOT / "docs" / "price_quarantine.csv"
QUARANTINE_DIR = ROOT / "docs" / "quarantine"
STATUS_CSV = ROOT / "docs" / "price_status.csv"
STATUS_COLUMNS = ["latest_download_utc", "latest_download_result", "result_detail", "last_validated_session", "last_validated_status", "last_validated_confidence"]
QUARANTINE_COLUMNS = ["id", "first_held_utc", "last_held_utc", "candidate_session", "state", "tickers", "reason"]

SESSION_COLUMNS = ["session", "status", "downloaded_at_utc", "basis", "tickers", "changed_vs_previous", "note"]
FLAG_COLUMNS = ["logged_at_utc", "session", "kind", "detail"]


def _read_prices():
    """
    Return (downloaded_at, {ticker: 'price string'}, problems) from docs/prices.csv.
    `problems` lists anything that makes the whole download untrustworthy: non-finite prices, repeated tickers,
    rows stamped with different download times, an unreadable time.
    """
    if not PRICES_CSV.exists():
        return None, {}, []
    prices, problems, stamps, seen = {}, [], set(), set()
    with PRICES_CSV.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            ticker = (row.get("ticker") or "").strip().upper()
            raw = (row.get("price") or "").strip()
            stamps.add((row.get("updated_at") or "").strip())
            if not ticker or not raw:
                continue
            try:
                value = float(raw.replace(",", ""))
            except ValueError:
                problems.append(f"{ticker}: unreadable price {raw!r}")
                continue
            if not math.isfinite(value):
                problems.append(f"{ticker}: non-finite price {raw!r}")
                continue
            if ticker in seen:
                problems.append(f"{ticker}: listed more than once")
            seen.add(ticker)
            if value <= 0:
                continue
            prices[ticker] = f"{value:.2f}"
    parsed = {x: parse_stamp(x) for x in stamps}
    if len(stamps) > 1:
        problems.append(f"rows carry {len(stamps)} different download times")
    stamp = next(iter(parsed.values())) if len(parsed) == 1 else None
    if stamps and stamp is None and len(stamps) == 1:
        problems.append("download time cannot be read")
    return stamp, prices, problems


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
    action: str            # 'RECORD' | 'UPDATE' (refines a session in its own window) | 'REPLACE' (explicit correction) | 'NOOP' | 'REJECT' | 'CONFLICT' | 'QUARANTINE'
    session: date | None
    status: str = ""       # INFERRED (time + calendar, all checks passed) | VERIFIED (source or independent figures gave the session) | DELAYED | UNRESOLVED (see session_guard)
    reason: str = ""
    log: bool = False      # worth writing to price_flags.csv
    changed: int = 0
    note: str = ""         # for price_sessions.csv, e.g. an unconfirmed holiday the assignment relied on


def decide(downloaded_at, prices, history, cal, source_session=None, recorded_at=None, problems=(), replace=False, first_seen_at=None, lag_evidence=None):
    """
    Pure decision: should these downloaded prices be filed, and under which session?
    history is {iso date: {ticker: close}}; recorded_at is {iso date: download time of the filed prices} (missing for old rows).
    replace=True is an explicit correction: it may replace a filed session, but every validity check below still applies.
    first_seen_at is when prices essentially identical to these were first seen on the source page (collector.session_guard), or None when unknown.
    """
    if problems:
        return Decision("REJECT", None, reason="download failed validation: " + "; ".join(list(problems)[:5]), log=True)
    if downloaded_at is None:
        return Decision("REJECT", None, reason="prices.csv has no readable download time: session cannot be established", log=True)
    a = assign_session(downloaded_at, cal)
    if a.kind == "INTRADAY":
        return Decision("REJECT", a.session, reason=a.reason)           # normal, not logged
    session = a.session
    status = "INFERRED"
    if source_session is not None:
        if source_session != session:
            return Decision("REJECT", session, reason=f"source says session {source_session}, time rule says {session}", log=True)
        status = "VERIFIED"
    iso = session.isoformat()
    note = f"calendar uncertain: {a.uncertain}" if a.uncertain else ""
    earlier = sorted(d for d in history if d < iso)
    prev = history.get(earlier[-1], {}) if earlier else {}

    # 1. is the download itself complete and sane? (before any decision to file, refine or replace)
    if prev:
        need = math.ceil(COMPLETENESS * len(prev))
        have = len(set(prices) & set(prev))
        if have < need:
            return Decision("REJECT", session, reason=f"incomplete: {have} of the previous session's {len(prev)} tickers present (need {need})", log=True, note=note)
        universe = set().union(*(history[d] for d in earlier[-UNIVERSE_SESSIONS:]))
        need_u = math.ceil(UNIVERSE_SHARE * len(universe))
        have_u = len(set(prices) & universe)
        if have_u < need_u:
            return Decision("REJECT", session, reason=f"incomplete: {have_u} of the {len(universe)} tickers seen in the last {UNIVERSE_SESSIONS} sessions present (need {need_u})", log=True, note=note)
    elif len(prices) < MIN_TICKERS:
        return Decision("REJECT", session, reason=f"only {len(prices)} tickers and no earlier session to compare with (need {MIN_TICKERS})", note=note)

    ratio, n = unchanged_ratio(prices, prev) if prev else (0.0, 0)
    changed = n - round(ratio * n) if n else 0

    # 2. identical to what is already filed: nothing to do
    if iso in history and set(history[iso]) == set(prices) and all(float(history[iso][t]) == float(prices[t]) for t in prices):
        return Decision("NOOP", session, status, "already filed with identical prices", changed=changed, note=note)

    # 3. stale-source evidence, BEFORE filing, refining or replacing: the page may be serving an older snapshot
    if status != "VERIFIED":
        for old in earlier[-STALE_LOOKBACK:]:
            r_old, n_old = unchanged_ratio(prices, history[old])
            if n_old >= MIN_TICKERS // 2 and r_old >= STALE_RATIO:
                return Decision("REJECT", session, reason=f"{r_old:.1%} of prices equal session {old}: possible stale source data, held out", log=True, changed=changed, note=note)

    # 3b. prices that were already on the page long before the session closed cannot be that session's close (a lagging source). Quarantine, never file.
    if status != "VERIFIED" and first_seen_at is not None:
        cutoff = session_guard.close_cutoff(session)
        if first_seen_at < cutoff:
            seen = first_seen_at.astimezone(LAGOS).strftime("%Y-%m-%d %H:%M")
            return Decision("QUARANTINE", session, "UNRESOLVED",
                            f"these prices were already on the source page at {seen} Lagos, before session {iso} closed: they cannot be its close "
                            f"(probably an earlier close published late). Held in quarantine, nothing filed", log=True, changed=changed, note=note)

    # 3c. the source was already a session behind on the previous trading day: a set first seen after the close cannot be dated by timing alone
    if status != "VERIFIED" and lag_evidence:
        return Decision("QUARANTINE", session, "UNRESOLVED",
                        f"the source page lags: {lag_evidence}. These prices cannot be dated by timing alone for session {iso}. "
                        f"Held in quarantine until independent figures confirm them (collector.session_correction)", log=True, changed=changed, note=note)

    # 4. downloaded on a market holiday but prices moved: nothing traded, so the move is not attributed to any session
    #    (an unconfirmed holiday may also mean the calendar is wrong, so the message says which)
    if a.on_holiday and history and status != "VERIFIED":
        day = f"{downloaded_at.astimezone(LAGOS):%Y-%m-%d}"
        why = ("an unconfirmed holiday: the market may have traded; confirm the date in data/ngx_calendar.json"
               if a.on_unconfirmed_holiday else "a confirmed market holiday: the move is not attributed to the previous session without corroboration")
        return Decision("REJECT", session, reason=f"prices moved on {day}, {why}", log=True, changed=changed, note=note)

    # 5. file, refine or (only when explicitly asked) replace
    if iso not in history:
        return Decision("RECORD", session, status, a.reason, changed=changed, note=note)
    if replace:
        return Decision("REPLACE", session, "CORRECTED", "explicit correction", changed=changed, note=note)
    filed_at = (recorded_at or {}).get(iso)
    moved = sum(1 for t in set(history[iso]) | set(prices) if not (t in history[iso] and t in prices and float(history[iso][t]) == float(prices[t])))
    share = moved / max(len(prices), 1)
    if filed_at is not None and downloaded_at > filed_at and set(history[iso]) == set(prices) and share <= REFINE_MAX_CHANGED:
        return Decision("UPDATE", session, status, f"closing prices settled after the earlier download: {moved} tickers refined", changed=changed, note=note)
    why = "no download time on record for the filed session" if filed_at is None else ("older than the filed download" if downloaded_at <= filed_at else "changes too many tickers to be a refinement")
    return Decision("CONFLICT", session, status, f"session is already filed with different prices ({why}); not overwritten", log=True, changed=changed, note=note)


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


def _write_status(downloaded_at, result, detail):
    """
    One row for spreadsheet users. docs/prices.csv is simply the newest download and carries no trading date; this file says whether that download was
    filed as a session, and which session is the last one that passed every check. Additive: no existing file or column changes.
    """
    sessions = _read_sessions()
    last = sorted(sessions)[-1] if sessions else ""
    row = sessions.get(last, {})
    STATUS_CSV.parent.mkdir(parents=True, exist_ok=True)
    with STATUS_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=STATUS_COLUMNS); w.writeheader()
        w.writerow({"latest_download_utc": downloaded_at.strftime("%Y-%m-%d %H:%M") if downloaded_at else "", "latest_download_result": result, "result_detail": (detail or "")[:200],
                    "last_validated_session": last, "last_validated_status": row.get("status", ""), "last_validated_confidence": session_guard.confidence(row.get("status", ""))})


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


def _read_quarantine():
    rows = {}
    if QUARANTINE_CSV.exists():
        with QUARANTINE_CSV.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                rows[r["id"]] = r
    return rows


def _hold(prices, downloaded_at, d):
    """Put a download in quarantine: a copy of the prices and one row saying why. Nothing in the archive changes. Repeat-safe."""
    qid = session_guard.fingerprint(prices)
    stamp = downloaded_at.strftime("%Y-%m-%d %H:%M")
    rows = _read_quarantine()
    QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
    f = QUARANTINE_DIR / f"{qid}.csv"
    if not f.exists():
        with f.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh); w.writerow(["ticker", "price"])
            for t in sorted(prices):
                w.writerow([t, prices[t]])
    row = rows.get(qid) or {"id": qid, "first_held_utc": stamp, "state": "OPEN"}
    row.update({"last_held_utc": stamp, "candidate_session": d.session.isoformat() if d.session else "", "tickers": len(prices), "reason": d.reason})
    rows[qid] = row
    with QUARANTINE_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=QUARANTINE_COLUMNS)
        w.writeheader()
        for k in sorted(rows, key=lambda k: rows[k]["first_held_utc"]):
            w.writerow({c: rows[k].get(c, "") for c in QUARANTINE_COLUMNS})
    return qid


def _arg(argv, name):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


def main(argv=None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    correct, reason = _arg(argv, "--correct"), _arg(argv, "--reason")
    downloaded_at, prices, problems = _read_prices()
    cal = Calendar.load()

    if not prices:
        print("[History] docs/prices.csv is missing or unreadable — nothing recorded", flush=True)
        return
    if correct and not reason:
        print('[History] --correct needs --reason "why this session is being replaced"; nothing changed', flush=True)
        return

    history = _read_history()
    sessions = _read_sessions()
    recorded_at = {k: parse_stamp(v.get("downloaded_at_utc", "")) for k, v in sessions.items()}
    sightings = session_guard.load()
    first_seen = None
    if downloaded_at is not None and prices and not problems:
        sightings = session_guard.record(sightings, prices, downloaded_at)
        first_seen = session_guard.earliest_sighting(sightings, prices)
        session_guard.save(sightings)
    lag = None
    if downloaded_at is not None and prices and not problems:
        a_ = assign_session(downloaded_at, cal)
        if a_.kind != "INTRADAY":
            lag = session_guard.lagged_previous_session(sightings, history, a_.session, cal)
    d = decide(downloaded_at, prices, history, cal, recorded_at=recorded_at, problems=problems, replace=bool(correct), first_seen_at=first_seen, lag_evidence=lag)
    stamp_txt = downloaded_at.strftime("%Y-%m-%d %H:%M") if downloaded_at else ""
    if d.note:
        print(f"::warning::[History] {d.note}", flush=True)

    if correct and d.action in ("RECORD", "UPDATE", "REPLACE") and (d.session is None or d.session.isoformat() != correct):
        # a correction touches only the session it names, whatever else the current download would have filed
        print(f"[History] --correct {correct}: the current prices.csv belongs to session {d.session}, not {correct}; nothing changed", flush=True)
        return
    if d.action == "QUARANTINE":
        qid = _hold(prices, downloaded_at, d)
        print(f"::warning::[History] QUARANTINE {qid}: {d.reason}", flush=True)
        _log_flag(d.session.isoformat(), "QUARANTINE", f"{d.reason} (held as {qid})")
        _write_status(downloaded_at, "QUARANTINED", "prices held back: their date cannot be established; do not treat as a session close")
        return
    if d.action not in ("RECORD", "UPDATE", "REPLACE"):
        print(f"[History] {d.action}: {d.reason}", flush=True)
        if d.log:
            _log_flag(d.session.isoformat() if d.session else "", d.action, d.reason)
        _write_status(downloaded_at, "NOT_FILED" if d.action != "NOOP" else "FILED", d.reason)
        return

    iso = d.session.isoformat()
    if d.action == "REPLACE":
        # an explicit correction: same validity checks as any download, then replace, keeping the original and logging both sides
        original, was = history[iso], sessions.get(iso, {})
        keep = ROOT / "audit" / "corrections"
        keep.mkdir(parents=True, exist_ok=True)
        with (keep / f"{iso}-original-{datetime.now(timezone.utc):%Y%m%dT%H%M}.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh); w.writerow(["ticker", "close"])
            for t in sorted(original):
                w.writerow([t, original[t]])
        moved = sum(1 for t in set(original) | set(prices) if original.get(t) != prices.get(t))
        sha = hashlib.sha256(PRICES_CSV.read_bytes()).hexdigest()[:12]
        _log_flag(iso, "CORRECTED", f"{reason}. Original: {was.get('status', 'unknown')}, download {was.get('downloaded_at_utc') or 'unknown'}, {len(original)} tickers, saved in audit/corrections. "
                                    f"Replacement: download {stamp_txt} UTC, {len(prices)} tickers, prices.csv sha256 {sha}. {moved} tickers differ")
    history[iso] = prices
    days_kept = _write_history(history)
    spark_tickers, spark_days = _write_sparkline(history)
    note = sessions.get(iso, {}).get("note", "") if d.action == "UPDATE" else ""
    if d.action == "UPDATE":
        note = (note + "; " if note else "") + f"{d.reason} (download {stamp_txt} UTC)"
    if d.note and d.note not in note:
        note = (note + "; " if note else "") + d.note
    sessions[iso] = {"session": iso, "status": d.status, "downloaded_at_utc": stamp_txt, "basis": d.reason if d.action != "UPDATE" else sessions.get(iso, {}).get("basis", d.reason),
                     "tickers": len(prices), "changed_vs_previous": d.changed, "note": note}
    _write_sessions(sessions)
    verb = {"UPDATE": "refined", "REPLACE": "corrected"}.get(d.action, "recorded")
    print(f"[History] {verb} {len(prices)} closes for session {iso} ({d.status})", flush=True)
    print(f"[History] archive now holds {days_kept} trading sessions", flush=True)
    print(f"[History] sparkline file: {spark_tickers} tickers x {spark_days} days", flush=True)
    _write_status(downloaded_at, "FILED", f"filed as session {iso}")


if __name__ == "__main__":
    main()
