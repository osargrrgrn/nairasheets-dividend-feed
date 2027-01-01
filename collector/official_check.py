"""A second opinion on every dividend, from a source the collector does not read dividends from: the exchange's daily list prints, for each company, the last
ex-dividend day and the amount. A dividend that disagrees with it is held for a person. Agreement publishes nothing by itself, and a dividend the list does not
cover (funds, very recent days) is left as it is.
"""
import json
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path

SHOWN = ("daily", "weekly")      # the exchange's daily list, and what only its weekly reports show
LIST = Path(__file__).resolve().parent.parent / "data" / "official" / "list_dates.json"


@lru_cache(None)
def _list():
    from .weekly_list import joined
    try: return joined(json.loads(LIST.read_text(encoding="utf-8")))
    except FileNotFoundError: return joined({})


def _amount(v):
    try: return float(str(v).replace(",", ""))
    except ValueError: return None


def listed_amounts(symbol, qualification, marks=None):
    """[(ex day, {amounts})] the exchange printed for the days on which this dividend's shares can have gone ex."""
    try: q = date.fromisoformat(qualification)
    except (TypeError, ValueError): return []
    got = defaultdict(set)
    for _, v, kind in (marks if marks is not None else _list()).get(symbol, []):
        if kind not in SHOWN or not v.get("exDiv") or not -2 <= (date.fromisoformat(v["exDiv"]) - q).days <= 7: continue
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
        if kind not in SHOWN or not v.get("exDiv"): continue
        for f in ("final", "interim"):
            a = _amount(v.get(f))
            if a: got.setdefault(v["exDiv"], a)
    return sorted(got.items())


def agrees(stated, listed): return abs(stated - listed) <= 0.0051


def exchange_state(event, marks=None, current=None):
    """What the exchange's list says about one dividend today:
    agrees        the same amount on the ex-dividend day that follows the register day
    differs       another amount on that day
    foreign       paid in another currency; the list prints a naira equivalent, so only the day can be compared
    not_yet       the ex-dividend day is later than the newest list
    not_shown     the list has passed that day, carries this company's dividends, and shows none there
    not_covered   the list never carries dividends for this security (funds, several smaller boards)"""
    marks = marks if marks is not None else _list()
    if current is None:
        from .share_actions import _current
        current = _current()
    seq = marks.get(current.get(event["ticker"].upper(), event["ticker"].upper()), []); q = _day(event.get("qualification_date"))
    newest = max((d for v in marks.values() for d, _, k in v if k == "daily"), default="")
    if not q: return "no_register_day"
    seen = [x for x in listed_amounts("X", event["qualification_date"], {"X": seq}) if x[1]]
    if seen:
        if (event.get("currency") or "NGN").upper() != "NGN": return "foreign"
        return "agrees" if any(agrees(float(event["dividend_per_share"]), a) for _, s in seen for a in s) else "differs"
    if q.isoformat() >= newest: return "not_yet"
    recent = [ex for ex, _ in listed_dividends("X", {"X": seq}) if (q - _day(ex)).days < 1100]
    return "not_shown" if recent else "not_covered"


REGISTER_DAYS = 5          # the list's ex-dividend day follows the register day by a trading day or two; a weekend and a holiday can make it five
SAME_DIVIDEND_DAYS = (-150, 130)      # when papers about one dividend are filed, counted from its ex-dividend day


def _near(r, ex):
    """How one document fits an ex-dividend day: "register" when it gives the register day, "pay" when only its payment day fits, "filed" when it gives no day at all."""
    q, p, f = _day(r.get("qualification_date")), _day(r.get("payment_date")), _day(r.get("filed")); e = _day(ex)
    if q: return "register" if 0 <= (e - q).days <= REGISTER_DAYS else ""
    if p: return "pay" if 0 <= (p - e).days <= 100 else ""
    from .reconcile import is_shareholder_approval
    if f and is_shareholder_approval(r) and (e - f).days > 21: return ""      # members vote on a dividend after its register day, or only just before it
    return "filed" if f and SAME_DIVIDEND_DAYS[0] <= (f - e).days <= SAME_DIVIDEND_DAYS[1] else ""


def _same_but_day(h, marks, current, papers):
    """The exchange shows this very amount within a week of the register day, but on a day that does not fit it, while two or more of the company's papers state that register day and none another. The exchange confirms the dividend; the company knows its register day."""
    q = _day(h["qualification_date"]); seq = marks.get(current.get(h["ticker"].upper(), h["ticker"].upper()), [])
    close = any(agrees(float(h["dividend_per_share"]), a) and abs((_day(ex) - q).days) <= 7 for ex, a in listed_dividends("X", {"X": seq}))
    said = [r for r in papers if r["dividend_per_share"] > 0 and abs(r["dividend_per_share"] - float(h["dividend_per_share"])) < 1e-6 and _day(r["qualification_date"]) and abs((_day(r["qualification_date"]) - q).days) <= 30]
    return close and len({r["source_url"] for r in said}) >= 2 and {r["qualification_date"] for r in said} == {h["qualification_date"]}


def settle(readings, published, held, marks=None, current=None, open_days=None, since="", list_only=False, accounts=None):
    """Use the list to finish what the documents leave open. Returns (complete, payment_open, still_held).

    For each ex-dividend day and amount on the list that no published dividend covers, the company's own documents are looked up: those stating this amount, and those
    giving this register day. Then
      - a document states the amount: the dividend has two official sources. Its register day is the one the documents give, or the last trading day before the ex day
      - the payment day comes from documents only, by the same rules as everywhere else. If they give none, or contradict each other, it stays open
      - no document states the amount: nothing is recovered, unless `list_only` is set, and then the record says that only the exchange's list supports it
    A document without a date that could belong to two dividends of the same amount is not used."""
    from .accounts_evidence import load, supporting
    from .assemble import KEEP, settle_date, settle_status, build
    accounts = load() if accounts is None else accounts
    marks = marks if marks is not None else _list()
    if current is None:
        from .share_actions import _current
        current = _current()
    who = lambda t: current.get((t or "").upper(), (t or "").upper()); by, have = defaultdict(list), defaultdict(list); complete, waiting, used = [], [], set()
    for r in readings: by[who(r["ticker"])].append(r)
    for e in published: have[who(e["ticker"])].append(e)
    for symbol in sorted(marks):
        days = [(ex, a) for ex, a in listed_dividends(symbol, marks) if ex >= since]
        for ex, amount in days:
            near = [e for e in have[symbol] if _day(e["qualification_date"]) and -2 <= (_day(ex) - _day(e["qualification_date"])).days <= 7]
            if any(e["currency"] != "NGN" or agrees(e["dividend_per_share"], amount) for e in near) or agrees(sum(e["dividend_per_share"] for e in near), amount): continue
            stating, dating = [], []
            for r in by[symbol]:
                fit = _near(r, ex)
                if not fit: continue
                if r["dividend_per_share"] > 0:
                    if r["currency"] != "NGN": continue
                    if agrees(r["dividend_per_share"], amount):
                        if fit != "register" and any(o != ex and agrees(a, amount) and _near(r, o) for o, a in days): continue      # it may be about another dividend of the same amount
                        stating.append(r)
                    elif fit == "register": dating.append(r)      # same register day, another amount: its days count, its amount was corrected by the others
                elif fit == "register": dating.append(r)
            if any((r.get("status") or "") == "cancelled" or (r.get("revision") or {}).get("cancelled") for r in stating + dating): continue
            # the notice is damaged or missing, but the audited accounts for that year say this amount was paid: they prove the amount, the list proves the day
            audited = [] if stating else [x for x in supporting(accounts, symbol, ex, amount) if x.get("audited")]
            if not stating and not audited and not list_only: continue
            papers = stating + dating; said = sorted({r["qualification_date"] for r in papers if r["qualification_date"] and 0 < (_day(ex) - _day(r["qualification_date"])).days <= REGISTER_DAYS and not any(u.startswith("qualification_date: ") and "also the payment" in u for u in r["unverified"])})
            base = build(sorted(stating, key=lambda r: r["source_url"])) if stating else {k: "" for k in KEEP}
            exact = sorted({r["dividend_per_share"] for r in stating}); e = {k: base.get(k, "") for k in KEEP}; doubts = list(base.get("unverified") or [])
            e.update(ticker=(stating or dating or [{"ticker": symbol}])[0]["ticker"], company=(stating or dating or [{"company": ""}])[0].get("company", ""), currency="NGN", dividend_per_share=exact[0] if len(exact) == 1 else amount,
                     qualification_date=said[-1] if said else day_before(ex, open_days), ex_dividend_date=ex, qualification_basis="document" if said else "ex_dividend_day",
                     evidence="documents_and_exchange_list" if stating else "audited_accounts_and_exchange_list" if audited else "exchange_list", exchange_check="agrees", settled=doubts, unverified=[], confidence="medium",
                     documents=sorted({r["source_url"] for r in papers} | {x["url"] for x in audited}))
            if audited: e.update(source_url=audited[0]["url"], source_title=audited[0]["document"].rsplit(".", 1)[0].replace("_", " "))
            if not stating: e.update(dividend_type="dividend", status="declared")
            else: e["status"] = settle_status(papers)      # an ex-dividend day comes before the members vote, so it never turns "proposed" into "declared"
            mates = {u for h in held if who(h["ticker"]) == symbol and {r["source_url"] for r in stating} & {*h.get("documents", [])} for u in h["documents"]}      # papers already shown to be about the same dividend
            pay = [dict(r, unverified=[u for u in r["unverified"] if u.startswith("payment_date")]) for r in papers + [r for r in by[symbol] if r["source_url"] in mates and not any(r is x for x in papers)] if _day(r["payment_date"]) and 0 <= (_day(r["payment_date"]) - _day(ex)).days <= 150]
            value, why = settle_date("payment_date", pay, by[symbol]) if pay else ("", "payment_date: no document states it")
            if value and not why: e["payment_date"] = value; e["payment_basis"] = "document"; complete.append(e)
            else: e["payment_date"] = ""; e["payment_basis"] = "not_established"; e["payment_note"] = why; waiting.append(e)
            used |= {(symbol, ex, amount)}; have[symbol].append(e)
    done = defaultdict(list)
    for e in complete + waiting: done[who(e["ticker"])].append(e)
    left = []
    for h in held:      # a held dividend that is now settled is not asked about again
        if any(agrees(h["dividend_per_share"], e["dividend_per_share"]) and h["currency"] == "NGN" and (({*h.get("documents", [])} & {*e["documents"]}) or h["qualification_date"] and h["qualification_date"] == e["qualification_date"]) for e in done[who(h["ticker"])]): continue
        # Amount and register day are clear and only the payment day is not. The entitlement stands unless the list, which carries this company, does not show it.
        q = h.get("qualification_date"); doubts = h.get("unverified") or []
        if q and q >= since and doubts and all(d.startswith("payment_date:") for d in doubts) and (exchange_state(h, marks, current) in ("not_covered", "not_yet") or _same_but_day(h, marks, current, by[who(h["ticker"])])):
            waiting.append(dict(h, payment_date="", payment_basis="not_established", payment_note="; ".join(doubts), qualification_basis="document", ex_dividend_date="", evidence="documents", exchange_check=exchange_state(h, marks, current), settled=[], unverified=[], confidence="medium")); continue
        left.append(h)
    return complete, waiting, left
