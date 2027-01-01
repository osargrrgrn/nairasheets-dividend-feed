"""Historical dividends from what the notices of every year say, by the same rules as the live feed (collector.assemble). Draft only: nothing here is read by the live collector or feed.

    python -m collector.historic_build LOG_FOLDER OUT_FOLDER [--live docs/dividends.csv]

Every line carries how well it is proven:
    two_documents   two or more papers of the company state the amount, and they agree on the qualification day
    one_document    one clear paper
    payment_open    amount and qualification day are settled, so who is entitled is known; the day it was paid is not
    amount_only     the company stated the amount; no paper gives a clear qualification day, only the time it was filed
Dividends whose papers disagree are listed apart with the reason, never settled by guessing. A year without a line is a year without a paper: that is not the same as a year without a dividend."""
import csv
import glob
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from .assemble import says_update
from .revisions import is_revision_notice, read_revision, target_event
from .tax_basis import basis, final_free, is_correction, settle, year_free

FIELDS = ["ticker", "dividend_per_share", "currency", "dividend_type", "qualification_date", "payment_date", "status", "proof", "documents", "filed", "tax", "note", "source_url"]


def lines(folder, kind):
    for f in sorted(glob.glob(f"{folder}/*.log")):
        for l in open(f, encoding="utf-8", errors="ignore"):
            if l.startswith(kind + " {"):
                try: yield json.loads(l[len(kind) + 1:])
                except ValueError: print("unreadable line in", f)


REGISTER = r"(?:close\s+of\s+business|register\s+of\s+members|qualification|qualif\w+|record\s+date|shares?\s+held\s+as\s+at)"
def period_end_not_register_day(q, words):
    """A month's last day read as the qualification day is nearly always the end of the accounts ("for the year ended 31 December 2021"). It counts only where the paper's own words tie that day to the register."""
    if not q or (date.fromisoformat(q) + timedelta(days=1)).day != 1: return False
    d = date.fromisoformat(q); t = re.sub(r"\s+", " ", " ".join(words)); month = d.strftime("%B"); day = rf"(?:{d.day}\s*(?:st|nd|rd|th|[\"'\W])*\s*(?:day\s+of\s+)?{month}|{month}\s+{d.day})"
    return not re.search(rf"(?i){REGISTER}(?:(?!\b(?:year|period|months?|quarter)\s+end)[^.;]){{0,70}}{day}(?!\W{{0,4}}(?!{d.year})(?:19|20)\d\d)", t)


BULK = "2014-07-11"      # everything older was put into the exchange's library on this day; it says nothing about the paper's own age
def too_old(day, filed):
    """A day more than 450 days before the paper that gives it is another year's day or a slip of the pen: no dividend is announced or reported that late. Checked on 3,900 dated papers: the true ones end at 435 days."""
    return bool(day and filed) and filed != BULK and (date.fromisoformat(filed) - date.fromisoformat(day)).days > 450


FUND = re.compile(r"(?i)\bETF\b|EXCHANGE[ _-]*TRADED[ _-]*FUND|ASSET[ _]*MANAGEMENT|\bFUND\b")
NAMES = {t: " ".join(n["names"]) for t, n in json.loads((Path(__file__).resolve().parent.parent / "data/official/official_names.json").read_text(encoding="utf-8")).items()}
def funds_paper(title, ticker):
    """A fund pays its own unit holders. Its paper carries the name of the group that manages it, and must never become a dividend on that group's shares."""
    return bool(FUND.search(title.replace("_", " ")) and not FUND.search(NAMES.get(ticker, "")) and not re.search(r"(?i)REIT|TRUST|INFRASTRUCTURE", NAMES.get(ticker, "")))


_MON = {m: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}
_DATE = r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+(?:the\s+)?)?(?:(?P<d%s>\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:day\s+of\s+|of\s+)?(?P<m%s>" + "|".join(_MON) + r")(?:\s+\d{1,2})?|(?P<n%s>" + "|".join(_MON) + r")\s+(?P<e%s>\d{1,2})(?:st|nd|rd|th)?)\s*,?\s*(?P<y%s>20\d\d)"
_PAY = re.compile(r"(?i)(?:\b(?:paid|payable|posted|dispatched|despatched|credited|mailed)\b(?:(?!\bregister|\bclos|\bqualif|\bheld\b|\bmeeting\b|[.;]).){0,60}?\bon\s+(?:or\s+(?:before|(?:shortly\s+)?after|about)\s+)?(?:the\s+)?" + _DATE.replace("%s", "1") + r")|(?:\bon\s+(?:the\s+)?" + _DATE.replace("%s", "2") + r"?\s*,?\s*(?:the\s+|a\s+|final\s+|interim\s+|special\s+)*dividends?\s+(?:will|shall)\s+be\s+(?:paid|posted|credited))"
                  # "Payment of Final Dividend will be made on Monday, 23rd day of April, 2018"
                  r"|(?:\bpayment\s+of\s+(?:the\s+|a\s+|proposed\s+|final\s+|interim\s+|special\s+)*dividends?\s+(?:will|shall)\s+(?:be\s+(?:made|effected)|commence)\s+on\s+(?:the\s+)?" + _DATE.replace("%s", "3") + r")")
# a form with the day right behind its own label: "Payment Date: 17 May, 2018". Not where another label stands in front without a day of its own: there the days follow in a row and may be crossed.
_PAY_LABEL = re.compile(r"(?i)(?<!qualification date )(?<!closure of register )\bpayment\s+date\b\W{0,6}(?:is\W{1,3})?(?:the\s+)?" + _DATE.replace("%s", "1"))
_OTHERS = re.compile(r"(?i)\bG[DO]Rs?\b|deposit[ao]ry\s+(?:receipt|interest)|preference\s+share|\bnotes?\s*holders|bond\s*holders")      # a paper can give these holders another day
_UNREAD = re.compile(r"(?i)\b(?:paid|payable|posted|dispatched|despatched|credited|mailed)\b[^.;]{0,40}?\bon\s+(?:the\s+)?\S{1,6}\s+(?:day\s+)?(?:of\s+)?(?:" + "|".join(_MON) + r")\b")
_TH = re.compile(r"(?<![\d.])(\d{1,2})(?:\s?[\"'“”‘’°*™ﬁ?%!»]{1,4}[\"'”’4]?|t)(?=\s*,?\s*(?:day\s+|of\s+)*(?:" + "|".join(_MON) + r"|20\d\d)\b)", re.I)
_GLUED = re.compile(r"\b[lI|]on (?=(?:" + "|".join(_MON) + r")\b|\d)", re.I)      # the frame of a table read as a letter: "lon April 13, 2018"
def unsmudged(t):
    """A scan turns the small raised "th" of "29th July" into quotation marks or a star. The digits are whole; only the mark goes. Where the digits themselves are spoilt nothing is changed."""
    return _GLUED.sub("on ", _TH.sub(r"\1", re.sub(r"\s+", " ", t)))


_LABEL = re.compile(r"(?i)\bqualification\s+date\b\W{0,6}(?:is\W{1,3}|:\s*)?[\[(]?\s*(?:the\s+)?" + _DATE.replace("%s", "1"))
_CLOSE = re.compile(r"(?i)\bclose\s+of\s+business\s+(?:on|of)\s+(?:the\s+)?(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day\W{1,3})?(?:the\s+)?" + _DATE.replace("%s", "1"))
_SHUT = re.compile(r"(?i)\b(?:register|books?)\b[^.;]{0,80}?\bclosed\s+(?:from|on)\s+(?:the\s+)?(?:(?:mon|tues|wednes|thurs|fri)day\W{1,3})?(?:the\s+)?" + _DATE.replace("%s", "1").replace(r")\s*,?\s*(?P<y1>", r")(?:\s+to\s+(?:\w+day\W{1,3})?\d{1,2}\s+\w+)?\s*,?\s*(?P<y1>"))
def labelled(words, filed):
    """The day the paper itself calls its qualification date, or the "close of business" on which a holder must be registered for the dividend, when it names one single day so, near the day it was filed. It is the company's own label: where the plain reading took another day from the page (the end of the closing, the payment), the label is right.
    Checked on 1,636 papers: the two agree on 1,622, and in the others the plain reading had taken a neighbour."""
    t = unsmudged(" || ".join(words))
    def named(found):
        out = set()
        for m in found:
            g = m.groupdict()
            try: out.add(date(int(g["y1"]), _MON[(g["m1"] or g["n1"]).lower()], int(g["d1"] or g["e1"])).isoformat())
            except ValueError: pass
        return out
    label, close = named(_LABEL.finditer(t)), named(m for m in _CLOSE.finditer(t) if re.search(r"(?i)dividend", t[max(0, m.start() - 400):m.end() + 200]) and not re.search(r"(?i)bonus(?!\W{0,4}(?:nil|n/?a|none|not)\b)", t[max(0, m.start() - 160):m.start()]))
    days = label & close or (set() if label and close else label or close)      # a label and a closing sentence that disagree: one of them was spoilt by the scan
    shut = named(_SHUT.finditer(t))
    if label and close and not days and len(shut) == 1 and len(label) == 1:      # unless the books close on one of the two days: nobody can be registered on a day the books are shut, so the other one, before it, is meant
        first = min(shut); days = {d for d in label | close if d < first}; days = days if len(days) == 1 and first in label | close else set()
    day = days.pop() if len(days) == 1 else ""; return day if day and filed and filed != BULK and -60 <= (date.fromisoformat(day) - date.fromisoformat(filed)).days <= 200 else ""


_ZERO = re.compile(r"(?i:\bdividends?\s+(?:payment\s+)?of\s+)(?:N|₦|=N=)O[.](\d{1,3})\s*(?i:k\b|kobo\b)?\s*(?i:per|for\s+every|on\s+every|\()")
_CENTS = re.compile(r"(?i)\bdividends?\s+(?:of\s+)?US\s?(\d*\.?\d+)\s*(?:\((?:united\s+states\s+)?[a-z -]{3,40}?cents?\)|cents?\b)")
def amount_in(words):
    """(amount, currency) where the plain reading found none, for two ways of writing it: a capital O for the zero ("a final dividend of NO.65 for every ordinary share") and "US 0.2 cents". Only when the paper names one amount that way."""
    t = " || ".join(re.sub(r"\s+", " ", w) for w in words); got = {(float("0." + m[1]), "NGN") for m in _ZERO.finditer(t)} | {(round(float(m[1]) / 100, 6), "USD") for m in _CENTS.finditer(t)}
    return got.pop() if len(got) == 1 else (0.0, "")


def paid_on(words, after):
    """The payment day in a paper's own sentence about paying the dividend ("warrants will be posted on the 12th September, 2024", "be paid on July 1 2021"). Only when the sentences name one single day, and it comes after the qualification day."""
    days = set()
    for w in words:
        t = unsmudged(w)
        got = [m.span() for m in _PAY.finditer(t)]
        if any(not any(a < u.end() and u.start() < b for a, b in got) and re.search(r"(?i)dividend|warrant", t[max(0, u.start() - 120):u.end()]) for u in _UNREAD.finditer(t)): return ""      # a payment sentence whose day a scan spoilt
        for m in _PAY.finditer(t):
            if _OTHERS.search(t[max(0, m.start() - 70):m.end()]) or not re.search(r"(?i)dividend|warrant", t[max(0, m.start() - 260):m.end() + 40]): continue
            g = m.groupdict(); k = "1" if g["y1"] else "3" if g["y3"] else "2"
            try: days.add(date(int(g["y" + k] or after[:4]), _MON[(g["m" + k] or g["n" + k]).lower()], int(g["d" + k] or g["e" + k])).isoformat())
            except ValueError: pass
    if not days and not any(_PAY.search(unsmudged(w)) for w in words):
        for m in (m for w in words for m in _PAY_LABEL.finditer(unsmudged(w))):
            try: days.add(date(int(m["y1"]), _MON[(m["m1"] or m["n1"]).lower()], int(m["d1"] or m["e1"])).isoformat())
            except ValueError: return ""
        days = {d for d in days if not after or d != after} if len(days) == 1 else set()      # the register day repeated under the wrong label proves nothing
    day = days.pop() if len(days) == 1 else ""; return day if day and after and 0 <= (date.fromisoformat(day) - date.fromisoformat(after)).days <= 300 else ""


_WAS = re.compile(r"(?i)dividends?\b[^.;]{0,90}?\b(?:was|were|has\s+been|have\s+been|had\s+been)\b[^.;]{0,40}?\bpaid\s+on\s+(?:the\s+)?" + _DATE.replace("%s", "1"))
def paid_before(words, amount, q):
    """The paper looks back: "an interim dividend of 100 kobo was approved and paid on 17 November 2023". With a later register day beside it (for a bonus, or for the meeting) that is no new dividend. Only when every mention of the amount is of that kind."""
    if not q or not amount: return False
    k, t = amount * 100, re.sub(r"\s+", " ", " \n ".join(words)); forms = [rf"(?<![\d.]){re.escape(f'{k:g}')}\s*k(?:obo)?\b", rf"(?:N|₦|=N=|NGN)\s?{re.escape(f'{amount:g}')}(?:\.?0+)?(?![\d.]*\d)", rf"(?:N|₦|=N=|NGN)\s?{amount:.2f}"]
    said = {m.start() for f in forms for m in re.finditer(f"(?i){f}", t)}; past = []
    for m in _WAS.finditer(t):
        g = m.groupdict()
        try: day = date(int(g["y1"]), _MON[(g["m1"] or g["n1"]).lower()], int(g["d1"] or g["e1"])).isoformat()
        except ValueError: continue
        if day < q: past.append(m.span())
    return bool(said and past) and all(any(a <= x <= b for a, b in past) for x in said)


# a paper that looks back at the company's own earlier notice of the same meeting or payment is the later word, whatever its title says
_LATER = re.compile(r"(?i)\b(?:meeting|a\.?g\.?m\.?)\b[^.;]{0,160}?\b(?:postponed|re-?scheduled|adjourned)\b|\b(?:given\s+the\s+previous\s+notice|as\s+previously\s+(?:notified|announced|advised|communicated)|earlier\s+(?:postponed|scheduled|announced|notified))\b")
def readings(folder):
    """The assembler's records, one per paper. The company is the one the paper itself names; a paper that names none is left out and counted."""
    out, nameless = {}, []
    for r in lines(folder, "READ"):
        d = dict(r["read"]); d["ticker"] = r["who"] or d.get("ticker") or ""
        if not d["ticker"]:
            if d["dividend_per_share"] > 0: nameless.append(r)
            continue
        if funds_paper(r["name"], d["ticker"]): continue
        base = dict.fromkeys(("company", "registrar", "announcement_date", "closure_date"), ""); d = {**base, **d, "source_url": r["url"], "source_title": r["name"], "filed": r["filed"], "says_update": says_update(((r.get("said") or r.get("tax")) or [""])[0]), "tax_words": r.get("tax") or r.get("said") or [], "later_word": bool(_LATER.search(re.sub(r"\s+", " ", " || ".join((r.get("said") or []) + (r.get("tax") or [])))))}
        if period_end_not_register_day(d["qualification_date"] or "", (r.get("said") or []) + (r.get("tax") or [])): d["qualification_date"] = ""; d["unverified"] = [w for w in d.get("unverified") or [] if not w.startswith("qualification_date")]
        for k in ("qualification_date", "payment_date", "closure_date"):
            if too_old(d[k], r["filed"]): d[k] = ""
        day = labelled((r.get("said") or []) + (r.get("tax") or []), r["filed"])
        if day and day != d["qualification_date"]: d["qualification_date"] = day; d["unverified"] = [w for w in d.get("unverified") or [] if not w.startswith("qualification_date")]
        if not d["dividend_per_share"]:
            a, c = amount_in((r.get("said") or []) + (r.get("tax") or []))
            if a: d["dividend_per_share"], d["currency"] = a, c
        if paid_before((r.get("said") or []) + (r.get("tax") or []), d["dividend_per_share"], d["qualification_date"]): continue
        after = d["qualification_date"] or (r["filed"] if r["filed"] != BULK and d["dividend_per_share"] else "")
        if after and not d["payment_date"]:
            day = paid_on((r.get("said") or []) + (r.get("tax") or []), after)
            if day: d["payment_date"] = day; d["unverified"] = [w for w in d.get("unverified") or [] if not w.startswith("payment_date")]
        if is_revision_notice(r["name"], r["read"]["dividend_per_share"]):
            m = read_revision(unsmudged(" || ".join((r.get("said") or []) + (r.get("tax") or []))))
            if m["new_payment"] and not m["cancelled"]: d["moved"] = (m["old_payment"], m["new_payment"])
        out[r["url"]] = d
    return out, nameless


def proof(e, papers):
    """How many different papers of the company state this amount for this qualification day."""
    same = [p for p in papers if p["ticker"] == e["ticker"] and abs(p["dividend_per_share"] - float(e["dividend_per_share"])) < 1e-6 and p["currency"] == e["currency"]]
    q, y = e.get("qualification_date") or "", (e.get("payment_date") or e.get("qualification_date") or "")
    near = [p for p in same if q and p["qualification_date"] == q or y and p["payment_date"] == y]
    if not q or not e.get("payment_date"): return "amount_only", near
    return ("two_documents" if len({p["source_url"] for p in near}) > 1 else "one_document"), near


def sort_held(held, rows, filed):
    """What a held record still proves. (payment_open, amount_only, echoes, disputed). An echo is a paper without days that repeats a dividend already in the list, filed within 200 days of it."""
    opened, bare, echo, disputed = [], [], [], []
    known = defaultdict(list)
    for r in rows: known[r["ticker"]].append((float(r["dividend_per_share"]), r["currency"], r["qualification_date"] or r["payment_date"]))
    def far(a, b): return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
    last = []
    for e in held:
        why = [w for w in e.get("unverified") or [] if not w.startswith("source: a single accounts")]
        parts = {w.split(":")[0] for w in why}; silent = {w.split(":")[0] for w in why if w.endswith("no document states it without a warning")}
        if parts == {"payment_date"} and e.get("qualification_date") and len(why) == len(e.get("unverified") or []): opened.append(e); known[e["ticker"]].append((float(e["dividend_per_share"]), e["currency"], e["qualification_date"]))
        elif parts and parts <= silent and "qualification_date" in parts or not parts: last.append(e)
        else: disputed.append(e)
    for e in sorted(last, key=lambda e: min([filed[u] for u in e.get("documents") or [e["source_url"]] if filed.get(u)] or ["9"])):
        days = sorted(filed[u] for u in e.get("documents") or [e["source_url"]] if filed.get(u)); e["filed"] = days[0] if days else ""
        same = [k for k in known[e["ticker"]] if abs(k[0] - float(e["dividend_per_share"])) < 1e-6 and k[1] == e["currency"]]
        pay = e.get("payment_date") or ""      # a clear payment day long after the dividend already known: another dividend of the same amount, not a repeat
        if pay and not any(w.startswith("payment_date") for w in e.get("unverified") or []): same = [k for k in same if not k[2] or 0 <= (date.fromisoformat(pay) - date.fromisoformat(k[2])).days <= 200]
        again = bool(days) and any(k[2] and min(far(k[2], d) for d in days) <= 200 for k in same); (echo if again else bare).append(e)
        if days and not again: known[e["ticker"]].append((float(e["dividend_per_share"]), e["currency"], days[0]))
    return opened, bare, echo, disputed


KIND = re.compile(r"[^A-Z]+")
NUMBER = re.compile(r"^(\d{3,6})_")
def order(p):
    """When a paper was filed, and for papers of one day the running number the exchange's library gave it."""
    m = NUMBER.match(p["source_title"]); return p["filed"], int(m[1]) if m else 0


_MONTH = re.compile("|".join(m.upper() for m in _MON))
def replaced(docs):
    """Papers the company replaced soon after: the same title (apart from numbers and the month), the same amount, and another day in the later one, filed the same day with a higher running number or up to three weeks on.
    Checked against the exchange's own record of the day: in all eight cases within one day, and in 15 of 16 within three weeks, the later paper has the right day."""
    groups, gone = defaultdict(list), set(); kind = lambda p: KIND.sub("", _MONTH.sub("", p["source_title"].upper().replace("_", " ")))
    for u, p in docs.items():
        if p["filed"] and p["filed"] != BULK and order(p)[1] and p["dividend_per_share"] > 0: groups[p["ticker"], kind(p), p["dividend_per_share"], p["currency"]].append((order(p), u))
    for g in groups.values():
        g.sort()
        for i, (at, u) in enumerate(g):
            for (later, v) in g[i + 1:]:
                if (date.fromisoformat(later[0]) - date.fromisoformat(at[0])).days > 21: break
                if any(docs[u][k] and docs[v][k] and docs[u][k] != docs[v][k] and abs((date.fromisoformat(docs[u][k]) - date.fromisoformat(docs[v][k])).days) < 100 for k in ("qualification_date", "payment_date")): gone.add(u)
    return gone


def reissued(e, docs):
    """The payment day of a notice the company sent out again under the very same title, with everything else unchanged and before the first day had come. The second one replaces the first.
    The month in the title may differ: a whole new form, with amount, qualification day and payment day, sent weeks later for a payment that has not come yet, is the correction of the first.
    Notices with other titles that disagree are not touched."""
    ps = sorted((docs[u] for u in e.get("documents") or [] if u in docs and docs[u]["payment_date"]), key=lambda p: p["filed"])
    if len(ps) < 2 or len({p["payment_date"] for p in ps}) != 2 or any(len({p[k] for p in ps if p[k]}) > 1 for k in ("dividend_per_share", "qualification_date")): return ""
    day = ps[-1]["payment_date"]; old, new = [p for p in ps if p["payment_date"] != day], [p for p in ps if p["payment_date"] == day]; kind = lambda p: KIND.sub("", _MONTH.sub("", p["source_title"].upper().replace("_", " ")))
    whole = lambda p: p["dividend_per_share"] > 0 and p["qualification_date"] and p["payment_date"]
    if not any(whole(p) for p in new) or max(p["payment_date"] for p in old) <= min(p["filed"] for p in new): return ""
    if max(p["filed"] for p in old) >= min(p["filed"] for p in new): return ""
    return day if any(all(kind(p) == kind(n) and n["filed"] < p["payment_date"] for p in old) for n in new) else ""


def last_word(e, docs):
    """The payment day on which the company's later papers agree. At least two of them, all filed after every paper that gives another day and before the payment; amount and qualification day unchanged. One later paper alone could be the slip."""
    ps = sorted((docs[u] for u in e.get("documents") or [] if u in docs and docs[u]["payment_date"] and docs[u]["filed"] and docs[u]["filed"] != BULK), key=order)
    if len(ps) < 3 or any(len({p[k] for p in ps if p[k]}) > 1 for k in ("dividend_per_share", "qualification_date")): return ""
    day = ps[-1]["payment_date"]; new = [p for p in ps if p["payment_date"] == day]; old = [p for p in ps if p["payment_date"] != day]
    return day if old and len(new) > 1 and max(map(order, old)) < min(map(order, new)) and ps[-1]["filed"] <= day else ""


MEETING = re.compile(r"(?i)NOTICES?[ _]+OF[ _]+(?:\d{4}[ _]+|THE[ _]+)?(?:ANNUAL[ _]+GENERAL|A\.?G\.?M|EXTRA)")
def meeting_notice(e, docs):
    """The payment day in the notice of the very meeting that approves the dividend, when it is the last paper filed and comes before that day. Meetings get moved, and the payment moves with them: the notice is the later word.
    The paper is known by its title, or because it looks back at the earlier notice itself ("earlier postponed", "given the previous notice to shareholders").
    Only when amount and qualification day are unchanged, and no other paper gives a third day."""
    ps = sorted((docs[u] for u in e.get("documents") or [] if u in docs and docs[u]["payment_date"] and docs[u]["filed"]), key=lambda p: p["filed"])
    if len({p["payment_date"] for p in ps}) != 2 or any(len({p[k] for p in ps if p[k]}) > 1 for k in ("dividend_per_share", "qualification_date")): return ""
    day = ps[-1]["payment_date"]; old, new = [p for p in ps if p["payment_date"] != day], [p for p in ps if p["payment_date"] == day]
    if max(p["filed"] for p in old) >= min(p["filed"] for p in new) or ps[-1]["filed"] == BULK: return ""
    return day if any((MEETING.search(p["source_title"]) or p.get("later_word")) and p["filed"] <= day for p in new) else ""


def tax_of(row, papers):
    """The tax words of the papers of this very dividend: same company and amount, and the same qualification day or filed within 100 days of it."""
    q = row["qualification_date"] or row["payment_date"] or row["filed"]; use = []
    for p in papers:
        if p["ticker"] != row["ticker"] or abs(p["dividend_per_share"] - float(row["dividend_per_share"])) > 1e-6: continue
        if p["qualification_date"] == q or p["filed"] and q and abs((date.fromisoformat(p["filed"]) - date.fromisoformat(q)).days) <= 100: use.append((p["filed"], basis(p["tax_words"]), is_correction(p["tax_words"])))
    return settle(use)


def books_free(folders):
    """{(company, financial year, "total" or "final"): url} of the annual reports that say their dividend carries no withholding tax. Reports that are only on a company's own site are read by a person and listed
    in data/official/tax_statements.csv with their own words; they pass through the same reading as every other report."""
    out = {}
    with open(Path(__file__).resolve().parent.parent / "data/official/tax_statements.csv", newline="") as f:
        for r in csv.DictReader(f):
            for y in year_free([r["words"]], int(r["financial_year"]) + 1): out[r["ticker"], y, "total"] = r["source_url"]
    for folder in folders:
        for b in lines(folder, "BOOK"):
            for kind, say in (("total", year_free), ("final", final_free)) if b["who"] else ():
                for y in say(b.get("tax") or [], int((b["filed"] or "0")[:4])): out.setdefault((b["who"], y, kind), b["url"])
    return out


def of_year(row):
    """The financial years a dividend can belong to: an interim of the same year, a final of the year before."""
    d = row["qualification_date"] or row["payment_date"] or row["filed"]; y = int(d[:4]); kind = (row["dividend_type"] or "").lower()
    return [y - 1] if kind.startswith("final") else [y] if kind.startswith("interim") else []


def as_dict(e): return dict(e) if isinstance(e, dict) else {k: getattr(e, k, "") for k in ("ticker", "dividend_per_share", "currency", "dividend_type", "qualification_date", "payment_date", "status", "source_url", "unverified", "hold_reason", "review_reason")}


def main():
    from .assemble import assemble
    src, out = sys.argv[1], Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True); docs, nameless = readings(src); gone = replaced(docs); docs = {u: p for u, p in docs.items() if u not in gone}; print("papers replaced within the day", len(gone)); papers = list(docs.values())
    published, held = assemble(papers); published, held = [as_dict(e) for e in published], [as_dict(e) for e in held]; rows = []
    for e in published:
        p, near = proof(e, papers); rows.append({**{k: e.get(k, "") for k in FIELDS}, "proof": p, "documents": len({x["source_url"] for x in near})})
    opened, bare, echo, disputed = sort_held(held, rows, {u: p["filed"] for u, p in docs.items()}); held = disputed
    for name, es in (("payment_open", opened), ("amount_only", bare)):
        for e in es: rows.append({**{k: e.get(k, "") for k in FIELDS}, "proof": name, "documents": len(e.get("documents") or [1]), "payment_date": e.get("payment_date") or "" if name == "amount_only" and not any(u.startswith("payment_date") for u in e.get("unverified") or []) else "", "qualification_date": e.get("qualification_date") if name == "payment_open" else "", "note": "; ".join(e.get("unverified") or [])[:300]})
    for r, e in zip([r for r in rows if r["proof"] == "payment_open"], opened):
        day = reissued(e, docs)
        if day: r.update(payment_date=day, proof="two_documents", note="the company sent the notice again with this payment day; the earlier notice gave another"); continue
        day = meeting_notice(e, docs)
        if day: r.update(payment_date=day, proof="two_documents", note="payment day from the later notice of the meeting; the first notice gave another"); continue
        day = last_word(e, docs)
        if day: r.update(payment_date=day, proof="two_documents", note="payment day on which the later papers agree; the first gave another")
    for p in sorted((p for p in papers if p.get("moved") and p["filed"]), key=lambda p: p["filed"]):      # a notice that only moves the payment: applied as the live collector applies it, to exactly one dividend of the company
        r = target_event(rows, p["ticker"], p["moved"][0], date.fromisoformat(p["filed"])); day = p["moved"][1]
        if r and r["payment_date"] != day and p["filed"] <= day and r["qualification_date"] and 0 <= (date.fromisoformat(day) - date.fromisoformat(r["qualification_date"])).days <= 300: print("payment moved", r["ticker"], r["payment_date"], "->", day); r["payment_date"] = day; r["note"] = "; ".join(x for x in (r.get("note"), "payment day moved by the company's later notice " + p["source_url"]) if x)
    print("repeats of a dividend already listed", len(echo))
    for r in rows: r["tax"], n = tax_of(r, papers); r["note"] = "; ".join(x for x in (r.get("note"), n) if x)
    free = books_free([src] + [a for i, a in enumerate(sys.argv) if sys.argv[i - 1] == "--books"])
    for r in rows:
        hit = next((free[r["ticker"], y, k] for y in of_year(r) for k in ("total", *(["final"] if r["dividend_type"].startswith("final") else [])) if (r["ticker"], y, k) in free), None) if r["tax"] == "pioneer" else None
        if hit: r["tax"] = "exempt"; r["note"] = "; ".join(x for x in (r["note"], "the annual report says this dividend carries no withholding tax: " + hit) if x)
    print("tax", Counter(r["tax"] for r in rows))
    rows.sort(key=lambda r: (r["ticker"], r["qualification_date"] or r["payment_date"] or r["filed"]))
    with open(out / "historical_dividends.csv", "w", newline="", encoding="utf-8") as f: w = csv.DictWriter(f, FIELDS); w.writeheader(); w.writerows(rows)
    json.dump([{k: p.get(k, "") for k in ("ticker", "dividend_per_share", "currency", "qualification_date", "payment_date", "filed", "source_url", "source_title", "unverified")} for p in papers if p["qualification_date"]], open(out / "papers.json", "w"), indent=0, ensure_ascii=False)
    json.dump(held, open(out / "historical_held.json", "w"), indent=0, default=str, ensure_ascii=False)
    print("papers", len(docs), "nameless with an amount", len(nameless), "dividends", len(rows), "held", len(held)); print(Counter(r["proof"] for r in rows))
    print("by year", sorted(Counter((r["qualification_date"] or r["payment_date"] or r["filed"])[:4] for r in rows).items()))
    if "--live" in sys.argv:
        live = list(csv.DictReader(open(sys.argv[sys.argv.index("--live") + 1], encoding="utf-8-sig"))); mine = defaultdict(list)
        for r in rows: mine[r["ticker"]].append(r)
        c, wrong = Counter(), []
        for l in live:
            m = [r for r in mine[l["ticker"]] if r["qualification_date"] == l["qualification_date"]]; ok = [r for r in m if abs(float(r["dividend_per_share"]) - float(l["dividend_per_share"])) < 1e-6 and r["currency"] == l["currency"]]
            k = "same" if ok else "different amount" if m else "not here"; c[k] += 1
            if k == "different amount": wrong.append((l["ticker"], l["qualification_date"], l["dividend_per_share"], [r["dividend_per_share"] for r in m]))
        print("against the live feed", c); [print("  DIFFERENT", *w) for w in wrong]


if __name__ == "__main__": main()
