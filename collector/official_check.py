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
