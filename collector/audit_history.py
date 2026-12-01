"""
collector/audit_history.py

Audits docs/price_history.csv against the evidence in git.

Every version of docs/prices.csv ever committed is a dated download. Replaying
those downloads through the same rules the recorder now uses (collector/sessions.py
and price_history.decide) gives the closes each session SHOULD have, which are
then compared with the archive.

    python -m collector.audit_history                # print the audit, change nothing
    python -m collector.audit_history --report FILE  # also write a markdown report
    python -m collector.audit_history --recover      # add missing sessions; remove misdated sessions and confirmed-holiday copies (each logged in docs/price_flags.csv)

--recover ADDS missing sessions and REMOVES sessions filed on a calendar holiday that
copy the previous session; both are logged. A session filed with different prices is
reported, never rewritten: that needs an explicit, logged correction.
Sessions older than the first stored download cannot be checked and are kept
as they are, marked UNVERIFIABLE.
"""

from __future__ import annotations

import csv
import io
import subprocess
import sys
from collections import OrderedDict
from pathlib import Path

from .price_history import (
    HISTORY_CSV, PRICES_CSV, ROOT, STALE_RATIO, _log_flag, _read_history, _read_sessions,
    _write_history, _write_sessions, _write_sparkline, decide, unchanged_ratio,
)
from .sessions import Calendar, parse_stamp


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def downloads():
    """Every committed version of docs/prices.csv, oldest first: (commit, stamp, {ticker: price})."""
    rel = PRICES_CSV.relative_to(ROOT).as_posix()
    out = []
    for h in _git("log", "--reverse", "--format=%H", "--", rel).split():
        text = _git("show", f"{h}:{rel}")
        stamp, prices = None, {}
        for row in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
            t = (row.get("ticker") or "").strip().upper()
            try:
                v = float((row.get("price") or "").replace(",", ""))
            except ValueError:
                continue
            if t and v > 0:
                prices[t] = f"{v:.2f}"
                stamp = stamp or parse_stamp(row.get("updated_at") or "")
        if prices:
            out.append((h[:7], stamp, prices))
    return out


def replay(cal, seed):
    """Run every stored download through the recorder's rules. Returns (reconstructed, events)."""
    rebuilt = {}
    events = []
    for commit, stamp, prices in downloads():
        ctx = {**seed, **{k: v["prices"] for k, v in rebuilt.items()}}
        d = decide(stamp, prices, ctx, cal, recorded_at={k: v["stamp"] for k, v in rebuilt.items()})
        events.append((commit, stamp, d))
        if d.action in ("RECORD", "UPDATE"):
            rebuilt[d.session.isoformat()] = {"prices": prices, "commit": commit, "stamp": stamp, "changed": d.changed}
    return rebuilt, events


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cal = Calendar.load()
    archive = _read_history()
    first_stamp = next((s for _c, s, _p in downloads() if s), None)
    # sessions before the first stored download cannot be re-checked; they only serve as the "previous session" for comparisons
    seed = {d: v for d, v in archive.items() if first_stamp and d < first_stamp.date().isoformat()}
    rebuilt, events = replay(cal, seed)

    sessions = sorted(set(archive) | set(rebuilt))
    rows = []
    for s in sessions:
        a, r = archive.get(s), rebuilt.get(s)
        if a and r:
            same = set(a) == set(r["prices"]) and all(float(a[t]) == float(r["prices"][t]) for t in a)
            if same:
                verdict = "OK"
            else:
                n = len(set(a) & set(r["prices"]))
                diff = sum(1 for t in set(a) & set(r["prices"]) if float(a[t]) != float(r["prices"][t]))
                verdict = f"DIFFERS ({diff} of {n} tickers; ticker sets {'equal' if set(a) == set(r['prices']) else 'differ'})"
        elif a and not r:
            twin = next((k for k, v in rebuilt.items() if k != s and set(v["prices"]) == set(a) and all(float(v["prices"][t]) == float(a[t]) for t in a)), None)
            if twin:
                verdict = f"MISDATED: holds the closes of session {twin} (filed under the download date)"
            else:
                verdict = "UNVERIFIABLE (before the first stored download)" if first_stamp and s < first_stamp.date().isoformat() else "NO EVIDENCE in git history"
        else:
            verdict = "MISSING from archive (recoverable)"
        if a and s in cal.closed:
            earlier = sorted(d for d in archive if d < s)
            if earlier:
                ratio, _n = unchanged_ratio(a, archive[earlier[-1]])
                moved = sum(1 for t in a if a[t] != archive[earlier[-1]].get(t))
                if ratio >= STALE_RATIO or (ratio >= 0.95 and cal.confirmed.get(s)):
                    verdict = f"INVALID: the market was closed ({cal.closed[s]}) and {ratio:.1%} of prices copy {earlier[-1]}; " + verdict
                elif ratio >= 0.95:
                    # an unconfirmed holiday where a few prices moved: the market may have traded, so nothing is deleted
                    verdict = f"DISPUTED: {cal.closed[s]} is an unconfirmed holiday and {moved} prices differ from {earlier[-1]}; kept until the NGX notice is checked; " + verdict
        rows.append((s, verdict))

    # weekdays between the first and last session with neither a close nor a calendar holiday
    from datetime import date, timedelta
    lo, hi = date.fromisoformat(sessions[0]), date.fromisoformat(sessions[-1])
    gaps, holidays = [], []
    d = lo
    while d <= hi:
        if d.weekday() < 5 and d.isoformat() not in sessions:
            (holidays if d.isoformat() in cal.closed else gaps).append(d.isoformat())
        d += timedelta(days=1)
    closed_but_filed = [s for s in sessions if s in cal.closed and (s in archive)]

    lines = ["# Price history audit", "",
             f"Archive: {len(archive)} sessions ({min(archive)} to {max(archive)}). Downloads replayed from git: {len(downloads())} (first {first_stamp:%Y-%m-%d %H:%M} UTC).", "",
             "| Session | Verdict |", "|---|---|"]
    lines += [f"| {s} | {v} |" for s, v in rows if v != "OK"]
    ok = sum(1 for _s, v in rows if v == "OK")
    lines += ["", f"Sessions confirmed identical by replay: **{ok}**.", "",
              f"Weekdays with no session and no calendar holiday (unresolved gaps): **{', '.join(gaps) or 'none'}**.",
              f"Weekdays with no session that the calendar lists as closed: {', '.join(holidays) or 'none'}.",
              f"Sessions in the archive that fall on a calendar holiday: {', '.join(closed_but_filed) or 'none'}.", "",
              "## Downloads that the rules would not file", "", "| Commit | Download (UTC) | Decision | Reason |", "|---|---|---|---|"]
    seen = set()
    for commit, stamp, dec in events:
        if dec.action in ("RECORD", "UPDATE", "NOOP") or (dec.action == "REJECT" and not dec.log):
            continue
        key = (dec.action, dec.session, dec.reason)
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"| {commit} | {stamp:%Y-%m-%d %H:%M} | {dec.action} {dec.session or ''} | {dec.reason} |")
    report = "\n".join(lines) + "\n"
    print(report)
    if "--report" in argv:
        Path(argv[argv.index("--report") + 1]).write_text(report, encoding="utf-8")

    if "--recover" in argv:
        sess = _read_sessions()
        added = []
        for s, v in rows:
            if v.startswith("MISSING"):
                r = rebuilt[s]
                archive[s] = r["prices"]
                sess[s] = {"session": s, "status": "RECOVERED", "downloaded_at_utc": f"{r['stamp']:%Y-%m-%d %H:%M}", "basis": f"recovered from git commit {r['commit']}",
                           "tickers": len(r["prices"]), "changed_vs_previous": r["changed"], "note": "missing from the archive; rebuilt from the stored download"}
                _log_flag(s, "RECOVERED", f"added from git commit {r['commit']}")
                added.append(s)
        removed = []
        for s, v in rows:
            if (v.startswith("INVALID") or v.startswith("MISDATED")) and s in archive:
                # keep what was removed, so the removal can be audited or undone
                keep = ROOT / "audit" / "removed"
                keep.mkdir(parents=True, exist_ok=True)
                with (keep / f"{s}-closes.csv").open("w", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh); w.writerow(["ticker", "close"])
                    for t in sorted(archive[s]):
                        w.writerow([t, archive[s][t]])
                del archive[s]
                sess.pop(s, None)
                _log_flag(s, "REMOVED", v.split(";")[0])
                removed.append(s)
        for s, v in rows:
            if s in archive and s not in sess:
                status = "CONFIRMED_BY_GIT" if v == "OK" else ("UNVERIFIABLE" if v.startswith("UNVERIFIABLE") else "DIFFERS_FROM_GIT" if v.startswith("DIFFERS") else "DISPUTED" if v.startswith("DISPUTED") else "NO_EVIDENCE")
                sess[s] = {"session": s, "status": status, "downloaded_at_utc": "", "basis": "audit of the archive against git history",
                           "tickers": len(archive[s]), "changed_vs_previous": "", "note": v}
        _write_history(archive)
        _write_sparkline(archive)
        _write_sessions(sess)
        print(f"[Audit] recovered sessions: {', '.join(added) or 'none'}; removed invalid sessions: {', '.join(removed) or 'none'}")


if __name__ == "__main__":
    main()
