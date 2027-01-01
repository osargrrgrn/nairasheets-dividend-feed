"""The exchange's weekly market reports as evidence: which shares it marked down for a dividend that week, and by how much. The daily list leaves some companies out; the reports name them.

    python -m collector.weekly_list            reads the reports of the last weeks that were not read yet and keeps what they say in data/official/weekly_dividends.json. Prices are never kept.

Each report names the shares whose price was marked down for a dividend that week:
    to early 2018    COMPANY  CLOSURE DATE  DIVIDEND  BONUS  PAYMENT DATE  AGM DATE  EX-DIV PRICE
    since then       S/N  Security  Closure Date (or Ex-Div Date)  Last Close Price  Dividend  [Bonus]  Ex-div Price
Like the daily list, this is a second opinion: it can confirm or question what a company paper says, and it publishes nothing by itself."""
import json
import re
from datetime import date, timedelta
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "data/official/weekly_dividends.json"
FOLDER = "/market_data-site/other-market-information-site/Week Market Report"
SAME = 4      # days: the two sources can differ by a holiday about the ex-dividend day

DAY = r"\d{1,2}\s?/\s?\d{1,2}\s?/?\s?(?:20)?\d\d\b"
MONEY = r"(?:=?[Nn]=?|₦)?\s?\d+(?:,\d{3})*(?:\.\d+)?"
NONE = r"(?:[Nn][Ii][Ll]|N/A|-)"
OPEN = r"(?:N\s?/?\s?A|NIL|Nil|TB[AD]|[Nn]ot\s+[Aa]pplicable|[Tt]o\s+be\s+\w+|-)"
BONUS = rf"(?:{NONE}|\d+\s*(?:FOR|for|For|:)\s*\d+)"
NAME = r"[A-Z0-9][A-Za-z0-9&.,'’():/ -]{1,70}?"
OLD = re.compile(rf"(?P<name>{NAME})\s+(?P<day>{DAY})\s+(?P<div>(?:{MONEY})(?:\s*(?:kobo|k)\b)?|{NONE})\s*(?P<word>\([^)]{{0,40}}\))?\s+(?P<bonus>{BONUS})\s+(?P<a>{DAY}|{OPEN})(?:\s*-\s*[Ee]-?\s?[Dd]ividend\s+{DAY}\s*-\s*[Dd]ividend\s+[Ww]arrants?)?\s+(?P<b>{DAY}|{OPEN})")
OLD_HEAD = re.compile(r"(?i)company\s+closure\s+date\s+dividend\s+bonus\s+(payment|agm)\s+date\s+(?:payment|agm)\s+date\s+ex-?\s?(?:div|scrip)[^N\d]{0,12}price")
NEW_HEAD = re.compile(r"(?i)(?:closure|ex-?\s?div(?:idend)?)\s+date\s+(?:last\s+close\s+price\s+dividend|dividend\s+last\s+close\s+price)\s+(?:bonus\s+)?ex-?\s?div[a-z/ -]*price")
NO_DAY_HEAD = re.compile(r"(?i)s\s?/\s?n\s+security\s+(last\s+close\s+price\s+dividend|dividend\s+last\s+close\s+price)\s+ex-?\s?div[a-z/ -]*price")
SAID = re.compile(rf"price of (?P<name>{NAME}) was adjusted on the (?P<d>\d\s?\d?)\s?(?:st|nd|rd|th) of (?P<m>[A-Z][a-z]+),? (?P<y>20\d\d),? for (?:a|an) (?P<word>[a-z ]{{0,20}})dividend of (?P<div>{MONEY}) as .{{0,60}}?last close price was (?P<close>{MONEY})\s?,? hence the ex-div price (?P<ex>{MONEY})")
MONTHS = "january february march april may june july august september october november december".split()
num = lambda s: float(re.sub(r"[^\d.]", "", s))


def iso(s, week=""):
    """Day first. Some reports print the month first; the week of the report settles it, and a day that fits neither way is no day."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/?(20\d\d|\d\d)", re.sub(r"\s", "", s or "")); got = []
    for d, mo in ((m[1], m[2]), (m[2], m[1])) if m else ():
        try: got.append(date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(mo), int(d)).isoformat())
        except ValueError: pass
    if not week: return got[0] if got and m[2] and int(m[2]) <= 12 else ""
    here = [g for g in got if near(g, week)]
    if not here:      # the day and month of this week beside another year: the year was not changed in the form
        for g in got:
            try: y = date.fromisoformat(g).replace(year=int(week[:4])).isoformat()
            except ValueError: continue
            if near(y, week): here.append(y)
    return here[0] if here else ""


def near(day, week): return not week or -3 <= (date.fromisoformat(week) - date.fromisoformat(day)).days <= 12


def week_end(name):
    m = re.search(r"(\d{1,2})[-_. ](\d{1,2})[-_. ](20\d\d)", name); return iso("/".join(m.groups())) if m else ""


ROW = re.compile(rf"(?P<name>{NAME})\s+(?:(?P<day>{DAY})\s+)?(?P<rest>(?:{MONEY}|[N₦]\s?\.\d).*)")


ENDS = re.compile(r"Company\s+Open|Please\s+visit|For\s+Further|Copyright|LISTINGS?\b|Listings?\b|FINANCIAL\s+NEWS|Trading\s+Licen|CORPORATE\s+(?:ACTION|DISCLOSURE)|RIGHTS\s+ISSUE|This\s+is\s+for|PRICE\s+ADJUST|Proposed")
NUMBER = re.compile(r"(?<!\S)\d{1,2}\.?\s+(?=(?:[A-Z]|\d{1,2}\s+P[Ll][Cc]\b))(?!(?:FOR|For|NIL|Nil|P[Ll][Cc])\b|N\s?\.?\d)")


UNNUMBERED = re.compile(rf"{MONEY}\s+{MONEY}\s+(?:{BONUS}\s+)?{MONEY}\s+([A-Z][A-Za-z&.,' -]{{3,60}}?\s+{DAY}\s)")


def numbered(text):
    """The rows of a table with a S/N column. The numbers only show where a row starts: they are misprinted too often to be counted. It ends where the report goes on to something else."""
    end = ENDS.search(text); text = text[:end.start()] if end else text; at = [(m.start(), m.end()) for m in NUMBER.finditer(text)]
    return [text[e:at[i + 1][0] if i + 1 < len(at) else len(text)] for i, (_, e) in enumerate(at)]


def marked_down(rest):
    """The dividend in "N17.90 N1.10 NIL N16:80": the amount that takes the last close to the new price. Some reports print it before the close. A bonus moves the price too, so there the order of the columns decides."""
    rest = re.sub(r"(?<=\d):(?=\d\d\b)", ".", rest); bonus = re.search(r"\d+\s*(?:FOR|for|For|:)\s*\d+", rest); head = rest[:bonus.start()] if bonus else rest
    nums = [num(x) for x in re.findall(r"(?:=?[Nn]=?|₦)?\s?(\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?![\d.]*\.\d)", re.sub(r"\([^)]*\)", " ", head if bonus else rest))]
    if bonus: return nums[1] if len(nums) == 2 and nums[1] < nums[0] else 0
    if len(nums) < 3: return 0
    a, b, c = nums[:3]
    return b if adds_up(a, b, c) and b < a else a if adds_up(b, a, c) and a < b else 0


def week_of(name, text):
    """The week a report is about. Some files carry last year's date in their name, so the days named in the report decide between that week and the same week a year earlier or later; the name wins a tie."""
    week = week_end(name)
    if not week: return ""
    days = []; t = re.sub(r"\s+", " ", text); mon = "|".join(m.title() for m in MONTHS)
    for m in re.finditer(DAY, t):
        g = re.fullmatch(r"(\d{1,2})/(\d{1,2})/?(20\d\d|\d\d)", re.sub(r"\s", "", m[0]))
        for d, mo in ((g[1], g[2]), (g[2], g[1])) if g else (): days.append((int(g[3]) % 100 + 2000, int(mo), int(d)))
    days += [(int(m[3]), MONTHS.index(m[2].lower()) + 1, int(m[1])) for m in re.finditer(rf"(\d{{1,2}})\s*(?:st|nd|rd|th)?\s*(?:of\s+)?({mon}),?\s+(20\d\d)", t)]
    days += [(int(m[3]), MONTHS.index(m[1].lower()) + 1, int(m[2])) for m in re.finditer(rf"({mon})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d\d)", t)]
    def score(w):
        n = 0
        for x in days:
            try: n += near(date(*x).isoformat(), w)
            except ValueError: pass
        return n
    def moved(k):
        try: return date.fromisoformat(week).replace(year=int(week[:4]) + k).isoformat()
        except ValueError: return ""
    return max([week, *(w for w in (moved(1), moved(-1)) if w)], key=lambda w: (score(w), w == week))


def adds_up(close, div, ex): return abs(close - div - ex) <= max(0.011, 0.001 * close)


def entries(text, week):
    """The marked-down shares of one report. Where the prices are printed, close less dividend must be the new price, or a column was lost and the row is left out.
    A day cell shared by several rows is printed once: the rows below it have the same day. A table without days gives the week only."""
    out = []; text = re.sub(r"\s+", " ", text); word = lambda w: (w or "").strip("() ").lower()
    for m in OLD_HEAD.finditer(text):
        at = m.end()
        while True:
            r = OLD.match(text, at + (len(text[at:]) - len(text[at:].lstrip())))
            if not r:      # one row that cannot be read: the next one that can, before the table ends
                rest = text[at:at + 900]; end = ENDS.search(rest); r = OLD.search(text, at, at + (end.start() if end else len(rest)))
                if not r: break
            ex = iso(r["day"], week); pay, agm = (r["a"], r["b"]) if m[1].lower() == "payment" else (r["b"], r["a"]); pay, agm = iso(pay), iso(agm); k = bool(re.search(r"(?i)\d\s*(?:kobo|k)\b", r["div"]))
            if re.search(r"\d", r["div"]) and ex: out.append(dict(name=r["name"].strip(" :"), ex=ex, amount=round(num(r["div"]) / (100 if k else 1), 6), payment=max(pay, agm) if pay and agm and min(pay, agm) >= ex else pay if pay and pay >= ex else "", word=word(r["word"])))
            at = r.end(); tail = re.match(rf"\s*(?:{MONEY})", text[at:]); at += tail.end() if tail else 0
    for head, dated in ((NEW_HEAD, True), (NO_DAY_HEAD, False)):
        for m in head.finditer(text):
            day = ""
            rows = numbered(text[m.end():m.end() + 2500])
            rows = [x for row in rows for cut in [UNNUMBERED.search(row)] for x in ((row[:cut.start(1)], row[cut.start(1):]) if cut else (row,))]
            sure = [(marked_down(r["rest"]), num(x[1])) for row in rows for r in [ROW.match(row)] if r for x in [re.search(r"(\d+(?:,\d{3})*(?:\.\d+)?)", r["rest"])] if x and marked_down(r["rest"])]
            first = all(a == b for a, b in sure) if sure else bool(re.search(r"(?i)date\s+dividend", m[0]))      # the dividend stands before the price: the rows that add up show it, or else the heading says it
            for row in rows:
                r = ROW.match(row)
                if not r: day = ""; continue      # a row that cannot be read costs only itself; the next one must then print its own day
                if r["day"]: day = iso(r["day"], week)
                got = marked_down(r["rest"])
                if not got and day:      # the amounts do not add up: the one under "Dividend" is kept as doubtful. It proves nothing, and can only bear out a company paper
                    nums = [num(x) for x in re.findall(r"(?:[N₦]|^)\s?(\d+(?:,\d{3})*(?:\.\d+)?)", r["rest"])][:2]
                    if len(nums) == 2 and min(nums) == nums[0 if first else 1]: out.append(dict(name=r["name"].strip(" :"), ex=day, amount=min(nums), payment="", word="", doubtful=True))
                if got and (day or not dated): out.append(dict(name=r["name"].strip(" :"), ex=day, amount=got, payment="", word=word((re.search(r"\(([^)]{0,40})\)", r["rest"]) or [""])[0])))
    for r in SAID.finditer(text):
        if r["m"].lower() not in MONTHS or not adds_up(num(r["close"]), num(r["div"]), num(r["ex"])): continue
        ex = iso(f"{re.sub(' ', '', r['d'])}/{MONTHS.index(r['m'].lower()) + 1}/{r['y']}", week)
        if ex: out.append(dict(name=r["name"].strip(), ex=ex, amount=num(r["div"]), payment="", word=word(r["word"])))
    return [e for e in out if e["amount"] > 0]


_MON3 = {m[:3]: i + 1 for i, m in enumerate(MONTHS)}
_LONG = rf"(\d{{1,2}})\s*(?:st|nd|rd|th)?\s*(?:[-–]\s*\d{{1,2}}\s*(?:st|nd|rd|th)?\s*)?(?:of\s+)?({'|'.join(m[:3] for m in MONTHS)})[a-z]*(?:\s*[-–]\s*\d{{1,2}}\s*(?:st|nd|rd|th)?\s*[a-z]*)?\s*,?\s*(20\d\d)"
WHO = re.compile(r"(?P<name>[A-Z][A-Za-z&.,'’() -]{3,70}?\s(?:PLC|Plc|INC\.?|Inc\.?|FUND|TRUST))\.?\s*[:–-]?\s*(?=(?i:closure\s+of\s+register|proposed\s+(?:final\s+|interim\s+)?dividend|interim\s+dividend|corporate\s+actions?\b))")
SAYS = re.compile(r"(?i)(?:proposed|interim|final)\s+(?:final\s+|interim\s+|special\s+)?dividend\s*[:–-]?\s*(?:of\s+)?(=?N=?|₦)?\s*(\d+(?:\.\d+)?)\s*(k(?:obo)?\b)?")


def _first_day(chunk, label, after="", latest=330):
    """The first day named behind a label, as far as it is possible beside the day before it. 4/7/2021 is 7 April when the 4th of July does not fit."""
    m = re.search(rf"(?i)(?:{label})\s*[:–-]?\s*(.{{0,60}})", chunk)
    if not m: return ""
    t = re.split(r"(?i)\b(?:AGM|Payment|Qualification|Closure|Proposed)\b", m[1])[0]; got = []
    l = re.search("(?i)" + _LONG, t); d = re.search(DAY, t)
    if l: got = [(int(l[3]), _MON3[l[2].lower()[:3]], int(l[1]))]
    elif d:
        g = re.fullmatch(r"(\d{1,2})/(\d{1,2})/?(20\d\d|\d\d)", re.sub(r"\s", "", d[0])); got = [(int(g[3]) % 100 + 2000, int(g[2]), int(g[1])), (int(g[3]) % 100 + 2000, int(g[1]), int(g[2]))] if g else []
    out = []
    for x in got:
        try: day = date(*x).isoformat()
        except ValueError: continue
        if not after or 0 <= (date.fromisoformat(day) - date.fromisoformat(after)).days <= latest: out.append(day)
    out = sorted(set(out)); return out[0] if len(out) == 1 else ""


def announcements(text, week):
    """The notices companies sent the exchange, as the report passes them on: amount, qualification day or closing of the register, payment day. A day is taken only when it can be read one way."""
    text = re.sub(r"\s+", " ", text); at = list(WHO.finditer(text)); out = []; start = (date.fromisoformat(week) - timedelta(40)).isoformat() if week else ""
    for i, m in enumerate(at):
        chunk = text[m.end():min(at[i + 1].start() if i + 1 < len(at) else len(text), m.end() + 700)]; a = SAYS.search(chunk)
        if not a or not (a[1] or a[3]): continue
        amount = float(a[2]) if a[1] and not (a[3] and float(a[2]) >= 5) else float(a[2]) / 100
        q = _first_day(chunk, r"qualification\s+date", start); close = _first_day(chunk, r"closure\s+(?:of\s+register\s+)?date|closure\s+of\s+register\s*:", q or start); pay = _first_day(chunk, r"payment\s+date", q or close or start); agm = _first_day(chunk, r"AGM\s+date", q or close or start)
        if not q and not close or close and q and not 0 < (date.fromisoformat(close) - date.fromisoformat(q)).days <= 7: continue
        out.append(dict(name=m["name"].strip(" :"), amount=round(amount, 6), qualification=q, closure=close, payment=max(pay, agm) if pay and agm else pay, interim=bool(re.search(r"(?i)interim", chunk[:a.end()]))))
    return out


_KNOWN = {}
def company(name, issuer):
    """The company a name in the exchange's own table means. The tables are typed by hand ("Guiness", "Grief"): a name that is no company is the one company whose name it nearly is, when no other comes close."""
    t = issuer(name)[0]
    if t: return t
    from difflib import SequenceMatcher
    if not _KNOWN:
        for s, n in json.loads((FILE.parent / "official_names.json").read_text(encoding="utf-8")).items():
            for x in n["names"]: _KNOWN.setdefault(_plain(x), set()).add(s)
    me = _plain(name); near = sorted(((1.0 if sorted(me) == sorted(k) else SequenceMatcher(None, me, k).ratio(), k) for k in _KNOWN if k and me and abs(len(k) - len(me)) <= 6), reverse=True)[:2] if len(me) >= 5 else []
    if not near or near[0][0] < 0.87 or len(_KNOWN[near[0][1]]) != 1 or len(near) > 1 and near[1][0] > near[0][0] - 0.05 and _KNOWN[near[1][1]] != _KNOWN[near[0][1]]: return ""
    return next(iter(_KNOWN[near[0][1]]))


def _plain(s): return re.sub(r"[^A-Z0-9]", "", re.sub(r"\b(?:PLC|NIGERIA|NIG|NIGERIAN|LIMITED|LTD|COMPANY|COMP|CO|THE|OF|AND)\b", " ", s.upper().replace("&", " ")))


def load():
    try: return json.loads(FILE.read_text(encoding="utf-8"))
    except FileNotFoundError: return {"read": [], "marks": {}}


def joined(marks, weekly=None):
    """The daily list's columns, with every dividend only the weekly reports show. What the daily list has itself is not repeated, so nothing counts twice."""
    weekly = (load() if weekly is None else weekly)["marks"]; out = dict(marks)
    for who, seen in weekly.items():
        have = [v["exDiv"] for _, v, k in marks.get(who, []) if k == "daily" and v.get("exDiv") and any(v.get(f) for f in ("final", "interim"))]
        new = [x for x in seen if not any(abs((date.fromisoformat(x[1]["exDiv"]) - date.fromisoformat(h)).days) <= SAME for h in have)]
        if new: out[who] = [*marks.get(who, []), *new]
    return out


def add(store, name, text, who):
    """One report more. A report with hardly any text was not readable: it stays on the list of those still to read."""
    if name in store["read"] or len(text or "") < 500: return 0
    n = 0; week = week_of(name, text)
    for e in entries(text, week):
        t = who(e["name"])
        if not t or not e["ex"] or e.get("doubtful"): continue
        line = [week, {"exDiv": e["ex"], "final": f"{e['amount']:g}"}, "weekly"]; mine = store["marks"].setdefault(t, [])
        if not any(x[1] == line[1] for x in mine): mine.append(line); mine.sort(key=lambda x: x[1]["exDiv"]); n += 1
    store["read"] = sorted({*store["read"], name}); return n


def update(since=None):
    from . import sharepoint_index as sp
    from .doc_text import listing
    from .pdf_extract import download_pdf_text
    from .share_actions import _current, issuer
    store = load(); since = since or (date.today() - timedelta(70)).isoformat(); current = _current(); n = 0
    def who(name): t = company(name, issuer); return current.get(t, t)
    for r in listing(since + "T00:00:00Z", FOLDER, FOLDER.rsplit("/", 1)[0]):
        name = r.get("Name") or ""
        if not name.lower().endswith(".pdf") or name in store["read"]: continue
        try: n += add(store, name, download_pdf_text(sp._to_url(r["ServerRelativeUrl"])), who)
        except Exception as exc: print("WEEKLY not read", name[:80], repr(exc)[:80])
    print("WEEKLY reports read", len(store["read"]), "new dividends", n)
    save(store)


def save(store):
    FILE.write_text("{\n\"read\": " + json.dumps(store["read"], ensure_ascii=False) + ",\n\"marks\": {\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(store["marks"].items())) + "\n}\n}\n", encoding="utf-8")


if __name__ == "__main__": update()
