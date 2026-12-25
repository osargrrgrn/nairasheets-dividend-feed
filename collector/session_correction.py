"""
collector/session_correction.py  (Pass 3.7A)

Safe correction of mis-dated sessions. Nothing here runs by itself and nothing changes data unless --apply is given.

  python -m collector.session_correction relabel --from 2026-12-24 --to 2026-12-23 --reason "..."          # dry run: writes a proposal only
  python -m collector.session_correction relabel --from 2026-12-24 --to 2026-12-23 --reason "..." --apply  # after review
  python -m collector.session_correction resolve --id <quarantine id> --to 2026-12-23 --reason "..." [--apply]

Rules, all enforced in code:
  * the target session must be a trading day and must not already hold prices (an existing session is never overwritten here);
  * the prices must pass independent corroboration (data/independent_checks.csv): breadth within one stock AND at least MIN_ANCHORS
    named prices or moves, every one matching. Download time is never the evidence;
  * the original is copied to audit/corrections/ before anything changes, the change is logged in docs/price_flags.csv,
    and the sparkline and manifest are rebuilt;
  * a placed session gets status DELAYED (published late, corroborated), never INFERRED.
"""
from __future__ import annotations

import csv
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from . import price_history as ph
from . import price_manifest
from .sessions import Calendar

ROOT = Path(__file__).resolve().parents[1]
CHECKS_CSV = ROOT / "data" / "independent_checks.csv"
PROPOSED = ROOT / "audit" / "proposed"
MIN_ANCHORS = 5
MOVE_TOLERANCE = 0.011   # percentage points: reports round to two decimals


def breadth(prices: dict, prev: dict):
    g = l = u = 0
    for t, p in prices.items():
        if t in prev:
            a, b = float(prev[t]), float(p)
            g += b > a
            l += b < a
            u += b == a
    return g, l, u


def load_checks(path: Path | None = None):
    path = Path(path) if path else CHECKS_CSV
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [r for r in csv.DictReader(fh)]


def corroborate(session: str, prices: dict, prev: dict, checks: list) -> dict:
    """Compare `prices` (as the close of `session`, previous close `prev`) with independently published figures."""
    mine = [c for c in checks if c["session"] == session]
    out = {"session": session, "breadth": None, "anchors": 0, "matched": 0, "mismatches": [], "ok": False, "notes": []}
    g, l, u = breadth(prices, prev)
    out["feed_breadth"] = (g, l, u)
    for c in mine:
        kind, t, v = c["kind"], c["ticker"], c["value"]
        if kind == "BREADTH":
            eg, el = (int(x) for x in v.split("/"))
            out["breadth"] = abs(g - eg) <= 1 and abs(l - el) <= 1
            if not out["breadth"]:
                out["mismatches"].append(f"breadth: feed {g}/{l}, published {eg}/{el}")
            continue
        if t not in prices:
            out["notes"].append(f"{t}: not in the prices")
            continue
        out["anchors"] += 1
        if kind == "CLOSE":
            good = abs(float(prices[t]) - float(v)) < 0.005
            what = f"{t} close {prices[t]} vs published {v}"
        elif kind == "MOVE":
            if t not in prev:
                out["anchors"] -= 1
                continue
            move = (float(prices[t]) / float(prev[t]) - 1) * 100
            good = abs(move - float(v)) <= MOVE_TOLERANCE
            what = f"{t} move {move:+.2f}% vs published {float(v):+.2f}%"
        else:
            out["anchors"] -= 1
            continue
        out["matched"] += good
        if not good:
            out["mismatches"].append(what)
    out["ok"] = bool(out["breadth"]) and out["anchors"] >= MIN_ANCHORS and not out["mismatches"]
    if out["breadth"] is None:
        out["notes"].append("no published breadth on file for this session")
    if out["anchors"] < MIN_ANCHORS:
        out["notes"].append(f"only {out['anchors']} named prices on file (need {MIN_ANCHORS})")
    return out


def _previous_filed(history: dict, session: str):
    earlier = sorted(d for d in history if d < session)
    return history[earlier[-1]] if earlier else {}


def _plan(prices: dict, to: str, history: dict, cal: Calendar, checks: list) -> dict:
    d = date.fromisoformat(to)
    problems = []
    if not cal.is_trading_day(d):
        problems.append(f"{to} is not a trading day in the calendar")
    if to in history:
        problems.append(f"{to} already holds prices; this tool never overwrites a filed session")
    c = corroborate(to, prices, _previous_filed(history, to), checks)
    if not c["ok"]:
        problems.append("independent corroboration failed: " + "; ".join(c["mismatches"] + c["notes"]))
    return {"corroboration": c, "problems": problems}


def _proposal_text(kind: str, what: str, to: str, plan: dict, reason: str, n: int) -> str:
    c = plan["corroboration"]
    lines = [f"# Proposed correction: {what} -> session {to}", "", f"Reason: {reason}", "", "Status: PROPOSAL ONLY. Nothing has been changed.", "",
             f"- Prices: {n} tickers", f"- Feed breadth against the previous filed session: {c['feed_breadth'][0]} up, {c['feed_breadth'][1]} down, {c['feed_breadth'][2]} unchanged",
             f"- Independent figures matched: {c['matched']} of {c['anchors']} named prices or moves; breadth {'matches' if c['breadth'] else 'DOES NOT match'}", ""]
    lines += (["Blocked by:"] + [f"- {p}" for p in plan["problems"]]) if plan["problems"] else ["Checks passed. To apply, review this file and run the same command with --apply."]
    return "\n".join(lines) + "\n"


def _apply(prices: dict, to: str, source_label: str, reason: str, history: dict, sessions: dict, drop: str | None, downloaded_at: str, plan: dict):
    keep = ROOT / "audit" / "corrections"
    keep.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    if drop:
        with (keep / f"{drop}-relabelled-to-{to}-{stamp}.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh); w.writerow(["ticker", "close"])
            for t in sorted(history[drop]):
                w.writerow([t, history[drop][t]])
        del history[drop]
        was = sessions.pop(drop, {})
    else:
        was = {}
    history[to] = dict(prices)
    c = plan["corroboration"]
    g, l, u = c["feed_breadth"]
    sessions[to] = {"session": to, "status": "DELAYED", "downloaded_at_utc": downloaded_at or was.get("downloaded_at_utc", ""),
                    "basis": f"published late; placed by corroboration with independent figures ({c['matched']} of {c['anchors']} named prices, breadth {g}/{l})",
                    "tickers": len(prices), "changed_vs_previous": g + l, "note": f"{source_label}; {reason}"}
    ph._write_history(history)
    ph._write_sparkline(history)
    ph._write_sessions(sessions)
    ph._log_flag(to, "PLACED", f"{source_label}: {reason}. Corroborated by {c['matched']} of {c['anchors']} independent figures and breadth {g}/{l}. Original saved in audit/corrections")
    price_manifest.write(ph.HISTORY_CSV.parent)


def relabel(frm: str, to: str, reason: str, apply: bool = False) -> int:
    history, sessions = ph._read_history(), ph._read_sessions()
    if frm not in history:
        print(f"session {frm} is not filed"); return 2
    plan = _plan(history[frm], to, history, Calendar.load(), load_checks())
    PROPOSED.mkdir(parents=True, exist_ok=True)
    text = _proposal_text("relabel", f"session {frm}", to, plan, reason, len(history[frm]))
    (PROPOSED / f"{frm}-to-{to}.md").write_text(text, encoding="utf-8")
    print(text)
    if plan["problems"]:
        return 1
    if not apply:
        print("Dry run: no data changed (add --apply after review).")
        return 0
    _apply(history[frm], to, f"relabelled from {frm}", reason, history, sessions, frm, sessions.get(frm, {}).get("downloaded_at_utc", ""), plan)
    print(f"Applied: {frm} -> {to}")
    return 0


def resolve(qid: str, to: str, reason: str, apply: bool = False) -> int:
    f = ph.QUARANTINE_DIR / f"{qid}.csv"
    if not f.exists():
        print(f"no quarantined download {qid}"); return 2
    with f.open(encoding="utf-8-sig", newline="") as fh:
        prices = {r["ticker"]: r["price"] for r in csv.DictReader(fh)}
    history, sessions = ph._read_history(), ph._read_sessions()
    plan = _plan(prices, to, history, Calendar.load(), load_checks())
    PROPOSED.mkdir(parents=True, exist_ok=True)
    text = _proposal_text("resolve", f"quarantined download {qid}", to, plan, reason, len(prices))
    (PROPOSED / f"quarantine-{qid}-to-{to}.md").write_text(text, encoding="utf-8")
    print(text)
    if plan["problems"]:
        return 1
    if not apply:
        print("Dry run: no data changed (add --apply after review).")
        return 0
    q = ph._read_quarantine()
    _apply(prices, to, f"quarantined download {qid}", reason, history, sessions, None, q.get(qid, {}).get("first_held_utc", ""), plan)
    q[qid]["state"] = f"PLACED {to}"
    with ph.QUARANTINE_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=ph.QUARANTINE_COLUMNS); w.writeheader()
        for k in sorted(q, key=lambda k: q[k]["first_held_utc"]):
            w.writerow({c: q[k].get(c, "") for c in ph.QUARANTINE_COLUMNS})
    print(f"Applied: quarantined {qid} -> {to}")
    return 0


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    def arg(n):
        return a[a.index(n) + 1] if n in a and a.index(n) + 1 < len(a) else None
    reason = arg("--reason")
    if len(a) < 1 or a[0] not in ("relabel", "resolve") or not reason:
        print(__doc__); return 2
    if a[0] == "relabel":
        return relabel(arg("--from"), arg("--to"), reason, "--apply" in a)
    return resolve(arg("--id"), arg("--to"), reason, "--apply" in a)


if __name__ == "__main__":
    sys.exit(main())
