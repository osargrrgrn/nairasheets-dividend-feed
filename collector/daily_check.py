"""The daily check of the feed against the exchange's own daily list. Read-only: it reports and never changes the feed.

    python -m collector.daily_check <report.json>        compares, and writes the note a person gets
    python -m collector.daily_check --update-lists      brings the saved dividend columns up to the newest sound list (publishing job)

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


KINDS = {
    "amount": "Wrong Amount", "currency": "Currency", "missing": "Missing Dividend", "duplicate": "Repeated Dividend", "date": "Date Difference", "not_shown": "Not On NGX's List", "list": "NGX's List Contradicts Itself",
    "symbol": "Old Symbol"}
RATE_BAND = 0.35          # how far a naira-per-dollar rate implied by one dividend may lie from the usual one


def _amounts(row): return float(row.get("dividend_per_share") or 0)


def changed(seq, days, amount):
    """[(ex day, amount that agrees with the feed, newest amount)] where the exchange's list later printed another amount for the same day. A misprint the exchange itself put right,
    so that its newest list agrees with the feed, is not one."""
    from .official_check import _amount, agrees
    out = []
    for ex in sorted(set(days)):
        columns = {}
        for d, v, kind in sorted(seq, key=lambda x: x[0]):
            if kind == "daily" and v.get("exDiv") == ex:
                for f in ("final", "interim"):
                    if _amount(v.get(f)): columns.setdefault(f, []).append(_amount(v[f]))
        said = [x for x in columns.values() if any(agrees(amount, a) for a in x)]
        if said and not any(agrees(amount, x[-1]) for x in columns.values()): out.append((ex, amount, said[0][-1]))
    return out


def findings(feed, marks, current, since="2024-01-01", old_symbols=()):
    """Every point a person should look at, as (kind, ticker, day, words). Nothing here changes anything."""
    from statistics import median

    from .evidence_run import gaps
    from .official_check import agrees, exchange_state, listed_dividends
    out, by, rates = [], {}, []
    cur = lambda t: current.get(t.upper(), t.upper())
    for r in feed: by.setdefault(cur(r["ticker"]), []).append(r)

    def listed(r):
        q = D(r["qualification_date"]); return [(ex, a) for ex, a in listed_dividends("X", {"X": marks.get(cur(r["ticker"]), [])}) if -2 <= (D(ex) - q).days <= 7]
    for r in feed:
        if r["qualification_date"] and (r.get("currency") or "NGN") != "NGN" and _amounts(r):
            for _, a in listed(r): rates.append((r, a / _amounts(r)))
    usual = median(x for _, x in rates) if len(rates) >= 3 else 0
    for r, x in rates:
        if usual and abs(x / usual - 1) > RATE_BAND and not any(abs(y / usual - 1) <= RATE_BAND for s, y in rates if s is r): out.append(("currency", r["ticker"], r["qualification_date"], f"{r['currency']} {_amounts(r):g} does not fit the naira amount NGX prints ({x * _amounts(r):g})"))
    for who, rows in sorted(by.items()):
        for i, r in enumerate(rows):
            if not r["qualification_date"]: continue
            state = exchange_state(r, marks, current); seen = listed(r)
            if state == "differs":
                same_day = [o for o in rows if o is not r and o["qualification_date"] == r["qualification_date"] and any(agrees(_amounts(o), a) for _, a in seen)]
                big = max(a for _, a in seen)
                if same_day and _amounts(r) != _amounts(same_day[0]): out.append(("amount", r["ticker"], r["qualification_date"], f"a second dividend of {_amounts(r):g} on this day; NGX's list has room for one and shows {big:g}"))
                elif big > 200 * _amounts(r) and not agrees(big, 100 * _amounts(r)): out.append(("currency", r["ticker"], r["qualification_date"], f"shown as naira {_amounts(r):g}; NGX prints {big:g}. It may be a foreign-currency amount"))
                else: out.append(("amount", r["ticker"], r["qualification_date"], f"feed {_amounts(r):g}, NGX {', '.join(f'{a:g}' for _, a in seen)}"))
            elif state == "not_shown": out.append(("not_shown", r["ticker"], r["qualification_date"], f"{_amounts(r):g}: NGX lists this company's dividends and does not show this one"))
            if state == "agrees":
                for ex, first, last in changed(marks.get(cur(r["ticker"]), []), [ex for ex, _ in seen], _amounts(r)): out.append(("list", r["ticker"], r["qualification_date"], f"for {ex} NGX first printed {first:g}, as in the feed, and now prints {last:g}"))
            for o in rows[i + 1:]:
                if o["qualification_date"] and o.get("currency") == r.get("currency") and _amounts(o) == _amounts(r) and abs((D(o["qualification_date"]) - D(r["qualification_date"])).days) <= 14: out.append(("duplicate", r["ticker"], r["qualification_date"], f"{_amounts(r):g} appears twice, register days {r['qualification_date']} and {o['qualification_date']}"))
    for who, ex, amounts in gaps(feed, marks, current, since):
        near = [r for r in by.get(who, []) if r["qualification_date"] and abs((D(ex) - D(r["qualification_date"])).days) <= 45 and ((r.get("currency") or "NGN") != "NGN" and abs((D(ex) - D(r["qualification_date"])).days) <= 7 or any(agrees(_amounts(r), a) for a in amounts))]
        if near: out.append(("date", who, ex, f"NGX marked it ex-dividend on {ex}; the feed's register day is {near[0]['qualification_date']}"))
        else: out.append(("missing", who, ex, f"NGX shows {', '.join(f'{a:g}' for a in amounts) or 'a dividend'} with ex-dividend day {ex}"))
    for t in sorted({r["ticker"] for r in feed} & set(old_symbols)): out.append(("symbol", t, "", "a dividend is stored under a symbol that has been replaced"))
    return sorted(set(out))


def report(state, why, day, feed, marks, current, since="2024-01-01", old_symbols=()):
    if state != "SOUND": return dict(state=state, why=why, listDay=day, verified=False, action="keep the feed as it is and look again at the next run", findings=[])
    f = findings(feed, marks, current, since, old_symbols); counts = {}
    for k, *_ in f: counts[k] = counts.get(k, 0) + 1
    return dict(state=state, why=why, listDay=day, verified=not f, rows=len(feed), counts=counts, findings=[list(x) for x in f], action="" if not f else "a person looks at the points named; nothing is changed by this check")


def fingerprint(r):
    import hashlib
    return hashlib.sha1(json.dumps([r["state"], r["findings"]], sort_keys=True).encode()).hexdigest()[:12]


def message(r):
    """The note a person gets: a title and plain text."""
    if r["state"] != "SOUND": title = "Dividend Check: NGX's List Could Not Be Used"; body = [f"NGX's daily list is **{r['state'].lower()}**: {r['why']}.", "", "The feed was not checked today. It was not changed."]
    elif not r["findings"]: title = "Dividend Check: All Clear"; body = [f"All {r['rows']} dividends were checked against NGX's list of {r['listDay']}. Nothing to look at."]
    else:
        title = f"Dividend Check: {len(r['findings'])} To Look At"; body = [f"Checked against NGX's list of {r['listDay']}. Nothing was changed."]
        for k, name in KINDS.items():
            mine = [f for f in r["findings"] if f[0] == k]
            if mine: body += ["", f"**{name}**", ""] + [f"- {t}{' (' + d + ')' if d else ''}: {w}" for _, t, d, w in mine]
    return title, "\n".join(body + ["", f"<!-- check:{fingerprint(r)} -->"])


def read_lists(marks, limit=60):
    """The newest list, and the dividend columns brought up to it. (day, newest list or None, marks, usual number of companies)"""
    from .official_lists import _day, files
    have = max((d for v in marks.values() for d, _, k in v if k == "daily"), default="")
    try: every = [j for j in files() if j[1] == "L"]
    except Exception as exc: print("listing failed", repr(exc)[:120]); return "", None, marks, 0
    lists = [j for j in every if j[0] > have][-limit:] or every[-1:]; lists = sorted({*lists, *every[-3:]}); day, got, sizes = "", None, []
    for j in lists:
        try: d, _, g, info = _day(j)
        except Exception as exc: d, g, info = j[0], None, repr(exc)[:80]
        print("LIST", d, len(g) if g else 0, info, flush=True); day, got = d, g
        if g and len(g) >= 100 and (not sizes or len(g) >= FEWEST * max(sizes)): sizes.append(len(g)); marks = add_day(marks, d, g)
    return day, got, marks, sorted(sizes)[len(sizes) // 2] if sizes else 0


def load():
    marks = json.loads((ROOT / "data/official/list_dates.json").read_text(encoding="utf-8")); p = ROOT / "docs/dividends.csv"
    closed = json.loads((ROOT / "data/ngx_calendar.json").read_text(encoding="utf-8")); closed = {h["date"] if isinstance(h, dict) else h for v in closed.values() if isinstance(v, list) for h in v if isinstance(h, (dict, str))} | {k for v in closed.values() if isinstance(v, dict) for k in v}
    return marks, list(csv.DictReader(p.open(encoding="utf-8-sig"))), closed


def _due(feed, current): return [(current.get(r["ticker"], r["ticker"]), (D(r["qualification_date"]) + timedelta(1)).isoformat()) for r in feed if r["qualification_date"] and (r.get("currency") or "NGN") == "NGN"]


def update():
    """Run by the publishing job before the collector: keeps the saved dividend columns current. A list that is not sound changes nothing."""
    from .share_actions import _current
    from . import weekly_list
    try: weekly_list.update()
    except Exception as exc: print("WEEKLY reports could not be read", repr(exc)[:120])      # the daily list is still worth having
    marks, feed, closed = load(); day, got, new, usual = read_lists(marks); state, why = judge(day, got, date.today().isoformat(), usual, closed, _due(feed, _current()))
    print("LISTS", state, why, day)
    if state == "SOUND" and new != marks: (ROOT / "data/official/list_dates.json").write_text("{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(new.items())) + "\n}\n", encoding="utf-8")


def main():
    if "--update-lists" in sys.argv: return update()
    from .share_actions import _current
    from .symbol_changes import symbol_map
    from .weekly_list import joined
    marks, feed, closed = load(); current = _current(); today = date.today().isoformat(); day, got, marks, usual = read_lists(marks)
    state, why = judge(day, got, today, usual, closed, _due(feed, current)); r = report(state, why, day, feed, joined(marks), current, old_symbols=symbol_map())
    title, body = message(r); out = Path(sys.argv[1]); out.write_text(json.dumps(dict(r, title=title, body=body, fingerprint=fingerprint(r)), indent=1, ensure_ascii=False), encoding="utf-8")
    print("REPORT", json.dumps(r, ensure_ascii=False)); print(title); print(body)


if __name__ == "__main__": main()
