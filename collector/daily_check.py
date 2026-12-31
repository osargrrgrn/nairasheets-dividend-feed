"""The daily check of the feed against the exchange's own daily list. Read-only: it reports and never changes the feed.

    python -m collector.daily_check <report.json>

A check is only worth something when the list itself is sound, so that is decided first:
    FAILED       the list could not be fetched or read. Yesterday's result is not repeated as if it were today's
    INCOMPLETE   far fewer companies than the last sound list. A list cut short must never look like "dividend not shown"
    STALE        the newest list is older than it should be
    FROZEN       the exchange kept printing the same dividend columns although dividends went ex in between (it happened in 2018 to 2021)
    SOUND        the feed is compared
In every state but SOUND the result is "not verified". It is never "verified", and it never asks for a dividend to be removed."""
import csv
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = date.fromisoformat
FEWEST = 0.9          # of the companies on the last sound list
OLDEST = 3            # trading days


def trading_days_between(a, b, closed=()):
    n, d = 0, D(a)
    while d < D(b):
        d += timedelta(1)
        if d.weekday() < 5 and d.isoformat() not in closed: n += 1
    return n


def judge(day, got, today, before=0, closed=(), upcoming=()):
    """(state, why). `got` is {symbol: columns} of the newest list or None; `before` the number of companies on the last sound list; `upcoming` the ex-dividend days (symbol, day)
    official notices announced."""
    if not got: return "FAILED", "the newest list could not be fetched or read"
    if before and len(got) < before * FEWEST: return "INCOMPLETE", f"{len(got)} companies; the last sound list had {before}"
    if day > today: return "FAILED", f"the list says it is of {day}, which is still to come"
    late = trading_days_between(day, today, closed)
    if late > OLDEST: return "STALE", f"the newest list is of {day}, {late} trading days ago"
    due = [(s, x) for s, x in upcoming if s in got and trading_days_between(x, day, closed) >= 2 and trading_days_between(x, day, closed) <= 30]
    missed = [s for s, x in due if (got[s].get("exDiv") or "") < x]
    if len(due) >= 4 and len(missed) == len(due): return "FROZEN", f"none of the {len(due)} dividends that went ex in the last weeks is on it"
    return "SOUND", ""


def add_day(marks, day, got):
    """The list's dividend columns with one more day. A company absent from a list keeps its last known columns."""
    out = {s: list(v) for s, v in marks.items()}
    for s, v in got.items():
        v = {k: x for k, x in v.items() if x}; seq = out.setdefault(s, [])
        if any(d >= day for d, _, k in seq if k == "daily"): continue
        if not seq or seq[-1][1] != v: seq.append([day, v, "daily"])
    return out


def compare(feed, marks, current, since):
    from .evidence_run import gaps
    from .official_check import exchange_state
    states = {}
    for r in feed: states.setdefault(exchange_state(r, marks, current), []).append([r["ticker"], str(r["dividend_per_share"]), r["currency"], r["qualification_date"]])
    return states, [list(g) for g in gaps(feed, marks, current, since)]


def report(state, why, day, feed, marks, current, since="2024-01-01"):
    if state != "SOUND": return dict(state=state, why=why, listDay=day, verified=False, action="keep the feed as it is and look again at the next run", differs=[], missing=[])
    states, missing = compare(feed, marks, current, since); bad = states.get("differs", [])
    return dict(state=state, why=why, listDay=day, verified=not bad and not missing, counts={k: len(v) for k, v in sorted(states.items())}, differs=bad, missing=missing, notShown=states.get("not_shown", []),
                action="" if not bad and not missing else "a person looks at the rows named; nothing is changed by this check")


def main():
    from .official_lists import _day, files
    from .share_actions import _current
    marks = json.loads((ROOT / "data/official/list_dates.json").read_text(encoding="utf-8")); today = date.today().isoformat(); feed = []
    for f in ("docs/dividends.csv", "docs/dividends_payment_unconfirmed.csv"):
        if (ROOT / f).exists(): feed += list(csv.DictReader((ROOT / f).open(encoding="utf-8-sig")))
    closed = json.loads((ROOT / "data/ngx_calendar.json").read_text(encoding="utf-8")); closed = {h["date"] if isinstance(h, dict) else h for v in closed.values() if isinstance(v, list) for h in v if isinstance(h, (dict, str))} | {k for v in closed.values() if isinstance(v, dict) for k in v}
    try: lists = [j for j in files() if j[1] == "L"][-12:]
    except Exception as exc: lists = []; print("listing failed", repr(exc)[:120])
    day, got, sizes = "", None, []
    for j in lists:
        d, _, g, info = _day(j); print("LIST", d, len(g) if g else 0, info, flush=True); day, got = d, g
        if g and len(g) >= 100: sizes.append(len(g)); marks = add_day(marks, d, g)
    current = _current(); from .official_check import day_before  # noqa: F401
    upcoming = [(current.get(r["ticker"], r["ticker"]), (D(r["qualification_date"]) + timedelta(1)).isoformat()) for r in feed if r["qualification_date"] and (r.get("currency") or "NGN") == "NGN"]
    before = sorted(sizes[:-1])[len(sizes[:-1]) // 2] if len(sizes) > 1 else 0
    state, why = judge(day, got, today, before, closed, upcoming); r = report(state, why, day, feed, marks, current)
    Path(sys.argv[1]).write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8"); print("REPORT", json.dumps(r, ensure_ascii=False))
    # what the safeguards do when the source misbehaves, shown on today's real list
    if "--drill" in sys.argv and got:
        cut = dict(sorted(got.items())[:len(got) // 2]); old = (D(day) + timedelta(14)).isoformat()
        for name, a in (("failed download", (day, None, today)), ("half a list", (day, cut, today)), ("two weeks without a new list", (day, got, old))): s, w = judge(*a, before or len(got), closed, ()); print("DRILL", name, "->", s, "|", w, "| verified:", report(s, w, a[0], feed, marks, current)["verified"])
    sys.exit(0 if state == "SOUND" and not r["differs"] else 2)


if __name__ == "__main__": main()
