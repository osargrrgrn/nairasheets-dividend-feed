"""Draft: puts the old results forms next to the dividends proved by notices. python3 -m collector.historic_merge OUTFOLDER   (reads historical_dividends.csv and dividend_forms.csv, writes historical_all.csv)

A form is a proposal. It adds the days a notice leaves out, and it never overrules a day a notice states. Alone it is listed as "proposed_form": what was proposed, not that it was paid.
Two forms of one company with one amount are one dividend; where they give different days, those days stay empty."""
import csv
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import unquote


from .historic_forms import open_day


def gap(a, b): return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
def alike(a, b): return a == b or open_day(a) == open_day(b)
def when(r): return r.get("qualification_date") or r.get("payment_date") or r.get("filed") or ""


def one_form(forms):
    """The forms with every dividend once."""
    out = []
    for f in sorted(forms, key=lambda f: (f["ticker"], when(f), f.get("qualification_from") != "stated")):
        twin = next((o for o in out if o["ticker"] == f["ticker"] and float(o["dividend_per_share"]) == float(f["dividend_per_share"]) and when(o) and when(f) and gap(when(o), when(f)) <= 60), None)
        if not twin: out.append({**f, "clash": set()}); continue
        for k in ("qualification_date", "payment_date"):
            if not f[k] or f[k] == twin[k]: continue
            stated = k == "qualification_date" and twin[k] and twin["qualification_from"] != f["qualification_from"]
            if not twin[k] or stated and f["qualification_from"] == "stated": twin[k] = f[k]
            elif not stated: twin["clash"].add(k)
            if k == "qualification_date" and f["qualification_from"] == "stated": twin["qualification_from"] = "stated"
    for o in out:
        for k in o.pop("clash"): o[k] = ""
        if not o["qualification_date"]: o["qualification_from"] = ""
    return out


def use(r):
    """What a record may be used for. Only "entitlement" may ever be counted as dividend income; the others are shown and never added up.
    estimate: the qualification day was worked out from the closing of the register. proposal: nobody has shown it was approved. amount_only: no day."""
    if r["proof"] == "proposed_form": return "proposal"
    if r["proof"] == "disputed": return "unresolved"
    if not r["qualification_date"]: return "amount_only"
    return "estimate" if r["qualification_from"] == "derived" else "entitlement"


def merge(rows, forms):
    rows = [dict(r, qualification_from="stated" if r["qualification_date"] else "") for r in rows]; notes = Counter()
    for f in one_form(forms):
        d = when(f)
        if not d: notes["form without a day"] += 1; continue
        same = [r for r in rows if r["ticker"] == f["ticker"] and r["currency"] == "NGN" and abs(float(r["dividend_per_share"]) - float(f["dividend_per_share"])) < 1e-6 and when(r) and gap(when(r), d) <= 150]
        if len(same) > 1: notes["fits several"] += 1; continue
        if not same:
            notes["new"] += 1; rows.append({k: "" for k in rows[0]} | dict(ticker=f["ticker"], dividend_per_share=float(f["dividend_per_share"]), currency="NGN", qualification_date=f["qualification_date"], qualification_from=f["qualification_from"], payment_date=f["payment_date"], proof="proposed_form", documents=1, tax="unsaid", source_url=f["source_url"], note="from the exchange's results form; approval and payment not seen")); continue
        r = same[0]; filled = [k for k in ("qualification_date", "payment_date") if not r[k] and f[k]]; differ = [k for k in ("qualification_date", "payment_date") if r[k] and f[k] and r[k] != f[k] and not (k == "qualification_date" and f["qualification_from"] == "derived")]
        if differ: notes["another day than the notice"] += 1; r["note"] = "; ".join(x for x in (r["note"], "the results form gives " + ", ".join(f"{k} {f[k]}" for k in differ)) if x); continue
        if "payment_date" in filled and "disagree" in r["note"]: filled.remove("payment_date")
        for k in filled: r[k] = f[k]
        if "qualification_date" in filled: r["qualification_from"] = f["qualification_from"]
        if filled: notes["days added"] += 1; r["proof"] = "notice_and_form"; r["documents"] = int(r["documents"] or 1) + 1
        else: notes["agrees"] += 1; r["documents"] = int(r["documents"] or 1) + 1
    for r in rows: r["use"] = use(r)
    return sorted(rows, key=lambda r: (r["ticker"], when(r))), notes


def same_dividend(r, l, most=200):
    """Is a list's entry the dividend of this paper? Like is compared with like: qualification day with qualification day (15 days), payment day with payment day (15 days). Only when the two have no day of the same
    kind is one held against the other: a payment comes up to 200 days after the register closes, never before. A paper with no day at all is placed by the day it was filed."""
    rq, rp, lq, lp = r["qualification_date"], r["payment_date"], l["qualification_date"], l["payment_date"]
    if rq and lq: return gap(rq, lq) <= 15
    if rp and lp: return gap(rp, lp) <= 15
    if not lq and not lp: return when(r)[:4] == l["year"]
    after = lambda q, p: 0 <= (date.fromisoformat(p) - date.fromisoformat(q)).days <= most
    if rq and lp: return after(rq, lp)
    if lq and rp: return after(lq, rp)
    return bool(r["filed"]) and -60 <= (date.fromisoformat(lq or lp) - date.fromisoformat(r["filed"])).days <= 200      # some papers are filed after the day itself


def settle(row, held):
    """A dividend only the exchange's list shows, and a company paper that was held back because one of its fields was unclear. Where both are the same dividend, each settles the other:
    the list prints two decimals, so a paper's exact amount that rounds to it is the amount (1.5 kobo is printed as 0.02); and a payment day the paper states without a warning is the payment day.
    Papers that name two amounts, or whose qualification day is another one, settle nothing."""
    a = float(row["dividend_per_share"]); q = row["qualification_date"]; fit = []; named = set(); whole = row["proof"] == "exchange_list"
    for e in held:
        unsure = " ".join(e.get("unverified") or []); b = float(e["dividend_per_share"])
        if e["ticker"] != row["ticker"] or e["currency"] != "NGN" or "competing amounts" in unsure or "different amounts" in unsure or not q or abs(a - b) > (0.005 + 1e-9 if whole else 1e-6): continue
        days = [e.get("qualification_date"), *re.findall(r"(20\d\d-\d\d-\d\d)", next((u for u in e.get("unverified") or [] if u.startswith("qualification_date")), ""))]
        hit = [d for d in days if d and alike(d, q)]
        if hit: fit.append(e); named.update(hit)
    if not fit or len({float(e["dividend_per_share"]) for e in fit}) > 1: return False
    exact = float(fit[0]["dividend_per_share"]); pays = {e["payment_date"] for e in fit if e.get("payment_date") and not any(u.startswith("payment_date") for u in e.get("unverified") or [])}
    if q not in named: row["qualification_date"] = q = min(named)      # the company's day, when it named a day the exchange was closed
    row["dividend_per_share"] = exact; row["proof"] = "paper_and_list"; row["documents"] = 1 + len(fit); row["source_url"] = fit[0]["source_url"]
    if len(pays) == 1 and not row["payment_date"] and 0 <= (date.fromisoformat(min(pays)) - date.fromisoformat(q)).days <= 300: row["payment_date"] = pays.pop()
    return True


def add_lists(rows, listed, until, held=()):
    """The exchange's own lists, for what no company paper gives. They never change a day or an amount that a paper states.
    A paper without days gets the list's day (as an estimate); a dividend no paper has is added as "exchange_list". Only before the day the live feed starts."""
    notes = Counter(); fresh = []
    for l in listed:
        w = l["qualification_date"] or l["payment_date"] or l["year"] + "-12-31"
        if not l["dividend_per_share"] or w >= until: continue
        a = float(l["dividend_per_share"]); same = [r for r in rows if r["ticker"] == l["ticker"] and r["currency"] == "NGN" and abs(float(r["dividend_per_share"]) - a) < 0.006 and same_dividend(r, l)]
        near = [r for r in rows if r["ticker"] == l["ticker"] and (r["qualification_date"] or r["payment_date"]) and same_dividend(r, l, 60)]      # with another amount the two must lie close: a final and the next interim are two dividends
        if len(same) == 1:
            r = same[0]; notes["agrees with a paper"] += 1
            if r["proof"] == "proposed_form": r["proof"] = "form_and_list"; notes["proposal the exchange then recorded"] += 1
            if not r["qualification_date"] and l["qualification_date"]: r["qualification_date"] = l["qualification_date"]; r["qualification_from"] = "derived"; notes["day added"] += 1
            if not r["payment_date"] and l["payment_date"] and "disagree" not in r["note"]: r["payment_date"] = l["payment_date"]
        elif not same and len(near) == 1 and near[0]["currency"] != "NGN":      # the list shows a dollar dividend in naira: the day is the same
            notes["dollar dividend shown in naira"] += 1
            if not near[0]["qualification_date"] and l["qualification_date"]: near[0]["qualification_date"] = l["qualification_date"]; near[0]["qualification_from"] = "derived"
        elif same or near: notes["a paper says otherwise"] += 1
        else: notes["new"] += 1; fresh.append({k: "" for k in rows[0]} | dict(ticker=l["ticker"], dividend_per_share=a, currency="NGN", dividend_type=l["dividend_type"], qualification_date=l["qualification_date"], qualification_from="derived" if l["qualification_date"] else "", payment_date=l["payment_date"],
            filed="" if l["qualification_date"] or l["payment_date"] else w, status="recorded", proof="exchange_list", documents=1, tax="unsaid", source_url="NGX daily official list, " + l["first_seen"]))
    notes["settled with a held paper"] = sum(settle(r, held) for r in fresh)
    rows += fresh
    for r in rows: r["use"] = use(r)
    return sorted(rows, key=lambda r: (r["ticker"], when(r))), notes


def add_weekly(rows, weekly, held=()):
    """The exchange's weekly market reports: the week in which it marked the price down, with the amount in full. They prove that the dividend went ahead. They never change a day or an amount a company paper states.
    Where only the exchange's list (whole kobo) knew the dividend, the full amount takes its place. A dollar dividend is printed there in naira at the rate of the day: that is not what was declared, so it is counted and left out."""
    notes = Counter(); fresh = []; foreign = {(r["ticker"]) for r in rows if r["currency"] != "NGN"}; twice = []
    for r in rows:      # the exchange's lists show a dollar dividend in naira: beside the company's own paper that is the same dividend a second time
        if r["ticker"] not in foreign or r["currency"] != "NGN" or r["proof"] != "exchange_list" or not r["qualification_date"]: continue
        q = r["qualification_date"]; own = [o for o in rows if o["ticker"] == r["ticker"] and o["currency"] != "NGN" and (gap(o["qualification_date"], q) <= 15 if o["qualification_date"] else 0 <= (date.fromisoformat(o["payment_date"]) - date.fromisoformat(q)).days <= 120 if o["payment_date"] else bool(o["filed"]) and -60 <= (date.fromisoformat(q) - date.fromisoformat(o["filed"])).days <= 200)]
        if len(own) == 1:
            if not own[0]["qualification_date"]: own[0]["qualification_date"] = q; own[0]["qualification_from"] = "derived"
            twice.append(r); notes["dollar dividend listed again in naira"] += 1
        else: r["note"] = "; ".join(x for x in (r["note"], "the exchange's naira figure of a dividend declared in another currency") if x)
    rows = [r for r in rows if not any(r is x for x in twice)]
    for w in weekly:
        if w.get("doubtful"):      # only a held company paper of the same amount and day can make a dividend of it
            r = {k: "" for k in rows[0]} | dict(ticker=w["ticker"], dividend_per_share=float(w["dividend_per_share"]), currency="NGN", dividend_type=w["dividend_type"], qualification_date=w["qualification_date"], qualification_from="derived", payment_date="", status="recorded", proof="weekly_report", documents=1, tax="unsaid", source_url=w["source_url"])
            if not any(x["ticker"] == w["ticker"] and x["qualification_date"] and gap(x["qualification_date"], w["qualification_date"]) <= 15 for x in rows) and settle(r, held): fresh.append(r); notes["doubtful row borne out by a held paper"] += 1
            continue
        a, q = float(w["dividend_per_share"]), w["qualification_date"]; d = q or w["first_seen"]; room = 15 if q else 25
        mine = [r for r in rows if r["ticker"] == w["ticker"]]; near = [r for r in mine if r["qualification_date"] and gap(r["qualification_date"], d) <= room]
        if any(r["currency"] != "NGN" for r in near) or (not near and w["ticker"] in foreign): 
            notes["dollar dividend shown in naira"] += 1
            bare = [r for r in mine if r["currency"] != "NGN" and not r["qualification_date"] and (0 <= (date.fromisoformat(r["payment_date"]) - date.fromisoformat(d)).days <= 200 if r["payment_date"] else bool(r["filed"]) and -60 <= (date.fromisoformat(d) - date.fromisoformat(r["filed"])).days <= 200)]
            if not near and q and len(bare) == 1: bare[0]["qualification_date"] = q; bare[0]["qualification_from"] = "derived"; notes["day for a dollar dividend"] += 1      # the amount is in another currency, the day is the same
            continue
        same = [r for r in near if abs(float(r["dividend_per_share"]) - a) < 1e-6]; rounds = [r for r in near if r["proof"] == "exchange_list" and abs(float(r["dividend_per_share"]) - a) <= 0.005 + 1e-9]
        if same or len(rounds) == 1:
            r = (same or rounds)[0]; notes["agrees" if same else "full amount for a rounded one"] += 1
            if r["proof"] == "exchange_list": r.update(proof="weekly_report", dividend_per_share=a, source_url=w["source_url"], documents=2)
            if r["proof"] == "proposed_form": r["proof"] = "form_and_list"
            if not r["payment_date"] and w["payment_date"] and "disagree" not in r["note"]: r["payment_date"] = w["payment_date"]
            continue
        if near: notes["another amount than on record"] += 1; near[0]["note"] = "; ".join(x for x in (near[0]["note"], f"the exchange's weekly report gives {a:g}") if x); continue
        bare = [r for r in mine if r["currency"] == "NGN" and not r["qualification_date"] and abs(float(r["dividend_per_share"]) - a) < 1e-6 and (0 <= (date.fromisoformat(r["payment_date"]) - date.fromisoformat(d)).days <= 200 if r["payment_date"] else bool(r["filed"]) and -60 <= (date.fromisoformat(d) - date.fromisoformat(r["filed"])).days <= 200)]
        if not bare: bare = [r for r in mine if r["proof"] in ("exchange_list", "report_and_list") and not r["qualification_date"] and not r["payment_date"] and r["filed"][:4] == d[:4] and abs(float(r["dividend_per_share"]) - a) < 1e-6]      # the list gave the amount and the year only
        if len(bare) == 1:
            r = bare[0]; notes["day for an amount without one"] += 1
            if q: r["qualification_date"] = q; r["qualification_from"] = "derived"
            if w["payment_date"] and not r["payment_date"] and "disagree" not in r["note"]: r["payment_date"] = w["payment_date"]
            if r["proof"] in ("exchange_list", "proposed_form"): r["proof"] = "weekly_report"
            continue
        moved = [r for r in mine if r["currency"] == "NGN" and r["qualification_date"] and abs(float(r["dividend_per_share"]) - a) < 1e-6 and gap(r["qualification_date"], d) <= 60]
        if moved: notes["same amount, another day"] += 1; moved[0]["note"] = "; ".join(x for x in (moved[0]["note"], f"the exchange marked the price down after {d}") if x); continue
        notes["new"] += 1; fresh.append({k: "" for k in rows[0]} | dict(ticker=w["ticker"], dividend_per_share=a, currency="NGN", dividend_type=w["dividend_type"], qualification_date=q, qualification_from="derived" if q else "", payment_date=w["payment_date"],
            filed="" if q else w["first_seen"], status="recorded", proof="weekly_report", documents=1, tax="unsaid", source_url=w["source_url"]))
    notes["settled with a held paper"] = sum(settle(r, held) for r in fresh if r["proof"] == "weekly_report")
    rows += fresh
    # Whoever bought on the day a share went ex-dividend no longer got it. A single paper that puts the qualifying day on or after that day has misread or misprinted it; the exchange's day stands, as an estimate.
    exs = {}
    for w in weekly:
        if w["qualification_date"] and not w.get("doubtful"): exs.setdefault(w["ticker"], []).append((w["qualification_date"], float(w["dividend_per_share"])))
    for r in rows:
        if not (r["proof"] == "one_document" or r["proof"] == "payment_open" and int(r["documents"] or 1) == 1) or not r["qualification_date"] or r["currency"] != "NGN": continue
        day = {q for q, a in exs.get(r["ticker"], []) if abs(a - float(r["dividend_per_share"])) < 1e-6 and gap(q, r["qualification_date"]) <= 15}
        if len(day) == 1 and next(iter(day)) < r["qualification_date"] and not alike(next(iter(day)), r["qualification_date"]) and gap(next(iter(day)), r["qualification_date"]) >= 4: notes["day after the share went ex"] += 1; r["note"] = "; ".join(x for x in (r["note"], f"the paper gives {r['qualification_date']}, after the exchange had marked the share ex-dividend") if x); r["qualification_date"] = day.pop(); r["qualification_from"] = "derived"
    for r in rows: r["use"] = use(r)
    return sorted(rows, key=lambda r: (r["ticker"], when(r))), notes


def add_notices(rows, notices):
    """Company notices as the exchange's weekly report passed them on. They were sent before the meeting, and meetings get moved: their payment day fills a gap and is marked as first announced, never more.
    A dividend nobody else records is added as what it is, a proposal."""
    n = Counter(); foreign = {r["ticker"] for r in rows if r["currency"] != "NGN"}
    for x in sorted(notices, key=lambda x: x["first_seen"]):
        a, q = float(x["dividend_per_share"]), x["qualification_date"]; near = [r for r in rows if r["ticker"] == x["ticker"] and r["currency"] == "NGN" and when(r) and gap(when(r), q) <= (20 if r["qualification_date"] else 120)]
        same = [r for r in near if abs(float(r["dividend_per_share"]) - a) < 1e-6 or r["proof"] == "exchange_list" and abs(float(r["dividend_per_share"]) - a) <= 0.005 + 1e-9]
        if len(same) == 1:
            r = same[0]
            if r["proof"] == "exchange_list" and abs(float(r["dividend_per_share"]) - a) > 1e-9: r["dividend_per_share"] = a; r["proof"] = "weekly_report"; r["source_url"] = x["source_url"]; n["full amount"] += 1
            if not r["qualification_date"]: r["qualification_date"] = q; r["qualification_from"] = "stated" if x["stated"] else "derived"; n["day"] += 1
            if not r["payment_date"] and x["payment_date"] and "disagree" not in r["note"] and 0 <= (date.fromisoformat(x["payment_date"]) - date.fromisoformat(r["qualification_date"])).days <= 200: r["payment_date"] = x["payment_date"]; r["note"] = "; ".join(y for y in (r["note"], "payment day as first announced") if y); n["payment day"] += 1
        elif not near and x["ticker"] not in foreign:
            rows.append({k: "" for k in rows[0]} | dict(ticker=x["ticker"], dividend_per_share=a, currency="NGN", dividend_type=x["dividend_type"], qualification_date=q, qualification_from="derived", payment_date=x["payment_date"], status="proposed", proof="proposed_form", documents=1, tax="unsaid", note="only the company's notice in the exchange's weekly report", source_url=x["source_url"])); n["new"] += 1
    for r in rows: r["use"] = use(r)
    return sorted(rows, key=lambda r: (r["ticker"], when(r))), n


def confirm_amounts(rows, years):
    """Old dividends only the exchange's list shows, held against the five-year tables of the company's own later annual reports. A match makes the amount the company's own, exact to the half kobo; the day stays worked out.
    A final is paid the year after the accounts year, an interim in it. Where one company-year has several dividends, only a single one can be confirmed by a yearly total."""
    say = {(y["ticker"], int(y["financial_year"])): float(y["dividend_per_share"]) for y in years if y["status"] == "paid"}; n = Counter(); per = Counter((r["ticker"], when(r)[:4]) for r in rows if r["currency"] == "NGN")
    for r in rows:
        if r["proof"] not in ("exchange_list", "weekly_report") or not when(r) or per[r["ticker"], when(r)[:4]] > 1: continue
        y = int(when(r)[:4]); fit = {say[k] for k in ((r["ticker"], y - 1), (r["ticker"], y)) if k in say and abs(say[k] - float(r["dividend_per_share"])) <= 0.005 + 1e-9}
        if len(fit) != 1: continue
        a = fit.pop(); n["confirmed"] += 1; n["made exact"] += abs(a - float(r["dividend_per_share"])) > 1e-9 and r["proof"] == "exchange_list"
        if r["proof"] == "exchange_list": r["dividend_per_share"] = a
        r["proof"] = "report_and_list"; r["documents"] = int(r["documents"] or 1) + 1
    return rows, n


def complete(rows, papers):
    """One dividend, its facts in two papers: the resolution has the amount, the notice of the meeting has the days. The qualification day says which dividend a paper is about, so a paper of the same company that states
    that very day completes the record. It may be silent on the amount; a paper with another amount is about something else.
        payment day          missing so far, and every such paper that gives one gives the same, or the last one filed (before that day) is the notice of the meeting, which is the later word
        qualification day    worked out from the exchange's list so far, and stated by the company in such a paper, when a company paper also states the amount"""
    from .historic_build import MEETING
    notes = Counter(); by = {}
    for p in papers:
        if not any(u.startswith("qualification_date") for u in p["unverified"] or []): by.setdefault((p["ticker"], p["qualification_date"]), []).append(p)
    def about(p, r):
        """Does the paper speak of this amount, or of none? A notice of an ordinary and a special dividend names both, and the exchange lists their sum."""
        a, x = float(p["dividend_per_share"] or 0), float(r["dividend_per_share"]); several = next((u for u in p["unverified"] or [] if u.startswith("dividend_per_share: competing amounts")), "")
        if any(u.startswith("dividend_per_share") and "fraction of a kobo" in u for u in p["unverified"] or []): a = 0.0      # an amount the reader itself doubts ("80.05 kobo") says nothing about which dividend it is; the day does
        parts = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", several)]
        return p["currency"] == r["currency"] and (not a or abs(a - x) < 1e-6 or len(parts) == 2 and abs(sum(parts) - x) < 1e-6)
    for r in rows:
        if not r["qualification_date"] or r["proof"] in ("proposed_form", "disputed"): continue
        ps = [p for p in by.get((r["ticker"], r["qualification_date"]), []) if about(p, r)]
        if not ps and r["qualification_from"] == "derived":      # the day worked out from the exchange's list can miss by a holiday; the day the company states for this amount is the day
            near = [p for (t, q), g in by.items() if t == r["ticker"] and gap(q, r["qualification_date"]) <= 4 for p in g if about(p, r)]
            same = [p for p in near if alike(p["qualification_date"], r["qualification_date"])]; near = same or near
            if same: first = min(p["qualification_date"] for p in same); near = [dict(p, qualification_date=first) for p in same]
            if len({p["qualification_date"] for p in near}) == 1 and any(float(p["dividend_per_share"] or 0) for p in near): ps = near; r["qualification_date"] = near[0]["qualification_date"]; notes["day corrected to the company's"] += 1
        if not ps: continue
        pay = sorted((p for p in ps if p["payment_date"] and not any(u.startswith("payment_date") for u in p["unverified"] or []) and 0 <= (date.fromisoformat(p["payment_date"]) - date.fromisoformat(r["qualification_date"])).days <= 300), key=lambda p: p["filed"])
        days = {p["payment_date"] for p in pay}
        if not r["payment_date"] and pay and (len(days) == 1 or MEETING.search(pay[-1]["source_title"]) and pay[-1]["filed"] <= pay[-1]["payment_date"] and len(days) == 2):
            r["payment_date"] = pay[-1]["payment_date"]; notes["payment day"] += 1; r["note"] = "; ".join(x for x in (r["note"], "payment day from " + pay[-1]["source_url"]) if x)
        if r["qualification_from"] == "derived" and r["proof"] in ("amount_only", "paper_and_list", "form_and_list"): r["qualification_from"] = "stated"; r["proof"] = "two_documents"; r["documents"] = int(r["documents"] or 1) + 1; notes["qualification day"] += 1
    for r in rows: r["use"] = use(r)
    return rows, notes


def later_word(rows, weekly, papers):
    """A payment day announced months before, and another one in the exchange's weekly report of the very week the share went ex-dividend: the later word is the one that held. Only for a day a single paper gives, filed more than three weeks before that report."""
    n = 0
    for w in weekly:
        if not w["payment_date"] or not w["qualification_date"] or w.get("doubtful"): continue
        for r in rows:
            if r["ticker"] != w["ticker"] or r["currency"] != "NGN" or not r["qualification_date"] or not r["payment_date"] or r["payment_date"] == w["payment_date"] or abs(float(r["dividend_per_share"]) - float(w["dividend_per_share"])) > 1e-6 or gap(r["qualification_date"], w["qualification_date"]) > 7: continue
            by = [p for p in papers if p["ticker"] == r["ticker"] and p["payment_date"] == r["payment_date"] and abs(float(p["dividend_per_share"]) - float(r["dividend_per_share"])) < 1e-6]
            if len(by) == 1 and by[0]["filed"] and by[0]["filed"] < w["first_seen"] and gap(by[0]["filed"], w["first_seen"]) > 21: r["note"] = "; ".join(x for x in (r["note"], f"first announced for {r['payment_date']}; the exchange's report of the week gives the later day") if x); r["payment_date"] = w["payment_date"]; n += 1
    return rows, n


def once(rows, listed, weekly):
    """One dividend in two records would be counted twice: the worst mistake a history can make. Two records of one company with the same amount are one dividend when they
        count the same qualification day, or the same payment day;
        or lie within 45 days, one of them without a payment day, and the exchange marked the share down only once for that amount in that time.
    The record with the exchange's own day stays, otherwise the better proved one; what it lacks it takes from the other, and the other is left out. A company that pays the same amount twice within weeks has a payment day, and a marking-down, for each."""
    marked = {}
    for x in [*listed, *weekly]:
        if x["qualification_date"] and x["dividend_per_share"] and not x.get("doubtful"): marked.setdefault(x["ticker"], set()).add((x["qualification_date"], float(x["dividend_per_share"])))
    rank = {"two_documents": 5, "notice_and_form": 4, "paper_and_list": 4, "report_and_list": 4, "one_document": 3, "form_and_list": 3, "weekly_report": 3, "payment_open": 2, "exchange_list": 1}; groups, gone, n = {}, [], Counter()
    for r in rows:
        if r["use"] in ("entitlement", "estimate"): groups.setdefault((r["ticker"], r["currency"], round(float(r["dividend_per_share"]), 6)), []).append(r)
    for (t, _, amount), g in groups.items():
        g.sort(key=lambda r: r["qualification_date"])
        for a, b in zip(g, g[1:]):
            if any(x is a for x in gone): continue
            qa, qb, pa, pb = a["qualification_date"], b["qualification_date"], a["payment_date"], b["payment_date"]; days = {q for q, x in marked.get(t, ()) if abs(x - amount) <= 0.005 + 1e-9 and min(gap(q, qa), gap(q, qb)) <= 4}
            why = "the same qualification day" if qa == qb else "the same payment day" if pa and pa == pb else "the payment day read as a qualification day" if pa == qb and not pb else "one marking-down" if gap(qa, qb) <= 45 and not (pa and pb) and len(days) == 1 else ""
            if not why: continue
            on = lambda r: len(days) == 1 and gap(next(iter(days)), r["qualification_date"]) <= 4
            keep, drop = (a, b) if (on(a), rank.get(a["proof"], 0), bool(pa), -ord("a")) >= (on(b), rank.get(b["proof"], 0), bool(pb), -ord("a")) else (b, a)
            if not keep["payment_date"] and drop["payment_date"] and 0 <= (date.fromisoformat(drop["payment_date"]) - date.fromisoformat(keep["qualification_date"])).days <= 200: keep["payment_date"] = drop["payment_date"]
            keep["note"] = "; ".join(x for x in (keep["note"], f"another record of it gave {drop['qualification_date']} ({why})" if qa != qb else "") if x); gone.append(drop); n[why] += 1
    return [r for r in rows if not any(r is x for x in gone)], n


def another_company(rows, issuer):
    """The very same amount, qualification day and payment day under two companies is one dividend: a registrar or a manager files papers for others. It belongs to the company the paper's title names.
    Where the titles settle nothing, both stay. Small round amounts can coincide, so only amounts with more than two decimals, or with a title naming the other company, count."""
    at = {}
    for r in rows:
        if r["qualification_date"] and r["payment_date"] and r["source_url"].startswith("http"): at.setdefault((float(r["dividend_per_share"]), r["qualification_date"], r["payment_date"]), []).append(r)
    gone = []
    for (a, _, _), g in at.items():
        if len({r["ticker"] for r in g}) < 2 or round(a, 2) == a: continue
        named = [issuer(unquote(r["source_url"].rsplit("/", 1)[-1]).replace("_", " ").rsplit(".", 1)[0])[0] == r["ticker"] for r in g]
        if any(named): gone += [r for r, ok in zip(g, named) if not ok]
    return [r for r in rows if not any(r is x for x in gone)], len(gone)


def accounts_only(url):
    """Is this paper a set of accounts? Accounts speak of last year's dividend, of face values and of proposals in one breath: alone, they do not prove a dividend of a given day."""
    from .sharepoint_index import _ruled_out
    return url.startswith("http") and _ruled_out(unquote(url.rsplit("/", 1)[-1]).replace(" ", "_"))


def against_exchange(rows, listed, weekly):
    """Papers held against what the exchange did on that very day. The price is marked down once, for everything that day's holders get, so the company's dividends of one qualification day must add up to the exchange's amount,
    or one of them must be it and the others are an older figure, a dividend already paid, or a misreading. What a single paper says and the exchange's record of the day does not bear out is "disputed": shown, never counted.
    Two agreeing papers, alone on their day, outweigh the exchange's table, which has had rows swapped; the difference is noted."""
    seen = {}
    for x in [*listed, *weekly]:
        if x["qualification_date"] and not x.get("doubtful") and x["dividend_per_share"]: seen.setdefault(x["ticker"], []).append((x["qualification_date"], float(x["dividend_per_share"])))
    groups = {}
    for r in rows:
        if r["currency"] == "NGN" and r["qualification_date"] and r["qualification_from"] == "stated" and r["proof"] not in ("proposed_form", "disputed"): groups.setdefault((r["ticker"], r["qualification_date"]), []).append(r)
    n = Counter(); close = lambda a, b: abs(a - b) <= 0.005 + 1e-9
    for (t, q), g in groups.items():
        xs = {a for day, a in seen.get(t, []) if gap(day, q) <= 4}; amounts = [float(r["dividend_per_share"]) for r in g]
        if not xs and len(g) > 1:      # the list sometimes has the amount and the year, without the day
            year = {float(x["dividend_per_share"]) for x in listed if x["ticker"] == t and x["kind"] == "year_only" and x["year"] == q[:4] and x["dividend_per_share"]}; xs = year if any(close(a, x) for a in amounts for x in year) else set()
        if not xs:
            n["nothing to check against"] += 1
            if len(g) == 1:
                if g[0]["proof"] in ("one_document", "payment_open") and int(g[0]["documents"] or 1) == 1 and accounts_only(g[0]["source_url"]):
                    g[0]["proof"] = "disputed"; g[0]["note"] = "; ".join(x for x in (g[0]["note"], "only a set of accounts names it; no notice and no record of the exchange") if x); n["accounts alone"] += 1
                continue
            twin = next(((a, b) for i, a in enumerate(g) for b in g[i + 1:] if float(a["dividend_per_share"]) == float(b["dividend_per_share"])), None)
            if twin: rows.remove(min(twin, key=lambda r: (int(r["documents"] or 1), bool(r["payment_date"])))); n["one dividend listed twice"] += 1; continue      # the same amount for the same day is the same dividend
            for r in g: r["note"] = "; ".join(x for x in (r["note"], "the papers give several amounts for this day, and no record of the exchange says which") if x); r["proof"] = "disputed"; n["disputed"] += 1
            continue
        if any(close(sum(amounts), x) for x in xs) or all(any(close(a, x) for x in xs) for a in amounts): n["borne out"] += 1; continue
        for r, a in zip(g, amounts):
            if any(close(a, x) for x in xs): continue
            say = "the exchange recorded " + " and ".join(f"{x:g}" for x in sorted(xs)) + " for that day"; r["note"] = "; ".join(x for x in (r["note"], say) if x)
            if r["proof"] == "one_document" or len(g) > 1 and any(close(b, x) for b in amounts for x in xs): r["proof"] = "disputed"; n["disputed"] += 1
            else: n["noted"] += 1
    for r in rows: r["use"] = use(r)
    return rows, n


def main():
    out = Path(sys.argv[1]); read = lambda n: list(csv.DictReader(open(out / n)))
    rows, notes = merge(read("historical_dividends.csv"), read("dividend_forms.csv"))
    if (out / "list_dividends.csv").exists(): rows, more = add_lists(rows, read("list_dividends.csv"), "2024-01-01", json.load(open(out / "historical_held.json")) if (out / "historical_held.json").exists() else ()); print("lists", dict(more))
    if (out / "weekly_dividends.csv").exists(): held = json.load(open(out / "historical_held.json")); rows, more = add_weekly(rows, read("weekly_dividends.csv"), held); print("weekly lists", dict(more)); rows, more = add_notices(rows, read("weekly_notices.csv")); print("notices", dict(more)); rows, more = confirm_amounts(rows, read("dividend_years.csv")); print("annual reports", dict(more)); rows, more = complete(rows, json.load(open(out / "papers.json"))); print("sister papers", dict(more)); rows, n = later_word(rows, read("weekly_dividends.csv"), json.load(open(out / "papers.json"))); print("payment day by the later word", n); rows, more = against_exchange(rows, read("list_dividends.csv"), read("weekly_dividends.csv")); print("exchange lists check", dict(more))
    if (out / "weekly_dividends.csv").exists(): rows, more = once(rows, read("list_dividends.csv"), read("weekly_dividends.csv")); print("one dividend in two records", dict(more))
    from .share_actions import issuer
    rows, n = another_company(rows, issuer); print("under another company's name, left out", n)
    with open(out / "historical_all.csv", "w", newline="") as f: w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    print("dividends", len(rows), dict(notes)); print(Counter(r["proof"] for r in rows), Counter(r["use"] for r in rows))
    by = {}
    for r in rows: by.setdefault(when(r)[:4], Counter())["who qualified known" if r["qualification_date"] else "amount only"] += 1
    for y in sorted(by): print(y, dict(by[y]))


if __name__ == "__main__": main()
