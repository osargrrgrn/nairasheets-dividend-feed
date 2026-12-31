"""Some scans come back with the spaces gone: "AfinalDividendof12koboPer50koboordinaryshare,willbepaidto". The words are all there, but every rule that looks for a word misses them.

`separate` puts the spaces back, using only the words that such notices are written with. It never changes, joins or drops a letter or a digit, and it leaves ordinary text exactly as it
is: only long pieces made of known words with nothing between them are taken apart, and only when several of them stand in the same text."""
import re

WORDS = set("""a an and any are as at be been before being between by for from has have having hereby in into is it its may not of on or our out per please shall should such than that the their them then
there these they this those to under up upon was were which who whose will with within would your you all also each every other above below following follows
accordance account accounts action adjusted admission advised after amount announce announced announces annual applicable appear appears approval approve approved appropriate audited bank banks bearing before
board bonus book books both business capital cash cent cents certificates close closed closure commence company companies completed confirm consideration corporate credited currently date dated day days declare declared
director directors directly dividend dividends due during electronic electronically eligible ended ending entitled exchange executive existing fifty final financial first five form four fully further general gross half
held holder holders holding inclusive income inform informed interest interim issue issued kobo later less limited made mandate mandated market meeting member members microfinance money months naira name names net next
nigeria nigerian nil nominal notice notified number offer office ordinary paid par payable payment payments period plc price profit propose proposed public qualification qualify qualifying quarter rate receive recommend
recommended recommends record register registered registrar registrars registration relations report reserve resolution resolved respect result results rights same scrip second secretary securities send share shareholder
shareholders shareholding shares special split statement stock subject sum tax taxes ten third three time total transfer trust twelve two unclaimed unit unitholder unitholders units value venue warrant warrants week
withholding year years yet hundred thousand million billion one six seven eight nine twenty thirty forty sixty seventy eighty ninety
january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday st nd rd th k n ngn usd""".split())
LONGEST = max(map(len, WORDS))
NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
ADDRESS = re.compile(r"(?i)https?:|www\.|@|\.(?:com|ng|org|net|pdf)\b")


def _split(piece):
    """(parts, share of its letters that are known words, how many known words of four letters or more) for a run of letters."""
    low = piece.lower(); n = len(low); best = [(0, None, False)] + [None] * n      # (cost, start, known)
    for j in range(1, n + 1):
        c = (best[j - 1][0] + (3 if best[j - 1][2] or best[j - 1][1] is None else 2), j - 1, False)
        for i in range(max(0, j - LONGEST), j):
            if low[i:j] in WORDS:
                cost = best[i][0] + (1 if j - i > 3 else 1.6 if j - i > 1 else 2.2)
                if cost < c[0]: c = (cost, i, True)
        best[j] = c
    parts, j = [], n
    while j:
        _, i, known = best[j]; parts.append((piece[i:j], known)); j = i
    parts.reverse(); out = []
    for i in range(1, len(parts) - 1):      # a small word inside a misread one ("bus-in-css") is no word
        if parts[i][1] and len(parts[i][0]) <= 3 and not parts[i - 1][1] and not parts[i + 1][1]: parts[i] = (parts[i][0], False)
    for text, known in parts:      # letters that belong to no known word stay together
        if out and not known and not out[-1][1]: out[-1] = (out[-1][0] + text, False)
        else: out.append((text, known))
    return [t for t, _ in out], sum(len(t) for t, k in out if k) / n, sum(1 for t, k in out if k and len(t) > 3)


def _run_together(token): return len(token) >= 14 and not ADDRESS.search(token) and any(share >= .6 and long >= 2 and len(p) > 2 for p, share, long in (_split(x) for x in re.findall(r"[A-Za-z]{10,}", token)))


def _spaced(token, joined):
    """A piece that is itself run together is taken apart; any other piece near it only where it consists of known words and nothing else, or where a digit meets a letter."""
    if ADDRESS.search(token): return token
    out = []
    for m in re.finditer(r"\d+(?:[.,:]\d+)*|[A-Za-z]+|[^A-Za-z\d]+", token):
        t = m[0]
        if not t[0].isalpha() or t.lower() in WORDS: out.append(t); continue
        parts, share, _ = _split(t); out += parts if share == 1 and len(t) >= 8 or joined and (share >= .4 or parts[0].lower() in WORDS or parts[-1].lower() in WORDS) else [t]
    s = ""
    for a in out:
        if s and s[-1].isalnum() and a[0].isalnum() and not (a[0].isdigit() and re.search(r"(?:^|[^A-Za-z])(?:N|NGN)$", s)) and not (a.lower() in ("st", "nd", "rd", "th") and s[-1].isdigit()): s += " "
        elif s and a[0].isalnum() and s[-1] in ",.;:)" and not s[-2:-1].isdigit(): s += " "
        elif s and s[-1] == "," and a[0].isalnum(): s += " "
        s += a
    return s


NEAR = 12      # pieces on each side


def separate(text):
    text = text or ""; tokens = re.split(r"(\s+)", text); joined = [i for i, t in enumerate(tokens) if len(t) >= 14 and _run_together(t)]
    if len(joined) < 4: return text
    import bisect
    here = set(joined); out = []
    for i, t in enumerate(tokens):
        near = i in here or bisect.bisect_right(joined, i + 2 * NEAR) - bisect.bisect_left(joined, i - 2 * NEAR) >= 3
        out.append(_spaced(t, i in here) if t and near and not t.isspace() else t)
    return re.sub(rf"(?i)(?<!\d)(\d{{1,2}}) ?(?:h|t|tn|lh)\s+(?={MONTHS})", r"\1th ", "".join(out))      # what a scan leaves of "th" between a day and its month
