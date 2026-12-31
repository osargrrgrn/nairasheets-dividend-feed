"""A second opinion on every dividend, from a source the collector does not read dividends from: the exchange's daily list prints, for each company, the last
ex-dividend day and the amount. A dividend that disagrees with it is held for a person. Agreement publishes nothing by itself, and a dividend the list does not
cover (funds, very recent days) is left as it is.
"""
import json
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent / "data" / "official" / "list_dates.json"


@lru_cache(None)
def _list():
    try: return json.loads(LIST.read_text(encoding="utf-8"))
    except FileNotFoundError: return {}


def _amount(v):
    try: return float(str(v).replace(",", ""))
    except ValueError: return None


def listed_amounts(symbol, qualification, marks=None):
    """[(ex day, {amounts})] the exchange printed for the days on which this dividend's shares can have gone ex."""
    try: q = date.fromisoformat(qualification)
    except (TypeError, ValueError): return []
    got = defaultdict(set)
    for _, v, kind in (marks if marks is not None else _list()).get(symbol, []):
        if kind != "daily" or not v.get("exDiv") or not -2 <= (date.fromisoformat(v["exDiv"]) - q).days <= 7: continue
        got[v["exDiv"]] |= {a for a in (_amount(v.get("final")), _amount(v.get("interim"))) if a}
    return sorted(got.items())


def disagree(events, marks=None, current=None):
    """{index: reason}. Two dividends of one day (an interim and a special) may be printed as one amount, so their sum is accepted too. The list prints two decimals and naira only."""
    if current is None:
        from .share_actions import _current
        current = _current()
    days = defaultdict(list); out = {}
    for i, e in enumerate(events): days[(current.get(e["ticker"].upper(), e["ticker"].upper()), e["qualification_date"])].append(i)
    for (symbol, q), idx in days.items():
        seen = [x for x in listed_amounts(symbol, q, marks) if x[1]]
        if not seen: continue
        amounts = {a for _, s in seen for a in s}; total = sum(events[i]["dividend_per_share"] for i in idx); near = lambda v: any(abs(v - a) <= 0.0051 for a in amounts)
        if any(near(events[i]["dividend_per_share"]) for i in idx): continue      # the list has room for one amount a day: once it has named one dividend, it says nothing about a second one of the same day
        for i in idx:
            if (events[i]["currency"] or "NGN").upper() != "NGN" or near(total): continue
            out[i] = f"dividend_per_share: the exchange's daily list shows {', '.join('%g' % a for a in sorted(amounts))} for the ex-dividend day {seen[0][0]}"
    return out


# ---- the list as evidence -----------------------------------------------------------------------------------------------------------------------
def _day(v):
    try: return date.fromisoformat(v)
    except (TypeError, ValueError): return None


def day_before(ex, open_days=None):
    """The last trading day before the ex-dividend day: whoever held at its close is on the register. Taken from the exchange's own trading days when given."""
    from datetime import timedelta
    d = _day(ex) - timedelta(1)
    while d.weekday() >= 5 or (open_days is not None and min(open_days) <= d.isoformat() <= max(open_days) and d.isoformat() not in open_days): d -= timedelta(1)
    return d.isoformat()


def listed_dividends(symbol, marks=None):
    """[(ex day, amount)] for each ex-dividend day on the daily list, once, however many days it was repeated."""
    got = {}
    for _, v, kind in (marks if marks is not None else _list()).get(symbol, []):
        if kind != "daily" or not v.get("exDiv"): continue
        for f in ("final", "interim"):
            a = _amount(v.get(f))
            if a: got.setdefault(v["exDiv"], a)
    return sorted(got.items())


def agrees(stated, listed): return abs(stated - listed) <= 0.0051


def support(event, marks=None, current=None, open_days=None):
    """What the exchange's list adds to one held dividend, or None.

    Only when exactly one ex-dividend day on the list has this amount and fits every date the documents give. The amount then has two official sources and the
    register day is known. The payment date is never taken from the list: it does not print one."""
    if current is None:
        from .share_actions import _current
        current = _current()
    if (event.get("currency") or "NGN").upper() != "NGN" or event.get("status") == "cancelled" or any(w.startswith("status:") for w in event.get("unverified") or []): return None
    q, p = _day(event.get("qualification_date")), _day(event.get("payment_date")); told = [_day(x) for x in event.get("stated_qualifications") or []]; filed = _day(event.get("filed"))
    fits = []
    for ex, a in listed_dividends(current.get(event["ticker"].upper(), event["ticker"].upper()), marks):
        if not agrees(event["dividend_per_share"], a): continue
        e = _day(ex)
        if q and not 0 < (e - q).days <= 5: continue
        if not q and told and not any(0 < (e - t).days <= 5 for t in told): continue
        if not q and not told and not filed and not p: continue
        if p and not 0 <= (p - e).days <= 200 and not (q and 0 < (e - q).days <= 5): continue
        if not (q or told) and filed and not -120 <= (e - filed).days <= 150: continue
        fits.append(ex)
    if len(fits) != 1: return None
    stated = [t for t in ([q] if q else told) if 0 < (_day(fits[0]) - t).days <= 5]
    return dict(ex=fits[0], qualification=max(stated).isoformat() if stated else day_before(fits[0], open_days), basis="document" if stated else "ex_dividend_day")


SETTLED_BY_LIST = ("dividend_per_share:", "qualification_date:", "source:", "feed: date_before")


def recover(held, marks=None, current=None, open_days=None):
    """(complete, payment_open, still_held). A held dividend the list confirms is released: complete when the documents settle its payment day, otherwise with the
    payment day left open. What was in doubt and what settled it is kept on the record."""
    complete, waiting, left = [], [], []
    for e in held:
        s = support(e, marks, current, open_days)
        if not s: left.append(e); continue
        r = dict(e); doubts = list(e.get("unverified") or []); r["qualification_date"] = s["qualification"]; r["ex_dividend_date"] = s["ex"]; r["qualification_basis"] = s["basis"]; r["exchange_check"] = "agrees"
        p = _day(e.get("payment_date")); wait = (p - _day(s["ex"])).days if p else None
        good = p and 0 <= wait <= 150 and not any(d.startswith("payment_date:") for d in doubts)
        r["settled"] = doubts; r["unverified"] = []; r["confidence"] = "medium"
        if good: complete.append(r)
        else: r["payment_date"] = ""; r["payment_basis"] = "not_established"; waiting.append(r)
    return complete, waiting, left
