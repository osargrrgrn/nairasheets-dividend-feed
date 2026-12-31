"""Bonus issues, splits and share reconstructions, for every issuer, from official NGX documents.

Step 2 of the share-action collector. Each document is read on its own into "readings": one statement, with the words that make it. The actions are then
built from the whole set in one step, in an order that does not depend on which document came first. The same rules hold for every issuer; nothing here
knows a company, a document number or an expected ratio.

A stage is only ever set by a document that says so:
    ANNOUNCED   a board, a notice or the exchange's calendar proposes it
    APPROVED    the shareholders passed it
    COMPLETED   bonus: a document says the shares were CREDITED to holders; reconstruction: the exchange says it was completed and the new shares listed
    CANCELLED   a document cancels it
The day the exchange adds bonus shares to its list is kept as the listing date. It is not the day an investor was credited, and is never used as one.
A date nobody published stays empty.
"""
import json
import re
from collections import defaultdict
from datetime import date
from functools import lru_cache
from math import gcd
from pathlib import Path

WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
WORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "everyone": 1, "every one": 1, "hundred": 100, "ninety": 90, "ninety nine": 99, "ninety-nine": 99})
_W = "|".join(sorted((w.replace(" ", r"\s+") for w in WORDS if w != "zero"), key=len, reverse=True))
N = rf"(?:\d{{1,3}}(?![\d,.%]\d)|{_W})"
MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}
MON = "|".join(MONTHS)
_DAY = r"(\d{1,2})\s*(?:st|nd|rd|th|[\"“”'‘’`*°™®]{1,2})?"
DATE = rf"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day\s*,?\s*(?:the\s+)?)?(?:{_DAY}\s*,?\s*(?:day\s+)?(?:of\s+)?({MON})\s*,?\s*(20\d\d)|({MON})\s+{_DAY}\s*,?\s*(20\d\d)|(\d{{1,2}})\s*/\s*(\d{{1,2}})\s*/\s*(20\d\d|\d\d(?!\d)))"
SAME_ACTION_DAYS = 45


def to_date(m, base=0, us=False):
    """ISO date from a DATE match. Numeric dates are day first, as NGX prints them, except in calendars that write the month first (`us`)."""
    g = m.groups()[base:base + 9]
    try:
        if g[0]: return date(int(g[2]), MONTHS[g[1].lower()], int(g[0])).isoformat()
        if g[3]: return date(int(g[5]), MONTHS[g[3].lower()], int(g[4])).isoformat()
        y = int(g[8]); y += 2000 if y < 100 else 0
        a, b = int(g[6]), int(g[7])
        return (date(y, a, b) if us else date(y, b, a)).isoformat()
    except (TypeError, ValueError):
        return ""


def find_date(text, us=False):
    m = re.search(DATE, text, re.I)
    return to_date(m, us=us) if m else ""


TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_UNITS = "one|two|three|four|five|six|seven|eight|nine"
_WORD = rf"(?:(?:{'|'.join(TENS)})[\s-]+(?:{_UNITS})|{_W}|{'|'.join(TENS)}|hundred)"
NUM = rf"(?<![\w.,/₦#])(\d{{1,3}}|{_WORD})(?![\w%]|[.,/]\d)(?!\s*(?:kobo|naira|k\b|%|per\s*cent|days?|years?|months?|billion|million|thousand))"
OF_SHARES = r"(?:\s*\([\w\s-]{1,14}\))?"


def number(s):
    s = re.sub(r"[\s-]+", " ", (s or "").lower()).strip()
    if s.isdigit(): return int(s)
    if s in WORDS: return WORDS[s]
    t = s.split(" ")
    return TENS[t[0]] + (WORDS.get(t[1], 0) if len(t) > 1 else 0) if t[0] in TENS else 100 if s == "hundred" else None


def last_number(text):
    """The number nearest the end of `text` that counts shares; an amount, a date or a nominal value ("50 kobo") is not one."""
    found = None
    for m in re.finditer(NUM, text, re.I):
        after = text[m.end():m.end() + 24]
        if re.match(rf"\s*(?:st|nd|rd|th|[\"“”'‘’*°])?\s*,?\s*(?:day\s+of\s+)?(?:{MON})\b", after, re.I): continue
        v = number(m[1])
        if v: found = v
    return found


def ratio(text, kind="BONUS"):
    """The first ratio the words state."""
    return next(iter(ratios(text, kind)), None)


def ratios(text, kind="BONUS"):
    """Every (new, held) as the words state it, in order. A 1-for-10 reconstruction is (1, 10): one share replaces ten. The number of new shares is the last share
    count written before "for every", so money, dates and nominal values earlier in the sentence are not mistaken for it."""
    t = re.sub(r"\s+", " ", text)
    hits = []
    if kind == "SPLIT":
        for m in re.finditer(rf"cancellation\s+of\s+{NUM}(?:(?!\bout\b).){{0,70}}?out\s+of\s+(?:every\s+)?{NUM}", t, re.I):
            gone, of = number(m[1]), number(m[2])
            if gone and of and gone < of: hits.append((m.start(), of - gone, of))
        for m in re.finditer(rf"(?:every|each|consolidat\w*(?:\s+of)?)\s+{NUM}(?:(?!\b(?:into|to)\b|\.\s+[A-Z]).){{0,150}}?\b(?:in)?to\s+{NUM}{OF_SHARES}\s*(?:new\s+|ordinary\s+|shares?)", t, re.I):
            hits.append((m.start(), number(m[2]), number(m[1])))
        for m in re.finditer(rf"{NUM}{OF_SHARES}\s*(?:existing\s+|ordinary\s+)*shares?(?:(?!\binto\b|\.\s+[A-Z]).){{0,90}}?consolidated\s+into\s+{NUM}", t, re.I):
            hits.append((m.start(), number(m[2]), number(m[1])))
    for m in re.finditer(rf"\bfor\s*(?:every\s*one|(?:every|each)\s*(?:\(\s*)?{NUM})", t, re.I):
        before = re.split(r"[.;:]\s+(?=[A-Z])", t[max(0, m.start() - 130):m.start()])[-1]
        new = last_number(before)
        held = number(m[1]) if m[1] else 1
        if new and held: hits.append((m.start(), new, held))
    for m in re.finditer(rf"{NUM}{OF_SHARES}\s*(?:(?:new|bonus|additional|ordinary|shares?|units?)\s+){{0,4}}for\s+{NUM}", t, re.I):
        hits.append((m.start(), number(m[1]), number(m[2])))
    for m in re.finditer(r"\bbonus\s+(?:shares?\s+|issue\s+){0,2}(?:of\s+)?(\d{1,2})\s?:\s?(\d{1,3})\b(?!\s*(?:am|pm|:))", t, re.I):   # "a bonus share of 1:8"
        hits.append((m.start(), int(m[1]), int(m[2])))
    return list(dict.fromkeys((n, h) for _, n, h in sorted(hits) if n and h and 0 < n <= 100 and 0 < h <= 200))


def share_counts(text, stated=None):
    """(before, after, multiple) from the share totals of a reconstruction. Only two totals that are whole multiples of each other count, so the figures can
    prove the ratio. The number of shares CANCELLED is never taken for the number before: where the text speaks of cancelling, either the three figures must
    add up (before = after + cancelled) or the words must already have given the ratio."""
    big = []
    for m in re.finditer(r"(?<![\d.,₦])(?<!N)(\d{1,3}(?:,\s?\d{3}){2,3})(?![\d]|,\d|\.\d)", text):
        v = int(re.sub(r"\D", "", m[1]))
        if v not in big: big.append(v)
    pairs = []
    for i, x in enumerate(big):
        for y in big[i + 1:]:
            hi, lo = max(x, y), min(x, y); k = round(hi / lo)
            if 2 <= k <= 200 and abs(hi / lo - k) < 1e-4: pairs.append((hi, lo, k))
    if stated: return next((p for p in pairs if p[2] * stated[0] == stated[1]), None)
    whole = [p for p in pairs if any(abs(p[0] - p[1] - z) <= 5 for z in big if z not in p[:2])]
    if whole: return whole[0]
    if re.search(r"(?i)cancel", text) or len({p[2] for p in pairs}) != 1: return None
    first = re.search(re.sub(r",", r",\\s?", f"{pairs[0][0]:,}"), text)
    said = text[max(0, first.start() - 170):first.start()] if first else ""
    return pairs[0] if re.search(r"(?i)\b(?:from|entire|current|existing|before|prior|pre-|outstanding|delist\w+)\b", said) else None


# ---- who ---------------------------------------------------------------------------------------------------------------------------------------
_NOISE = {"PLC", "LTD", "LIMITED", "NIGERIA", "NIGERIAN", "NIG", "COMPANY", "CO", "THE", "OF", "AND", "INC", "INCORPORATED"}
_JUNK = {"NEWS", "VENUE", "ADVISED", "LAGOS", "ABUJA", "STATE", "ROAD", "STREET", "SUITES", "ACTION", "ACTIONS", "ACCOUNT", "ACCOUNTS", "EXCHANGE", "REPORT", "LIST", "COURT", "LISTING", "ISLAND", "DECLINERS", "GAINERS", "EACH"}
_index = None
OFFICIAL = Path(__file__).resolve().parent.parent / "data" / "official"


@lru_cache(None)
def official_names():
    """{today's or last symbol: {symbols, names, first, last, listed}}: every company on the exchange's own lists since 2000, renamed ones joined by their shares."""
    try: return json.loads((OFFICIAL / "official_names.json").read_text(encoding="utf-8"))
    except FileNotFoundError: return {}


@lru_cache(None)
def _current():
    return {s: i for i, v in official_names().items() for s in v["symbols"]}


def _tokens(name):
    n = re.sub(r"\([^)]*\)", " ", (name or "").upper().replace("&", " AND "))
    return [w for w in re.sub(r"[^A-Z0-9]+", " ", n).split() if w not in _NOISE]


def _aliases():
    global _index
    if _index is None:
        from .tickers import ALIASES
        by, squashed = {}, {}
        for n, t in sorted(ALIASES.items()):
            k = tuple(_tokens(n))
            if not k: continue
            by.setdefault(k, set()).add(t); squashed.setdefault("".join(k), set()).add(t); squashed.setdefault(t, set()).add(t)
            squashed.setdefault(re.sub(r"[^A-Z0-9]", "", n.upper().replace("&", "AND")), set()).add(t)
        # the exchange's own names, old and new: a filing made under a former name belongs to the same company
        for i, v in official_names().items():
            for n in v["names"] + v["symbols"]:
                k = tuple(_tokens(n))
                # the documents start in 2013. One word is not enough to name a company that had left the exchange before then ("Ecobank" today is not Ecobank Nigeria Plc)
                if not k or (len(k) == 1 and v["last"] < "2013"): continue
                by.setdefault(k, set()).add(i); squashed.setdefault("".join(k), set()).add(i)
        now = dict(_current())
        # a symbol of our own making (the exchange never used it) whose company name is on the exchange's list gives way to the exchange's symbol
        for v in list(by.values()):
            ours, theirs = {t for t in v if t not in now}, {now[t] for t in v if t in now}
            if len(theirs) == 1:
                for t in ours: now.setdefault(t, next(iter(theirs)))
        for d in (by, squashed):
            for k in d: d[k] = {now.get(t, t) for t in d[k]}
        _index = by, squashed
    return _index


def issuer(name):
    """(symbol or '', plain name). A name is matched whole, never by one shared word, so 'Fortis Microfinance' can never become 'Fortis Global Insurance'.
    An issuer without a current symbol (delisted, renamed) keeps its own name, so its history is neither lost nor given to someone else."""
    by, squashed = _aliases()
    parts = re.split(r"(?i)\bcorporate[_ ]actions?\b", (name or "").replace("_", " "))
    raw = next((x for x in reversed(parts) if re.search(r"(?i)\bplc\b", x)), parts[0])
    t = _tokens(raw)
    if not t or (all(w.isdigit() for w in t) and not re.search(r"(?i)\bplc\b", raw)): return "", ""
    one = lambda s: next(iter(s)) if s and len(s) == 1 else ""
    hit = one(squashed.get("".join(t))) or one(squashed.get(re.sub(r"[^A-Z0-9]", "", raw.upper().replace("&", "AND"))))
    if hit: return hit, " ".join(t)
    best = max(((k, one(v)) for k, v in by.items() if len(k) >= 2 and one(v) and any(tuple(t[i:i + len(k)]) == k for i in range(len(t) - len(k) + 1))), key=lambda x: (len(x[0]), x[0]), default=None)
    if best: return best[1], " ".join(best[0])
    cut = max([i for i, w in enumerate(t[:-1]) if w.isdigit() or w in _JUNK], default=-1)
    t = t[cut + 1:]
    if t[:2] == ["N", "A"] and len(t) > 2: t = t[2:]
    while len(t) > 1 and len(t[0]) == 1 and len(t[1]) > 3: t = t[1:]
    hit = one(by.get(tuple(t))) or one({x for k, v in by.items() if len(k) == len(t) >= 2 and k[:-1] == tuple(t[:-1]) and len(t[-1]) >= 4 and k[-1].startswith(t[-1]) for x in v})
    return hit or _shortened(t, by) or _by_one_word(t, by), " ".join(t)


def _by_one_word(t, by):
    """"AGM resolutions of Nigerian Enamelware", "ETI group notice": the exchange's own symbol as the first word, or one long word that only one company's name has."""
    if len(t) > 1 and len(t[0]) >= 3 and t[0] in _current() and t[0] not in GENERIC and not _shared_first_word(t[0]): return _current()[t[0]]
    hit = {x for w in t if len(w) >= 8 and w not in GENERIC and w not in _JUNK for v in [_word_owner().get(w)] if v and len(v) == 1 for x in v}
    return next(iter(hit)) if len(hit) == 1 else ""


@lru_cache(None)
def _word_owner():
    own = defaultdict(set)
    for i, v in official_names().items():
        for n in v["names"]:
            k = _tokens(n)
            if len(k) == 1: own[k[0]].add(i)
            for w in k: own[w].add(i) if len(k) == 1 else own[w].add(i + "|part")
    return {w: v for w, v in own.items() if len({x.split("|")[0] for x in v}) == 1 and not any("|part" in x for x in v)}


def _shortened(t, by):
    """A name cut short or abbreviated ("Law Union & Rock Ins", "Regency Alliance"). Every word must agree, in order, from the first word on, and only one company
    may fit; one everyday word is never enough."""
    if not t or (len(t) == 1 and (len(t[0]) < 6 or t[0] in GENERIC)): return ""
    same = lambda a, b: a == b or (min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)) and (a in GENERIC or b in GENERIC or min(len(a), len(b)) >= 5))
    fits = {x for k, v in by.items() if len(k) >= len(t) and k[0] == t[0] and all(same(a, b) for a, b in zip(t, k)) for x in v}
    return next(iter(fits)) if len(fits) == 1 else ""


GENERIC = {"INSURANCE", "ASSURANCE", "CORPORATION", "BANK", "HOLDINGS", "GROUP", "INTERNATIONAL", "INDUSTRIES", "COMMUNICATIONS", "HOTEL", "HOTELS", "OIL", "FUND", "TRUST", "PRODUCTS", "GREAT", "ENERGY", "CEMENT", "FOODS"}


@lru_cache(None)
def _first_words():
    own = defaultdict(set)
    for i, v in official_names().items():
        for n in v["names"]:
            k = re.findall(r"[A-Z0-9]+", n.upper())
            if k: own[k[0]].add(i)
    return own


def _shared_first_word(w):
    """A parent's symbol is often the first word of its subsidiaries' names too. Then the word alone names nobody and the whole name must be read."""
    return len(_first_words().get(w, ())) > 1


def file_issuer(name):
    """NGX file names begin with the document number and the issuer: 41307_NEM_INSURANCE_PLC-CORPORATE_ACTION..."""
    base = re.sub(r"(?i)\.pdf$", "", name).replace("_", " ")
    base = re.sub(r"^\s*\d{2,6}\s+", "", base)
    first = re.match(r"([A-Za-z]{5,12})\b", base)
    if first and first[1].upper() in {t for v in _aliases()[1].values() for t in v} and not _shared_first_word(first[1].upper()): return first[1]
    m = re.match(r"(?i)(.{2,70}?\bPLC\b\.?|.{2,70}?\b(?:FUND|REIT|TRUST|INCORPORATED|HOLDINGS)\b)", base)
    return re.sub(r"\s+", " ", m[1] if m else re.split(r"\s-\s|-", base)[0]).strip()


_LEAD = re.compile(r"(?i)^(?:re[-: ]+)?(?:\d{6}\s+)?(?:nse\s+|ngx\s+)?(?:market\s+bulletin|circular|notification|notice|public\s+notice|press\s+release|completion|proposed|supplementary\s+listing|listing|delisting|lifting|suspension|announcement|disclosure)\b.*?(?=\b[A-Z][\w&'’.]*(?:\s+[\w&'’.()]+){0,6}\s+plc\b)")


def document_issuer(name, text):
    """Who a filing is about. The file name says so in most of the library. In the exchange's bulletins, share-dealing forms and loosely named files it does not
    ("Market Bulletin - Completion of ...", "Notice of 17 AGM signed"), so the document's own text decides: the company named most often, and only if it is
    clearly the one."""
    plain = re.sub(r"(?i)\.pdf$", "", name).replace("_", " ")
    who = file_issuer(name)
    if issuer(who)[0]: return who
    m = re.search(_LEAD, plain)
    if m:
        c = re.match(r"(?i)(.{2,60}?\bplc)\b", plain[m.end():])
        if c: return c[1]
    if re.match(r"\s*\d{3,6}_", name) and re.search(r"(?i)\bplc\b", who): return who          # a numbered filing with a company name we do not know: delisted or renamed
    count = defaultdict(int)
    for c in re.finditer(_CO, text[:12000]):
        t, k = issuer(c[1])
        if t or k: count[(t or k, c[1])] += 1
    best = defaultdict(int); label = {}
    for (k, c), n in count.items(): best[k] += n; label.setdefault(k, c)
    top = sorted(best.items(), key=lambda q: (-q[1], q[0]))
    top = [q for q in top if not re.search(r"(?i)exchange|registrar|securities|clearing|trustee", label[q[0]])]
    return label[top[0][0]] if top and (len(top) == 1 or top[0][1] >= 2 * top[1][1]) else who


def company_before(text, end, span=140):
    """The last 'Something Plc' before a place in the text."""
    seg = text[max(0, end - span):end]
    ms = list(re.finditer(r"([A-Z0-9][A-Za-z0-9&'().,/ -]{1,70}?\b(?:PLC|Plc|plc|FUND|Fund|REIT|INCORPORATED|TRUST)\b\.?)", seg))
    if not ms: return ""
    n = ms[-1][1]
    # drop table words or the previous row's figures in front of the name
    n = re.sub(r"^.*(?:\bN\.?[\d.,]+|\bNIL|\bNil|\bN/A|\d{1,2}/\d{1,2}/\d{2,4}|\bPRICE|\bPrice|\bDATE|\bDate|[•]|\bREPORT|\d{2,}\.\d+|:)\s+", "", n)
    return re.sub(r"^\d{1,2}\.?\s+(?=[A-Za-z])", "", n).strip()


# ---- readings: NGX weekly market report ----------------------------------------------------------------------------------------------------------
_MONEY = r"[N₦]\s?\.?([\d,]*\.?\d+)"
_NAME = rf"((?![N₦]\s?\.?\d)[A-Z0-9](?:(?!\s[N₦]\s?\.?\d)[A-Za-z0-9&'().,/ -]){{1,60}}?)"
_DIV = rf"(?:(?:{_MONEY}|N\s?i?l|NIL|Nil|nil|N/?A|-)\s+)?"


def near_date(text, week):
    """NGX has printed these dates both day-first and month-first, sometimes in one year. The report's own week settles which: a price is adjusted in the
    week the report covers. If neither reading falls near that week, or the week is unknown, the date is kept only when it can be read one way."""
    m = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(20\d\d)", text or "")
    if not m: return find_date(text or "")
    a, b, y = int(m[1]), int(m[2]), int(m[3]); got = []
    for d, mo in ((a, b), (b, a)):
        try: got.append(date(y, mo, d))
        except ValueError: pass
    if week and _d(week): got = [g for g in got if abs((g - _d(week)).days) <= 21] or (got if len(got) == 1 else [])
    if not got or (len(set(got)) > 1 and not week): return ""
    return min(got, key=lambda g: abs((g - _d(week)).days) if week else 0).isoformat()


def weekly_adjustments(t, week=""):
    """Rows of the price adjustment table that carry a bonus. Three layouts since 2014, and one sentence form."""
    out = []
    rat = rf"(\d{{1,3}})\s+(?:for|FOR|For)\s+(\d{{1,3}})"
    new = re.compile(rf"(\d{{1,2}}/\s?\d{{1,2}}/\s?20\d\d)\s+{_NAME}\s+{_MONEY}\s+{_DIV}{rat}\s+{_MONEY}")
    std = re.compile(rf"{_NAME}\s+(?:(\d{{1,2}}/\s?\d{{1,2}}/\s?20\d\d)\s+)?{_MONEY}\s+{_DIV}{rat}\s+{_MONEY}")
    old = re.compile(rf"{_NAME}\s+(\d{{1,2}}/\d{{1,2}}/20\d\d)\s+(?:{_MONEY}|NIL|Nil|NA|N/A)\s+{rat}\s+(?:\S+\s+)?(?:\S+\s+)?{_MONEY}")
    say = re.compile(rf"price\s+of\s+([A-Za-z0-9&'(). -]{{3,70}}?)\s+was\s+adjusted\s+on\s+(?:the\s+)?({DATE})[^.]{{0,40}}?(?:scrip|bonus)\s+issue\s+of\s+{rat}[^.]*\.\s+The\s+last\s+close\s+price\s+was\s+{_MONEY}[^N]{{0,40}}{_MONEY}", re.I)
    used = []
    def add(m, name, day, last, div, a, b, ex):
        if any(m.start() < e and m.end() > s for s, e in used): return
        used.append((m.start(), m.end()))
        name = re.sub(r"\s+\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*20\d\d\s*$", "", name)
        name = re.sub(r"^.*(?:Price|PRICE|DATE|Nil|NIL|N/A|N[\d.,]+|\d{2}/\d{4})\s+", "", name); name = re.sub(r"^\d{1,2}\.?\s+(?=[A-Za-z])", "", name)
        f = lambda v: float(v.replace(",", "")) if v else None
        out.append(dict(kind="BONUS", role="price_adjustment", company=name.strip(), ratio=(int(a), int(b)), week=week, ex=near_date(day, week), last_close=f(last), dividend=f(div) or 0.0, ex_price=f(ex), quote=t[max(0, m.start() - 10):m.end()]))
    for m in new.finditer(t): add(m, m[2], m[1], m[3], m[4], m[5], m[6], m[7])
    for m in old.finditer(t): add(m, m[1], m[2], None, m[3], m[4], m[5], m[6])
    for m in std.finditer(t): add(m, m[1], m[2], m[3], m[4], m[5], m[6], m[7])
    for m in say.finditer(t): add(m, m[1], m[2], m[m.lastindex - 1], None, m[m.lastindex - 3], m[m.lastindex - 2], m[m.lastindex])
    return out


def weekly_calendar(t):
    """The exchange's corporate-action calendar: '... Proposed Bonus: 1 for 5, Qualification Date: ... Closure Date: ...'."""
    dates = [re.split(r"\s*/\s*", x) for x in re.findall(r"\d{1,2}\s*/\s*\d{1,2}\s*/\s*20\d\d", " ".join(re.findall(r"(?i)(?:qualification|register|AGM|payment)\s+date\s*:?\s*(\S+)", t)))]
    us = any(int(d[1]) > 12 for d in dates) and not any(int(d[0]) > 12 for d in dates)
    t = re.sub(r"(?i)(proposed\s+bonus\s*:?\s*\d+\s+for\s+\d)\s(\d\s*,)", r"\1\2", t)   # "1 for 1 0," is a broken "1 for 10,"
    out = []
    for m in re.finditer(rf"(?i)proposed\s+bonus\s*:?\s*({N})\s*(?:\(\w+\)\s*)?for\s+({N})\b", t):
        tail = re.split(r"(?i)proposed\s+(?:interim\s+|final\s+)?(?:dividend|distribution)|for further inquiries", t[m.end():m.end() + 420])[0]
        q = re.search(rf"(?i)qualification\s+date\s*:?\s*({DATE})", tail); c = re.search(r"(?i)(?:closure(?:\s+of\s+register)?(?:\s+date)?)\s*:?\s*(.{0,80})", tail)
        head = t[max(0, m.start() - 300):m.start()]
        cut = max([head.rfind(x) for x in ("Venue", "VENUE", "p.m", "a.m", "noon", "NEWS")] + [0])
        name = company_before(head[cut:], len(head[cut:]), 300) or company_before(head, len(head), 300)
        first = re.match(r"(?i)\W*(\d{1,2})\s*(?:st|nd|rd|th)?\s*[-–—to ]+\s*(?:\w+day,?\s*)?" + _DAY + rf"\s*(?:of\s+)?({MON})\s*,?\s*(20\d\d)", c[1]) if c else None
        closure = ""
        if first:
            try: closure = date(int(first[4]), MONTHS[first[3].lower()], int(first[1])).isoformat()
            except ValueError: pass
        elif c: closure = find_date(c[1], us)
        out.append(dict(kind="BONUS", role="proposed", company=name, ratio=(number(m[1]), number(m[2])), qualification=to_date(q, 1, us) if q else "", closure=closure, quote=t[max(0, m.start() - 160):m.end() + 160]))
    return out


def _own_sentence(s):
    """The sentence that speaks of the bonus, with the one before it only when it continues it ("This arose from ..."). Two companies' news often stand side by side in
    a report; without this, one company's listing is joined to the next company's bonus."""
    parts = re.split(r"(?<=[a-z0-9)]{2})\.\s+(?=[A-Z…•])|…|•", s)
    for i, x in enumerate(parts):
        if not re.search(r"(?i)\b(?:bonus|scrip)\b", x): continue
        added = r"(?i)\b(?:added|listed|admitted)\b"
        if re.search(added, x): return x
        if i and re.match(r"(?i)\s*(?:this|these|the\s+(?:additional\s+|new\s+)?shares)\b", x) and re.search(added, parts[i - 1]): return parts[i - 1] + ". " + x
    return ""


def weekly_listing(t, day):
    """Bonus shares added to the exchange's list."""
    out = []
    for m in re.finditer(r"(?i)[^.•]*?\b(?:bonus|scrip)\s+(?:issue|shares?)[^•]{0,260}?(?:\badded\b|\blisted\b|\badmitted\b)[^•]{0,260}?(?:\.\s|$)|(?:total|additional)[^•]{0,220}?(?:\badded\b|\blisted\b|\badmitted\b)[^•]{0,260}?\b(?:bonus|scrip)\s+(?:issue|shares?)?[^•]{0,120}?(?:\.\s|$)|total\s+of[^.•]{0,120}?added[^.•]{0,140}?\d+\s+for\s+\d+\s+bonus[^•]{0,60}?(?:\.\s|$)", t):
        s = _own_sentence(m[0])
        if not s or re.search(r"(?i)scrip\s+(?:dividend|unit)|rights\s+issue|proposed\s+bonus|bonus\s+ex-?|last\s+close", s): continue
        r = ratio(s)
        units = re.search(r"(?i)(?:total\s+(?:volume|quantity)?\s*(?:of)?|additional)\s*([\d,]{6,})", s)
        names = re.findall(r"((?:[A-Z][A-Za-z0-9&'.()-]*\s+(?:(?:and|of|for|&)\s+)?){1,8}(?:PLC|Plc))", s)
        names = [re.sub(r"^(?:The|Similarly|Sequel|Also|A|Total|Exchange|Equity|LISTING|SUPPLEMENTARY|EQUITY)\s+", "", n) for n in names]
        if not names:
            names = [company_before(t, m.start(), 200)]
        d = re.search(rf"(?i)\b(?:on|in)\s+(?:the\s+)?({DATE})", s)
        out.append(dict(kind="BONUS", role="listed", company=names[0], ratio=r, listing=to_date(d, 1) if d else "", choice=bool(CHOICE.search(s)), week_ended=day, units=int(units[1].replace(",", "")) if units else None, quote=s.strip()[:420]))
    return out


RECON = re.compile(r"(?i)re-?\s?const\s?ruct\w*|re-?const\s?ru\s?ct\w*|consolidation\s+of\s+(?:every|its|the\s+(?:issued|existing)?)[^.]{0,30}shares|share\s+consolidation|\b(?:share|stock)\s+split|sub-?division\s+of\s+(?:the\s+|its\s+)?(?:\w+\s+){0,3}shares")
_T = r"(?:[A-Z][A-Za-z0-9'()-]*(?![A-Za-z0-9'().-])|[A-Z][A-Za-z]{0,3}\.)"
_CO = rf"((?:{_T}|&)(?:\s+(?:{_T}|&|and|of|for)){{0,7}}\s+(?:PLC|Plc|plc))\b"


def reconstruction(t, filed, who=""):
    """A split, consolidation or reconstruction in a bulletin or a company notice. Never from a price: the words must say it."""
    out = []
    parts = [t] if who else [x for x in re.split(r"(?=\b(?:For\s+Further\s+Inquiries))", t)]
    text = " ".join(re.sub(r"For\s+Further\s+Inquiries.{0,60}?Department\s+Page\s+\d+(?:\s+Copyright.{0,80}?Reserved\.)?(?:\s+WEEKLY\s+REPORT)?", " ", x) for x in parts)
    text = re.sub(r"\s+", " ", text)
    done_spans = []
    for m in RECON.finditer(text):
        if any(a <= m.start() <= b for a, b in done_spans): continue
        a, b = max(0, m.start() - 330), min(len(text), m.end() + 1700)
        name = who
        if not who:
            # a company named in a price table (its name is followed by prices) or an adviser is not the subject of the notice
            named = [x for x in re.finditer(_CO, text[a:b]) if not re.match(r"\.?\s*(?:\[[A-Z]+\]\s*)?(?:N\s?)?\d+[.,]\d", text[a + x.end():a + x.end() + 20]) and not re.search(r"(?i)exchange|clearing|securities|registrar", x[1])]
            at = m.start() - a
            near = sorted((at - x.end() if x.end() <= at else (x.start() - at) * 1.5, x.start(), x[1]) for x in named)
            if not near: continue
            name = near[0][2]
            # stop at the first other company on either side: one company's figures must never be read into another's
            other = [x for x in named if issuer(x[1])[1].split(" ")[:1] != issuer(name)[1].split(" ")[:1]]
            hi = min([a + x.start() for x in other if x.start() > at], default=b); lo = max([a + x.end() for x in other if x.end() <= at], default=a)
            # "Name Plc: Completion of ..." is the title of the notice, so the notice starts there
            title = [x.start() for x in named if x.end() <= at and re.match(r"\s*(?:\([A-Za-z& ]+\)\s*)?[-–—:]\s", text[a + x.end():a + x.end() + 30]) and x not in other]
            a, b = max([lo] + [a + x for x in title]), hi
        s = text[a:b]
        done_spans.append((m.start(), b))
        r = ratio(s, "SPLIT"); c = share_counts(s, r)
        if c and not r: r = (1, c[2])
        if not c and re.search(r"(?i)no\s+impact\s+on\s+the\s+number\s+of\s+(?:outstanding\s+)?shares", s): continue   # only the nominal value changed
        if r and r[0] >= r[1] and not re.search(r"(?i)(?:share|stock)\s+split|sub-?divi", s): r = None   # a reconstruction reduces the shares; more shares needs the word "split"
        done = re.search(r"(?i)(?:completion|completed|conclusion|concluded)[^.]{0,90}re-?const|re-?const\w*[^.]{0,130}(?:has|have|been)\s+(?:been\s+)?(?:completed|concluded)|(?:was|were|been)\s+delisted|delisting\s+of\s+[\d,]+|re-?listing\s+of\s+the\s+reconstructed|lift\w*\s+(?:of\s+)?(?:the\s+)?(?:full\s+)?suspension|suspension[^.]{0,160}(?:was|been)\s+lifted", s)
        when = re.search(rf"(?i)(?:lifted|resumed|listed|delisted|occurred)\s*(?:on|with\s+effect\s+from|effective)?\s*,?\s*(?:on\s+)?(?:the\s+)?({DATE})", s) or re.search(rf"(?i)(?:lifted|listed|delisted)[^.]{{0,260}}?(?:on|effective)\s+(?:\w+,\s*)?({DATE})", s)
        q = re.search(rf"(?i)qualification\s+date[^.]{{0,140}}?({DATE})", s)
        halt = re.search(rf"(?i)suspen\w+[^.]{{0,140}}?({DATE})", s)
        if not (r or done or q or halt): continue
        out.append(dict(kind="SPLIT", role="completed" if done else "approved" if re.search(r"(?i)approv\w+\s+(?:of|by)\s+(?:the\s+)?shareholders|approval\s+received\s+from\s+(?:the\s+)?(?:Company\S*\s+)?shareholders|special\s+resolutions?\s+passed", s) else "proposed", company=name, ratio=r, counts_prove=bool(c and r and c[2] * r[0] == r[1]),
                        qualification=to_date(q, 1) if q else "", effective=to_date(when, 1) if when and done else "", suspended=to_date(halt, 1) if halt else "", before=c[0] if c else None, after=c[1] if c else None, quote=s[:1600]))
    return out


# ---- readings: company filings --------------------------------------------------------------------------------------------------------------------
PASSED = re.compile(r"(?i)RESOLUTIONS?[_ ]PASSED|PASSED[_ ]RESOLUTION|AGM[_ ]RESOLUTION|EGM[_ ]RESOLUTION|MEETING[_ ]RESO|RESOLUTIONS?[_ ](?:OF|AT|FROM)\b|RESOLUTIONS?[_ ](?:OF|AT|FROM)[_ ]|POST[_ ]AGM|OUTCOME[_ ]OF|BUSINESS[_ ]TRANSACTED|PROCEEDINGS")
HOLDERS = re.compile(r"(?i)AGM|EGM|ANNUAL|GENERAL|EXTRA[- _]?ORDINARY|COURT[_ -]ORDERED|\d+(?:ST|ND|RD|TH)[_ ]A")
# The regulator refused it, so it never happened although the holders had passed it. Scans often read "a" as "o".
REFUSED = re.compile(r"(?i)(?:declined\s+(?:to\s+(?:[ao]pprove|register)|by\s+(?:the\s+)?(?:Securities|SEC))|(?:SEC|Commission)\b[^.]{0,60}(?:refus\w+|rejected|did\s+not\s+[ao]pprove)|bonus\s+sh[ao]res[^.]{0,60}c[ao]nnot\s+be\s+issued)")
ROUND = [("ROUND_UP", r"round(?:ed|ing)?\s*-?\s*up(?:wards?)?"), ("ROUND_DOWN", r"round(?:ed|ing)?\s*-?\s*down(?:wards?)?|fraction\w*[^.]{0,60}(?:shall|will|to)\s+be\s+(?:disregarded|ignored)"), ("NEAREST", r"round\w*\s+to\s+the\s+nearest"), ("CASH", r"fraction\w*[^.]{0,120}(?:in\s+cash|cash\s+(?:equivalent|payment)|proceeds)")]


def fraction_rule(t):
    for m in re.finditer(r"(?i)fraction\w*", t):
        w = t[max(0, m.start() - 160):m.end() + 260]
        for rule, pat in ROUND:
            if re.search("(?i)" + pat, w): return rule, w.strip()
    return "", ""


def credit_day(text):
    """The day the shares were credited, only where the words tie the day to the crediting. "Credited ... held as at 10 June" gives the qualification date, not this."""
    m = re.search(rf"(?i)credited\b((?:(?!\bheld\b|\bas\s+at\b|\bqualif|\bregister\b)[^.]){{0,140}}?)\b(?:on|with\s+effect\s+from|effective)\s+(?:the\s+)?({DATE})", text)
    return to_date(m, 2) if m else ""


ACCOUNTS = re.compile(r"(?i)financial[_ -]*statement|annual[_ -]*report|half[_ -]*year|quarter|\bq[1-4]\b|_q[1-4]_|audited|unaudited")
# the holder could take cash instead: the shares went only to those who asked, so nobody's holding can be worked out from the ratio
CHOICE = re.compile(r"(?i)bonus\s+or\s+[N₦\d][\d.,]*\s*(?:kobo|naira|per)|chose\s+the\s+option\s+of\s+(?:bonus|scrip)|(?:option|elect\w*)\s+(?:to\s+receive|of\s+receiving)[^.]{0,60}(?:scrip|shares\s+(?:instead|in\s+lieu))|scrip\s+dividend\s+election")
# a prospectus or rights circular lists past bonuses in its share capital history ("1 for 4 bonus issue 2013 1,000,000,000.00 ..."). That is history, not news
_HISTORY = re.compile(rf"(?i){N}\s+for\s+(?:every\s+)?{N}\s+bonus(?:\s+issue)?\s*(?:in\s+)?(?:19|20)\d\d\b(?=[\s\d,.\-–]*\d{{1,3}}(?:,\d{{3}}){{2}})")


def filing(name, text, filed, who=None):
    """What one company filing says about a bonus issue. Any wording that gives a ratio next to a bonus, or a capitalisation of reserves, is read."""
    out = []
    title = re.sub(r"(?i)\.pdf$", "", name).replace("_", " ")
    t = title + " . " + re.sub(r"\s+", " ", text) if re.search(r"(?i)bonus", title) else re.sub(r"\s+", " ", text)
    withdrawn = re.search(r"(?i)\b(?:cancell?\w*|withdraw\w*|rescin\w*|reversal|revocation)\b.{0,60}\bbonus|\bbonus\b.{0,40}\b(?:cancell?\w*|withdraw\w*|rescin\w*)", title)
    who = who or file_issuer(name)
    if re.search(r"(?i)\bbonus\b", t): talks = r"(?i)bonus|capitali[sz]"
    elif not RECON.search(t): talks = r"(?i)capitali[sz]"
    else: return out
    t = _HISTORY.sub(" ", t)
    # "... be capitalised ... and appropriated to members in the proportion of one share for every six": the ratio can be a long sentence away from "bonus"
    for m in re.finditer(r"(?i)\bbonus\b|\bin\s+(?:the\s+)?proportion\s+of\b|\b(?:ratio|basis)\s+of\b|\bbeing\s+(?=\d+\s+new\s+shares)", t):
        if m[0].lower() != "bonus" and (not re.search(talks, t[max(0, m.start() - 1500):m.end() + 700]) or re.search(r"(?i)\brights?\s+(?:issue|offer)|re-?construct|consolidat\w+\s+of\s+(?:every|the)", t[max(0, m.start() - 400):m.end() + 200])): continue
        w = t[max(0, m.start() - 170):m.end() + 420]
        r = ratio(t[m.start():m.end() + 330]) or ratio(t[max(0, m.start() - 170):m.end() + 40])
        if not r or r[0] > max(20, r[1]): continue
        near = t[max(0, m.start() - 90):m.start() + 60]
        if re.search(r"(?i)\brights?\s+(?:issue|offer)\w*\s+(?:was|were|is)\b[^.]{0,60}$", t[max(0, m.start() - 20):m.start() + 340].split(" for ")[0]) and m[0].lower() == "bonus": continue      # the ratio belongs to a rights issue
        gone = re.search(r"(?i)\b(?:hereby\s+)?(?:cancels?|cancell?ed|cancellation\s+of|rescinds?|rescinded|withdraws?|withdrawn|reversal\s+of)\s+(?:the\s+)?(?:previously\s+)?(?:approved\s+|proposed\s+)?(?:issue\s+of\s+)?bonus|bonus[^.]{0,60}(?:has\s+been|is\s+hereby|was)\s+(?:cancell?ed|rescinded|withdrawn)", t[max(0, m.start() - 90):m.end() + 160])
        paid = re.search(rf"(?i)bonus\s+(?:shares?|issue)[^.]{{0,140}}(?:have|has|were|was)\s+(?:been\s+)?(?:duly\s+)?credited[^.]{{0,160}}", w)
        lst = re.search(rf"(?i)(?:were|was|have\s+been|has\s+been)\s+(?:(?:on\s+)?{DATE}\s*,?\s*)?(?:duly\s+)?listed", w) and re.search(r"(?i)LISTING", name)
        q = re.search(rf"(?i)(?:qualification\s+date|close\s+of\s+business)\s*(?:is|:|of|on|as\s+(?:at|on))?\s*(?:on\s+)?({DATE})", t[m.start():m.end() + 700]) or re.search(rf"(?i)register\s+of\s+members?[^.]{{0,40}}?(?:as\s+)?(?:at|on)\s+({DATE})", t[m.start():m.end() + 500]) or re.search(rf"(?i)(?:close\s+of\s+business)\s*(?:is|:|of|on|as\s+(?:at|on))?\s*(?:on\s+)?(?:the\s+)?({DATE})", t[max(0, m.start() - 260):m.start()])
        amended = re.search(r"(?i)(?:reduc\w+|amend\w*|revis\w+|chang\w+)[^.]{0,60}(?:bonus|resolution)|from\s+\d+\s+for\s+\d+\s+to\s+\d+\s+for\s+\d+", w)
        given = re.search(r"(?i)(?:shareholders|members|holders)[^.]{0,140}(?:have|has|were|been)\s+(?:\w+\s+){0,2}credited\s+with[^.]{0,120}(?:shares|allotted)", w)
        # a notice only asks the meeting to cancel; the resolutions that come after it do
        asked = gone and not withdrawn and re.search(r"(?i)NOTICES?[_ ]OF", name)
        role = "cancel_proposed" if asked else "cancelled" if gone or withdrawn else "credited" if paid or given else "listed" if lst else "approved" if PASSED.search(name) and (HOLDERS.search(name) or re.search(r"(?i)\b(?:annual|extra-?\s?ordinary)\s+general\s+meeting|\bAGM\b", t)) and not re.search(r"(?i)NOTICES?[_ ]OF|BOARD[_ ](?:MEETING|OF)", name) else "proposed"
        r2 = re.search(r"(?i)from\s+(\d+)\s+for\s+(\d+)\s+to\s+(\d+)\s+for\s+(\d+)", w)
        if r2: r = (int(r2[3]), int(r2[4]))
        rule, words = fraction_rule(t)
        # "Proposed Bonus / Qualification Date" printed as two column heads above "1 for 4   24 May 2013"
        if not q: q = re.search(rf"(?i)bonus\s+qualification\s+date\s+{N}\s+for\s+{N}\s+(?:every\s+\w+\s+)?({DATE})", w)
        if not q and role == "proposed" and ACCOUNTS.search(name): continue          # accounts look back on a bonus already given; they are read as evidence, not as an announcement
        out.append(dict(kind="BONUS", role=role, choice=bool(CHOICE.search(w)), company=who, ratio=r, qualification=to_date(q, 1) if q else "", credit=credit_day(w), confirmed=filed if paid or given else "", listing=find_date(w) if role == "listed" else "", fractions=rule, fraction_words=words[:300], amended=bool(amended), quote=w[:480]))
    # a scheme document or prospectus lists every bonus since the company began: that is history, not an announcement
    if len({r["ratio"] for r in out if r["role"] in ("proposed", "approved")}) >= 3: out = [r for r in out if r["role"] not in ("proposed", "approved")]
    no = REFUSED.search(t)
    if no:
        # the refusal is about the bonus that an earlier meeting passed: the ratios between the mention of that meeting and the refusal
        back = [m.start() for m in re.finditer(r"(?i)\bat\s+the\s+(?:l[ao]st\s+|previous\s+|\d+\s*(?:st|nd|rd|th)\s+)[^.]{0,20}(?:Gener[ao]l\s+Meeting|AGM)", t[:no.start()])]
        stated = ratios(t[back[-1]:no.end()]) if back else ratios(t[:no.start()])
        for r in stated if back or len(stated) == 1 else []:
            out = [x for x in out if not (x["ratio"] == r and x["role"] != "cancelled")]
            out.append(dict(kind="BONUS", role="cancelled", company=who, ratio=r, refused=True, amended=False, quote=t[max(0, no.start() - 260):no.end() + 220]))
    # one statement of each kind per document
    seen, keep = set(), []
    for r in out:
        r.setdefault("qualification", ""); k = (r["role"], r["ratio"], r["qualification"])
        if k in seen or (not r["qualification"] and any(x["ratio"] == r["ratio"] and x["role"] == r["role"] for x in keep)): continue
        seen.add(k); keep.append(r)
    return keep


def read_document(name, url, filed, weekly, text):
    """Every share action one official document states, each with its own words."""
    out = []
    if weekly:
        m = re.search(r"(\d{2})-(\d{2})-(20\d\d)", name); day = f"{m[3]}-{m[2]}-{m[1]}" if m else ""
        out = weekly_adjustments(text, day) + weekly_calendar(text) + weekly_listing(text, day) + reconstruction(text, day)
    else:
        about = document_issuer(name, text)
        out = filing(name, text, filed, about)
        if re.search(r"(?i)re-?construct|consolidat|share\s+split", text):
            # a bulletin can speak of several companies: there, each statement keeps the company it names
            for r in reconstruction(text, "", "" if re.search(r"(?i)bulletin|circular", name) else about):
                if r["ratio"] or re.search(r"(?i)re-?construct", name): r["fractions"], r["fraction_words"] = fraction_rule(text); out.append(r)
    for r in out:
        r["ticker"], r["key"] = issuer(r["company"]); r["name"], r["url"], r["filed"], r["weekly"] = name, url, filed, weekly
    for r in out:
        if not r["ticker"] and (not r["key"] or set(r["key"].split(" ")) <= GENERIC): r["key"] = ""   # the name was cut or unreadable: kept, but for review only
    return out


# ---- from readings to actions --------------------------------------------------------------------------------------------------------------------
RANK = {"price_adjustment": 5, "completed": 5, "credited": 5, "listed": 4, "approved": 3, "proposed": 1, "cancel_proposed": 0, "cancelled": 0}
FAR = 400


def _d(s):
    try: return date.fromisoformat(s)
    except (TypeError, ValueError): return None


def _anchor(r):
    """The day the action is tied to. Never the filing date."""
    for f in ("qualification", "ex", "effective", "closure", "listing"):
        if _d(r.get(f)): return r[f]
    return _d(r.get("suspended")) and r["suspended"] or ""


def _gap(a, b): return abs((_d(a) - _d(b)).days)


def _same_name(a, b):
    a, b = a.replace(" ", ""), b.replace(" ", "")
    return min(len(a), len(b)) >= 6 and a[:6] == b[:6]


def link_names(rows):
    """Two spellings are one issuer only when the documents prove it: the same ratio, tied to the same days, and names that begin alike.
    Returns {plain name: issuer id}. A name nobody can tie to a symbol stays an issuer of its own."""
    up = {r["key"]: r["key"] for r in rows if r["key"]}
    def root(k):
        while up[k] != k: k = up[k]
        return k
    sym = {r["key"]: r["ticker"] for r in rows if r["ticker"]}
    facts = sorted({(r["key"], r["kind"], r["ratio"], _anchor(r) or r["filed"], bool(_anchor(r))) for r in rows if r["key"] and r["ratio"]}, key=str)
    links = set()
    for i, a in enumerate(facts):
        for b in facts[i + 1:]:
            if a[0] == b[0] or a[1:3] != b[1:3] or (a[0] in sym and b[0] in sym) or not _same_name(a[0], b[0]): continue
            if _gap(a[3], b[3]) <= (7 if a[4] and b[4] else 90): links.add((a[0], b[0]))
    for a, b in sorted(links):
        x, y = root(a), root(b)
        if x != y: up[max(x, y)] = min(x, y)
    teams = defaultdict(set)
    for k in up: teams[root(k)].add(k)
    ids = {}
    for team in teams.values():
        syms = {sym[k] for k in team if k in sym}
        for k in team: ids[k] = sym[k] if k in sym else next(iter(syms)) if len(syms) == 1 else k if syms else min(team, key=lambda x: (-len(x), x))
    return ids


def _clusters(rows):
    """Readings of one issuer and kind, split into separate actions. Order of arrival cannot matter: rows are sorted, dated ones are joined first, then each
    undated one goes to the nearest action that has its ratio."""
    tied = lambda r: _anchor(r) and r["role"] not in ("cancelled", "cancel_proposed", "listed")
    dated = sorted((r for r in rows if tied(r)), key=lambda r: (_anchor(r), r["url"], r["role"], str(r["ratio"])))
    groups = []
    for r in dated:
        near = [g for g in groups if any(_gap(_anchor(r), _anchor(x)) <= SAME_ACTION_DAYS or (r["ratio"] and r["ratio"] == x["ratio"] and _gap(_anchor(r), _anchor(x)) <= 120) or (r["kind"] == "SPLIT" and (not r["ratio"] or not x["ratio"] or r["ratio"] == x["ratio"]) and _gap(_anchor(r), _anchor(x)) <= 200) for x in g)]
        if near:
            for g in near[1:]: near[0].extend(g); groups.remove(g)
            near[0].append(r)
        else: groups.append([r])
    loose = sorted((r for r in rows if not tied(r)), key=lambda r: (r["filed"], r["url"], r["role"], str(r["ratio"])))
    waiting = []
    for r in loose:
        def far(g): return min(_gap(_anchor(r) or r["filed"], _anchor(x)) for x in g if _anchor(x))
        fit = [g for g in groups if far(g) <= (FAR if r["role"] in ("cancelled", "cancel_proposed", "listed") or r["amended"] else 270) and (not r["ratio"] or any(x["ratio"] in (None, r["ratio"]) for x in g) or r["amended"])]
        if fit: min(fit, key=lambda g: (far(g), min(_anchor(x) for x in g if _anchor(x)))).append(r)
        else: waiting.append(r)
    for r in waiting:
        g = next((g for g in groups if not any(tied(x) for x in g) and any(x["ratio"] == r["ratio"] and _gap(x["filed"], r["filed"]) <= 270 for x in g)), None)
        if g: g.append(r)
        else: groups.append([r])
    # what is proposed again after a cancellation is a new action, never revived by, or hidden under, the old one
    for g in list(groups):
        gone = [x["filed"] for x in g if x["role"] == "cancelled"]
        if not gone: continue
        again = [x for x in g if x["role"] in ("proposed", "approved", "listed", "credited", "price_adjustment") and x["filed"] > max(gone)]
        if again and len(again) < len(g):
            for x in again: g.remove(x)
            groups.append(again)
    return groups


def _agree(rows, field, order=None):
    """The value the strongest, latest document gives, and every value seen. Corrections win only because they are later, never because they are larger."""
    have = [r for r in rows if r.get(field)]
    if not have: return None, []
    best = max(have, key=lambda r: ((order or RANK)[r["role"]], r["filed"], r["url"]))
    return best[field], sorted({str(r[field]) for r in have})


def price_check(r):
    """Does the exchange's own arithmetic match the ratio? (last close - dividend) x held / (held + new). NGX sometimes prints a last close that already
    allows for the bonus; both forms are the exchange's own."""
    if not r.get("last_close") or not r["ratio"]: return None
    n, h = r["ratio"]; c, d, x = r["last_close"], r.get("dividend") or 0.0, r["ex_price"]
    tol = max(0.02, x * 0.01)
    return any(abs(v - x) <= tol for v in ((c - d) * h / (h + n), c - d / 1, c - d * h / (h + n), c))


def build(readings):
    """(actions, unreadable). Each action carries its lifecycle, its dates, its proof and every reason it cannot be used yet."""
    rows, seen = [], set()
    for r in sorted(readings, key=lambda r: (r["filed"], r["url"], r["role"], str(r["ratio"]), json.dumps(r, sort_keys=True, default=str))):
        r = dict(r); r["stated"] = f"{r['ratio'][0]} for {r['ratio'][1]}" if r["ratio"] else ""; r["ratio"] = tuple(v // gcd(*r["ratio"]) for v in r["ratio"]) if r["ratio"] else None; r.setdefault("amended", False)
        k = tuple(str(r.get(f)) for f in ("key", "kind", "role", "ratio", "qualification", "closure", "ex", "ex_price", "listing", "effective", "credit")) + (("",) if r["weekly"] else (r["url"],))
        if k in seen: continue
        seen.add(k); rows.append(r)
    unreadable = [r for r in rows if not r["key"]]
    rows = [r for r in rows if r["key"]]
    ids = link_names(rows)
    by = defaultdict(list)
    for r in rows: by[(ids[r["key"]], r["kind"])].append(r)
    symbols = {r["ticker"] for r in rows if r["ticker"]}
    out = []
    for (who, kind), mine in sorted(by.items()):
        for g in _clusters(mine):
            live = [r for r in g if r["role"] not in ("cancelled", "cancel_proposed")]
            roles = {r["role"] for r in g}
            hold = []
            sure = [r for r in live if r["ratio"]]
            top = max((RANK[r["role"]] for r in sure), default=0)
            strongest = {r["ratio"] for r in sure if RANK[r["role"]] == top}
            amended = {r["ratio"] for r in sure if r["amended"]}
            pick, values = _agree(sure, "ratio")
            stated = {r["ratio"] for r in sure}
            if not stated: hold.append("ratio_not_stated")
            elif len(strongest) > 1: hold.append("ratio_conflict")
            elif len(stated) > 1 and top < 4: hold.append("ratio_conflict")
            if amended and pick not in amended: hold.append("ratio_amended_later")
            q, qs = _agree([r for r in live if r.get("qualification")], "qualification")
            ex, exs = _agree([r for r in live if r["role"] == "price_adjustment"], "ex")
            if len(qs) > 1:
                # a date can be moved. The exchange's own price adjustment settles which one applied; without it, two dates are a question, not an answer
                backed = [x for x in qs if any(0 < (_d(a) - _d(x)).days <= (14 if r["ex"] else 10) for r in live if r["role"] == "price_adjustment" for a in [r["ex"] or r.get("week") or r["filed"]] if _d(a))]
                if len(backed) == 1: q = backed[0]
                else: hold.append("qualification_date_conflict")
            closure, _ = _agree(live, "closure"); listings = sorted({r["listing"] for r in live if r.get("listing")}); listing = listings[0] if listings else ""
            effective, es = _agree([r for r in live if r["role"] == "completed"], "effective"); credit, cs = _agree([r for r in live if r["role"] == "credited"], "credit")
            if len(set(exs)) > 1 and _gap(min(exs), max(exs)) > 14: hold.append("price_adjusted_twice")
            if len(es) > 1: hold.append("effective_date_conflict")
            if q and ex and not 0 <= (_d(ex) - _d(q)).days <= 14: hold.append("dates_disagree")
            if kind == "BONUS" and not q and "cancelled" not in roles: hold.append("qualification_date_missing")
            if kind == "SPLIT" and not effective: hold.append("effective_date_missing")
            checks = [c for c in (price_check(r) for r in live if r["role"] == "price_adjustment") if c is not None]
            if checks and not all(checks): hold.append("exchange_price_does_not_match_ratio")
            if "cancelled" in roles and "credited" in roles: hold.append("cancelled_but_credited")
            if "cancel_proposed" in roles: hold.append("cancellation_proposed")
            if any(r.get("choice") for r in live): hold.append("holders_chose_cash_or_shares")
            if "cancelled" in roles: hold = [h for h in hold if h == "cancelled_but_credited"]
            confirmed = min((r["confirmed"] for r in live if r.get("confirmed")), default="")
            counts = sorted((r for r in live if r.get("before") and r.get("after")), key=lambda r: (RANK[r["role"]], r["filed"], r["url"]))   # the completion notice counts most
            status = "CANCELLED" if "cancelled" in roles else "COMPLETED" if (kind == "SPLIT" and effective) or (kind == "BONUS" and credit) else "APPROVED" if roles & {"approved", "listed", "completed", "credited"} else "ANNOUNCED"
            fr = max((r for r in live if r.get("fractions")), key=lambda r: (r["filed"], r["url"]), default=None)
            out.append(dict(issuer=who, has_symbol=who in symbols, kind=kind, ratio=list(pick) if pick else None, status=status, qualificationDate=q or "", exDate=ex or "", closureDate=closure or "", listingDate=listing, listingDates=listings, creditDate=credit or "", creditConfirmedBy=confirmed, refusedByRegulator=any(r.get("refused") for r in g),
                            effectiveDate=effective or "", sharesBefore=counts[-1]["before"] if counts else None, sharesAfter=counts[-1]["after"] if counts else None, fractions=fr["fractions"] if fr else "", exchangeAdjusted="price_adjustment" in roles, exchangePriceMatches=all(checks) if checks else None,
                            approvalFrom="resolution" if "approved" in roles else "exchange_listing" if roles & {"listed", "completed"} else "credit_notice" if "credited" in roles else "", ratiosSeen=values, qualificationDatesSeen=qs, hold=sorted(set(hold)),
                            pendingCredit=kind == "BONUS" and status not in ("CANCELLED", "COMPLETED"),
                            evidence=[dict(role=r["role"], stated=r["stated"], anchor=_anchor(r), filed=r["filed"], name=r["name"], url=r["url"], quote=r["quote"][:420]) for r in sorted(g, key=lambda r: (r["filed"], r["url"], r["role"]))]))
    out.sort(key=lambda a: (a["issuer"], a["kind"], a["qualificationDate"] or a["exDate"] or a["effectiveDate"] or a["closureDate"] or a["evidence"][0]["filed"], str(a["ratio"])))
    return out, unreadable


def year_of(a):
    return (a["qualificationDate"] or a["exDate"] or a["effectiveDate"] or a["closureDate"] or a["listingDate"] or a["evidence"][0]["filed"])[:4]
