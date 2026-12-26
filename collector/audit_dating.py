"""
collector/audit_dating.py  (Pass 3.7A)

Audit of every filed session's DATE, not just its prices. Replays the downloads stored in git (docs/prices.csv, one commit per change) and asks,
for each session in docs/price_history.csv: when did these prices first appear on the source page? If that was before the session closed
(minus the guard margin) they cannot be its close. Where data/independent_checks.csv has published figures for the session, they are compared too.

    python -m collector.audit_dating [--write audit/2026-12-24-session-dating-audit.csv] [--seed]

--seed rebuilds data/price_sightings.json from the stored downloads, so the live guard starts with memory.
Read-only apart from those two outputs.
"""
from __future__ import annotations

import csv
import io
import subprocess
import sys
from datetime import date

from . import price_history as ph
from . import session_correction as sc
from . import session_guard as sg
from .sessions import parse_stamp


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=ph.ROOT).stdout


def downloads():
    """[(commit time UTC from the file's own stamp, {ticker: price})] oldest first, one per stored change of docs/prices.csv."""
    out = []
    for c in _git("log", "--reverse", "--format=%H", "--", "docs/prices.csv").split():
        text = _git("show", f"{c}:docs/prices.csv")
        rows = list(csv.DictReader(io.StringIO(text)))
        if not rows:
            continue
        at = parse_stamp(rows[0].get("updated_at", ""))
        prices = {}
        for r in rows:
            try:
                v = float(r["price"])
            except (KeyError, ValueError):
                continue
            if v > 0:
                prices[r["ticker"].strip().upper()] = f"{v:.2f}"
        if at and prices:
            out.append((at, prices))
    return out


def audit():
    dl = downloads()
    history, sessions = ph._read_history(), ph._read_sessions()
    checks = sc.load_checks()
    first_dl = dl[0][0] if dl else None
    rows = []
    for s in sorted(history):
        prices = history[s]
        seen = [at for at, p in dl if sg.fingerprint(p) == sg.fingerprint(prices) or sg.same_share(prices, p) >= sg.SAME_SHARE]
        cutoff = sg.close_cutoff(date.fromisoformat(s))
        first = min(seen) if seen else None
        if first_dl is None or cutoff < first_dl and first is None:
            verdict = "UNVERIFIABLE"
        elif first is None:
            verdict = "NO_MATCHING_DOWNLOAD"
        elif first < cutoff:
            verdict = "SUSPECT_PUBLISHED_BEFORE_CLOSE"
        else:
            verdict = "OK"
        ind = ""
        earlier = sorted(d for d in history if d < s)
        if any(c["session"] == s for c in checks) and earlier:
            c = sc.corroborate(s, prices, history[earlier[-1]], checks)
            ind = ("MATCH" if c["ok"] else "MISMATCH" if c["mismatches"] else "PARTIAL") + f" ({c['matched']}/{c['anchors']} anchors, breadth {'ok' if c['breadth'] else 'n/a' if c['breadth'] is None else 'no'})"
        rows.append({"session": s, "status": sessions.get(s, {}).get("status", ""), "first_seen_on_page_utc": first.strftime("%Y-%m-%d %H:%M") if first else "",
                     "too_early_before_utc": cutoff.strftime("%Y-%m-%d %H:%M"), "timing_verdict": verdict, "independent_check": ind})
    return rows, dl


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    rows, dl = audit()
    cols = list(rows[0])
    w = csv.DictWriter(sys.stdout, fieldnames=cols)
    if "--write" in a:
        path = a[a.index("--write") + 1]
        with open(path, "w", newline="", encoding="utf-8") as fh:
            ww = csv.DictWriter(fh, fieldnames=cols); ww.writeheader(); ww.writerows(rows)
        print(f"wrote {path}")
    else:
        w.writeheader(); w.writerows(rows)
    if "--seed" in a:
        s = []
        for at, p in dl:
            s = sg.record(s, p, at)
        sg.save(s)
        print(f"seeded {min(len(s), sg.KEEP_SIGHTINGS)} sightings from {len(dl)} stored downloads")
    bad = [r for r in rows if r["timing_verdict"] == "SUSPECT_PUBLISHED_BEFORE_CLOSE"]
    print(f"{len(rows)} sessions; suspect: {[r['session'] for r in bad]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
