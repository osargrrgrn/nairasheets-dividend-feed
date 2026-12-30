"""Step 4: test every action against the exchange's own daily record of how many shares each company has in issue, and its own list of bonus ("ex-scrip") days.

This record is independent of the notices the actions were read from. It answers three questions a notice cannot:
    was it carried out?        the count moved by exactly this ratio
    when did it start?         the first day the new count was printed
    did it never happen?       the count was printed for more than a year and never moved

What it does NOT say is that any investor was given shares. The exchange raises its count on the ex date, often before the shareholders vote, and has done so for
bonuses that were later refused. So for a bonus it supports an ESTIMATE only, and a later cancellation always wins. For a reconstruction the old shares stop
existing for everyone on that day, so the count is proof that it was done.

Nothing here knows a company. A price is never used.
"""
from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta

DONE_WITHIN = 400       # days after an announcement in which a bonus or reconstruction is looked for
SETTLED = 180           # days a listing must stand, with nothing against it, before the listing alone stands in for a missing resolution


def _d(s):
    try: return date.fromisoformat(s)
    except (TypeError, ValueError): return None


def factor(kind, ratio): return (ratio[0] + ratio[1]) / ratio[1] if kind == "BONUS" else ratio[0] / ratio[1]


def changes(seq): return [(b[0], a[1], b[1]) for a, b in zip(seq, seq[1:])]


def owner_by_count(counts):
    """{share count: company}, for counts only one company ever had. Round numbers are shared by many and prove nothing."""
    seen = defaultdict(set)
    for who, seq in counts.items():
        for _, n in seq:
            if n % 100_000: seen[n].add(who)
    return {n: next(iter(w)) for n, w in seen.items() if len(w) == 1}


def name_by_count(rows, counts, known):
    """A statement whose company name was misread, but which prints the company's exact number of shares, belongs to the company with that number."""
    owner = owner_by_count(counts)
    for r in rows:
        if r.get("ticker") in known: continue
        hit = {owner[n] for n in (r.get("before"), r.get("after")) if n in owner}
        if len(hit) == 1: r["ticker"] = r["key"] = next(iter(hit)); r["named_by"] = "share_count"
    return rows


def bonus_days(marks):
    """{company: sorted ex-scrip days the exchange printed}"""
    return {w: sorted({v["exScrip"] for _, v, _ in seq if v.get("exScrip")}) for w, seq in marks.items()}


def _start(a): return a["qualificationDate"] or a["exDate"] or a["effectiveDate"] or a["closureDate"] or min(e["filed"] for e in a["evidence"])


def _match(a, seq):
    """(day, before, after, how) of the change that carries this action out, or None."""
    if not a["ratio"]:
        # a reconstruction announced without its ratio: a fall by an exact whole number, soon after, is the ratio
        if a["kind"] != "SPLIT": return None
        s = _d(_start(a))
        for day, p, n in changes(seq):
            k = round(p / n)
            if n < p and k >= 2 and abs(p / n - k) < 1e-6 * k and -20 <= (_d(day) - s).days <= 200: return day, p, n, "whole_number"
        return None
    f = factor(a["kind"], a["ratio"]); s = _d(_start(a)); dated = bool(a["qualificationDate"] or a["exDate"] or a["effectiveDate"]); best = None
    for day, p, n in changes(seq):
        gap = (_d(day) - s).days
        if not (-20 if dated else -60) <= gap <= (120 if dated else DONE_WITHIN): continue
        exact = abs(n / p / f - 1) <= (5e-3 if f < 0.7 else 2e-4)
        stated = a.get("sharesAfter") and abs(n - a["sharesAfter"]) <= 2 and (n < p) == (a["kind"] == "SPLIT" and f < 1)
        same_day = a["kind"] == "BONUS" and a["exDate"] and a["exchangePriceMatches"] is not False and a["exchangeAdjusted"] and 0 <= (_d(day) - _d(a["exDate"])).days <= 4 and n > p
        how = "ratio" if exact else "stated_count" if stated else "same_day" if same_day else ""
        if how and (best is None or (["ratio", "stated_count", "same_day"].index(how), abs(gap)) < best[0]): best = ((["ratio", "stated_count", "same_day"].index(how), abs(gap)), (day, p, n, how))
    return best and best[1]


def apply(actions, counts, marks, last_day):
    """Adds the exchange's record to each action, settles what it settles, and returns (actions, leads). A lead is a bonus or reconstruction the exchange's record shows and no
    document we have speaks of: something to look for, never an action."""
    ex = bonus_days(marks); end = _d(last_day); used = set()
    for a in actions:
        seq = counts.get(a["issuer"], []); days = ex.get(a["issuer"], []); hold = set(a["hold"]); m = _match(a, seq); s = _d(_start(a))
        a["record"] = None; a["qualificationFrom"] = "notice" if a["qualificationDate"] else ""
        if m and not a["ratio"]: a["ratio"] = [1, round(m[1] / m[2])]; a["ratioFrom"] = "exchange_share_count"; hold.discard("ratio_not_stated")
        at = s if a["qualificationDate"] or a["exDate"] else _d(m[0]) if m else None
        near = [x for x in days if a["kind"] == "BONUS" and at and -4 <= (_d(x) - at).days <= 14]
        mark = near[0] if near else ""
        if m: used.add((a["issuer"], m[0])); a["record"] = dict(day=m[0], before=m[1], after=m[2], how=m[3], exScrip=mark)
        elif mark: a["record"] = dict(day=mark, before=None, after=None, how="ex_scrip_list", exScrip=mark)
        if mark: used.add((a["issuer"], mark))
        if a["kind"] == "SPLIT" and m and a["status"] != "CANCELLED":
            if not a["effectiveDate"]: a["effectiveDate"] = m[0]; a["effectiveFrom"] = "exchange_share_count"
            a["status"] = "COMPLETED"; hold.discard("effective_date_missing"); a["approvalFrom"] = a["approvalFrom"] or "exchange_listing"
        if a["kind"] == "BONUS" and a["record"]:
            day = a["record"]["day"]; q = a["qualificationDate"]
            if q and "dates_disagree" in hold and m and 0 < (_d(m[0]) - _d(q)).days <= 5: a["exDate"] = ""; hold.discard("dates_disagree")
            if not q and "qualification_date_missing" in hold:
                # whoever bought before the first ex day was entitled. Two of the exchange's own records must agree on that day
                two = [x for x in {a["exDate"], mark, m[0] if m else ""} if x]
                if len(two) >= 1 and sum(bool(x) for x in (a["exDate"], mark, m)) >= 2 and max(_d(x) for x in two) - min(_d(x) for x in two) <= timedelta(days=4):
                    a["exDate"] = mark or a["exDate"] or m[0]; a["qualificationFrom"] = "ex_date"; hold.discard("qualification_date_missing")
            if not a["listingDate"]: a["listingDate"] = day; a["listingFrom"] = "exchange_share_count" if m else "exchange_official_list"
            if a["status"] == "ANNOUNCED" and (end - _d(day)).days >= SETTLED: a["status"] = "APPROVED"; a["approvalFrom"] = "exchange_listing"
        a["hold"] = sorted(hold)
    for a in actions:
        a["outcome"] = ""
        seq = counts.get(a["issuer"], []); s = _d(_start(a))
        if a["kind"] == "SPLIT" and a["status"] == "COMPLETED" and not a["record"] and seq and _d(seq[0][0]) <= s and (end - s).days > SETTLED and not any(abs(n / p - 1) > 0.02 and -30 <= (_d(d) - s).days <= SETTLED for d, p, n in changes(seq)): a["outcome"] = "SHARES_UNCHANGED"
        if a["record"] or a["status"] in ("CANCELLED", "COMPLETED"): continue
        later = [b for b in actions if b is not a and b["issuer"] == a["issuer"] and b["kind"] == "SPLIT" and b["status"] == "COMPLETED" and b["ratio"] == a["ratio"] and 0 <= (_d(_start(b)) - s).days <= 600]
        if a["kind"] == "SPLIT" and later: a["outcome"] = "SAME_EVENT"; continue
        other = [b for b in actions if b is not a and b["issuer"] == a["issuer"] and b["kind"] == a["kind"] and b["record"] and abs((_d(_start(b)) - s).days) <= 270 and not a["exDate"]]
        if other: a["outcome"] = "SUPERSEDED"
        elif seq and _d(seq[0][0]) <= s and (end - s).days > DONE_WITHIN and not a["exDate"] and not a["listingDate"]: a["outcome"] = "NEVER_LISTED"
    leads = []
    for who, seq in sorted(counts.items()):
        for day, p, n in changes(seq):
            if (who, day) in used or abs(n / p - 1) < 1e-4: continue
            mark = [x for x in ex.get(who, []) if abs((_d(x) - _d(day)).days) <= 4 and (who, x) not in used]
            if mark: leads.append(dict(issuer=who, kind="BONUS", day=mark[0], before=p, after=n, factor=round(n / p, 6))); used.add((who, mark[0]))
            elif n < p / 1.5: leads.append(dict(issuer=who, kind="SPLIT", day=day, before=p, after=n, factor=round(n / p, 6)))
    for who, days in sorted(ex.items()):
        for x in days:
            if (who, x) not in used: leads.append(dict(issuer=who, kind="BONUS", day=x, before=None, after=None, factor=None))
    return actions, leads


def with_accounts(actions, accounts):
    """Audited accounts filed after the change that print the new number of shares, or the number of bonus shares issued. The company really issued them; which holder got them is still not said."""
    for a in actions:
        p = accounts.get(a["issuer"], {}).get(a["record"]["day"]) if a.get("record") else None
        a["auditedAccounts"] = p and dict(p)
    return actions


def from_history(leads, history):
    """Bonuses from before the exchange's notices are online. Two official papers are joined: the exchange's list gives the ex day, the company's own share capital history gives the ratio.
    Only when that year has one ex day and one ratio. Returns (actions, leads left)."""
    acts, left = [], []; per = defaultdict(set)
    for l in leads: per[(l["issuer"], l["day"][:4])].add(l["day"])
    for l in leads:
        y = l["day"][:4]; rows = [h for h in history.get(l["issuer"], []) if str(h["year"]) == y]
        if l["kind"] != "BONUS" or l["factor"] or len(rows) != 1 or len(per[(l["issuer"], y)]) != 1: left.append(l); continue
        h = rows[0]
        acts.append(dict(issuer=l["issuer"], has_symbol=True, kind="BONUS", ratio=h["ratio"], status="APPROVED", qualificationDate="", qualificationFrom="ex_date", exDate=l["day"], closureDate="", listingDate=l["day"], listingFrom="exchange_official_list", listingDates=[],
                         creditDate="", creditConfirmedBy="", refusedByRegulator=False, effectiveDate="", sharesBefore=None, sharesAfter=None, fractions="", exchangeAdjusted=False, exchangePriceMatches=None, approvalFrom="audited_accounts", ratiosSeen=[], qualificationDatesSeen=[], hold=[],
                         pendingCredit=True, record=dict(day=l["day"], before=None, after=None, how="ex_scrip_list", exScrip=l["day"]), outcome="", auditedAccounts=dict(count=False, issued=True, documents=h["documents"]),
                         evidence=[dict(role="share_capital_history", stated="%d for %d" % tuple(h["ratio"]), anchor=l["day"], filed="", name=h["documents"][0], url="", quote=h["words"])]))
    return acts, left


def stage(a, last=""):
    """One plain word for where an action stands. CONFIRMED is only for what is true of every holder; a bonus the exchange listed is ESTIMATED."""
    if a["status"] == "CANCELLED": return "CANCELLED"
    if a["outcome"]: return a["outcome"]
    if a["hold"]: return "UNRESOLVED"
    if a["status"] == "COMPLETED": return "CONFIRMED"
    if a["kind"] == "BONUS" and a["listingDate"] and a["status"] == "APPROVED": return "ESTIMATED"
    if a["kind"] == "BONUS" and a["listingDate"]: return "LISTED_NOT_YET_APPROVED"
    if last and (_d(last) - _d(_start(a))).days > DONE_WITHIN: return "NO_RECORD_OF_COMPLETION"
    return "APPROVED_NOT_LISTED" if a["status"] == "APPROVED" else "PROPOSED"
