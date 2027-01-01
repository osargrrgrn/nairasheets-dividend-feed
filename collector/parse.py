import re
import hashlib
from datetime import date, datetime, timezone
from dateutil import parser as dateparser
from .joined_words import separate
from .schema import DividendEvent

MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|November|December"
)

# ---------------------------------------------------------------------------
# Patch 56: tolerant date tokens.
# ---------------------------------------------------------------------------

_WEEKDAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_D = r"\d\s?\d?"
_Y = r"(?:19|20)\s?\d\s?\d"
_DATE_DMY = (rf"(?P<d1>{_D})(?:st|nd|rd|th)?\s*,?\s*(?:day\s+)?(?:of\s+)?" rf"(?P<m1>{MONTHS})\s*,?\s*(?P<y1>{_Y})")
_DATE_MDY = (rf"(?P<m2>{MONTHS})\s*,?\s*(?P<d2>{_D})(?:st|nd|rd|th)?\s*,?\s*(?P<y2>{_Y})")
_DATE_NUM = r"(?P<n>\d{1,2}[/-]\d{1,2}[/-]\d{2,4})"
DATE_TOKEN = rf"(?:{_WEEKDAY})?\s*,?\s*(?:{_DATE_DMY}|{_DATE_MDY}|{_DATE_NUM})"
_MONTH_NUM = {m.lower(): i for i, m in enumerate(MONTHS.split("|"), start=1)}

def _date_digits(value):
    return re.sub(r"\s+", "", value or "")

def date_from_match(m):
    groups = m.groupdict()
    if groups.get("n"):
        parts = re.split(r"[/-]", groups["n"])
        if len(parts) != 3: return ""
        day, month, year = parts
        if len(year) != 4: year = "20" + year
        try: day_i, month_i, year_i = int(day), int(month), int(year)
        except Exception: return ""
    else:
        if groups.get("m1"): day, month, year = groups["d1"], groups["m1"], groups["y1"]
        else: day, month, year = groups["d2"], groups["m2"], groups["y2"]
        try:
            day_i = int(_date_digits(day)); month_i = _MONTH_NUM[month.lower()]; year_i = int(_date_digits(year))
        except Exception: return ""
    if not (1 <= day_i <= 31 and 1 <= month_i <= 12 and 1900 <= year_i <= 2100): return ""
    return f"{year_i:04d}-{month_i:02d}-{day_i:02d}"

def first_date(patterns, text):
    for pat in patterns:
        m = re.search(pat, text, re.I | re.S)
        if m:
            found = date_from_match(m)
            if found: return found
    return ""

CORPORATE_ACTION_TITLE_HINTS = ("corporate action","dividend announcement","interim dividend","final dividend","distribution announcement")
FINANCIAL_STATEMENT_TITLE_HINTS = ("financial statement","financial statements","quarter 1","quarter 2","quarter 3","quarter 4","half year","full year","annual report","audited results","unaudited results")
AGM_TITLE_HINTS = ("annual general meeting","agm","notice of annual general meeting","notice of meeting")
CORPORATE_ACTION_BODY_HINTS = ("qualification date","payment date","closure of register","register of members","dividend announcement","corporate action")
CURRENT_ACTION_HINTS = ("recommended","declared","approved","proposed","payable","will be paid","shall be paid","payment will be made")

def classify_document(source_title: str, text: str) -> str:
    title=(source_title or "").lower().replace("_"," "); body=(text[:6000] or "").lower()
    title_ca=sum(2 for h in CORPORATE_ACTION_TITLE_HINTS if h in title); title_fs=sum(2 for h in FINANCIAL_STATEMENT_TITLE_HINTS if h in title); title_agm=sum(2 for h in AGM_TITLE_HINTS if h in title)
    body_ca=sum(1 for h in CORPORATE_ACTION_BODY_HINTS if h in body)
    body_fs=sum(1 for h in ("statement of financial position","statement of comprehensive income","profit before tax","earnings per share","total assets","revenue") if h in body)
    body_agm=sum(1 for h in ("annual general meeting","proxy form","ordinary business","special business") if h in body)
    ca_score=title_ca+body_ca; fs_score=title_fs+body_fs; agm_score=title_agm+body_agm
    if ca_score>=3 and ca_score>fs_score and ca_score>agm_score: return "corporate_action"
    if fs_score>=3 and fs_score>=ca_score: return "financial_statement"
    if agm_score>=2 and agm_score>ca_score: return "agm"
    if ca_score>0: return "mixed"
    return "unknown"

# Amounts written in words ("three hundred kobo per ordinary share", "Two Naira Twenty Kobo") used to parse as nothing,
# after which the pipeline borrowed an amount from a neighbouring row (the Stanbic 1.50 / 2.00 errors, Pass 3.8.3).
_UNITS={"zero":0,"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10,"eleven":11,"twelve":12,"thirteen":13,"fourteen":14,"fifteen":15,"sixteen":16,"seventeen":17,"eighteen":18,"nineteen":19}
_TENS={"twenty":20,"thirty":30,"forty":40,"fifty":50,"sixty":60,"seventy":70,"eighty":80,"ninety":90}
_NUMWORD=r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|and)"
_NUMWORDS=rf"{_NUMWORD}(?:[\s-]+{_NUMWORD}){{0,7}}"
def words_to_int(phrase: str):
    """'three hundred' -> 300, 'two hundred and fifty' -> 250, 'twenty-five' -> 25. None if it is not a clean number."""
    total=0; cur=0; seen=False
    for w in re.split(r"[\s-]+",phrase.strip().lower()):
        if w=="and": continue
        if w in _UNITS: cur+=_UNITS[w]
        elif w in _TENS: cur+=_TENS[w]
        elif w=="hundred":
            if cur==0: return None
            cur*=100
        elif w=="thousand":
            if cur==0: return None
            total+=cur*1000; cur=0
        else: return None
        seen=True
    return total+cur if seen else None

def words_against_figure(text: str, dps):
    """'112K (one and half Kobo)': a notice often writes the amount twice. When the words give another amount than the figure that was read, one of them was
    misprinted or misread, and nobody can say which. Returns the passage, or None."""
    if not dps: return None
    for m in re.finditer(r"(?i)(?<![\d.,])(\d{1,4}(?:\.\d{1,4})?)\s*(?:k|kobo|naira)?\s*\(\s*([a-z][a-z\s,-]{2,70}?)\s*(?:only)?\s*\)",text):
        v=float(m.group(1)); w=m.group(2).lower().replace(","," ")
        if not re.search(r"\b(?:kobo|naira)\b",w) or not (abs(v-dps)<1e-6 or abs(v/100-dps)<1e-6): continue
        half=0.5 if re.search(r"\bhalf\b",w) else 0.0; w=re.sub(r"\b(?:and\s+)?(?:a\s+)?half\b"," ",w)
        g=re.match(r"\s*(?:(.*?)\s*naira\b)?\s*(?:and\s+)?(?:(.*?)\s*kobo\b)?\s*(?:per\b.*|each\b.*)?$",w)
        if not g: continue
        n=words_to_int(g.group(1)) if (g.group(1) or "").strip() else 0; k=words_to_int(g.group(2)) if (g.group(2) or "").strip() else 0
        if n is None or k is None or not (n or k or half): continue
        said=(n+(half if not g.group(2) else 0))+(k+(half if g.group(2) else 0))/100
        if abs(said-dps)>1e-6: return m.group(0)[:80]
    return None

def normalize_number_words(text: str) -> str:
    def naira_kobo(m):
        n=words_to_int(m.group("n")); k=words_to_int(m.group("k"))
        if n is None or k is None or k>99: return m.group(0)
        return f"N{n}.{k:02d}"
    text=re.sub(r"\bNO(?=0?\.\d{1,4}\b)","N",text)
    text=re.sub(rf"(?i)\b(?P<n>{_NUMWORDS})\s+naira\s*,?\s+(?:and\s+)?(?P<k>{_NUMWORDS})\s+kobo\b",naira_kobo,text)
    def naira_only(m):
        n=words_to_int(m.group("n")); return f"N{n}" if n is not None else m.group(0)
    text=re.sub(rf"(?i)\b(?P<n>{_NUMWORDS})\s+naira\b(?!\s*,?\s*(?:and\s+)?{_NUMWORDS}\s*kobo)(?!\s+\w*\s*kobo)",naira_only,text)
    def kobo_only(m):
        n=words_to_int(m.group("n")); return f"{n} kobo" if n is not None else m.group(0)
    # "twenty-five (25) kobo": the figure and the words say the same thing twice. Only when they agree.
    def said_twice(m):
        n=words_to_int(m.group("n")); return f"{n} {m.group('u')}" if n is not None and n==float(m.group("d")) else m.group(0)
    text=re.sub(rf"(?i)\b(?P<n>{_NUMWORDS})\s*\(\s*(?P<d>\d{{1,3}}(?:\.0+)?)\s*\)\s*(?P<u>kobo)\b",said_twice,text)
    text=re.sub(rf"(?i)\b(?P<n>{_NUMWORDS})\s+kobo\b",kobo_only,text)
    # "2.00 (Two Naira) per share", "0.75 (Seventy-Five Kobo)": no naira sign, but the words in brackets settle the unit. Only when they agree exactly.
    def proven(m):
        d=float(m.group("d")); w=float(m.group("nn")) if m.group("nn") else float(m.group("kk"))/100
        return f"N{m.group('d')} ({m.group('w')})" if abs(d-w)<1e-9 else m.group(0)
    return re.sub(r"(?<![\w₦$.,])(?P<d>\d{1,3}\.\d{2})\s*\(\s*(?P<w>N(?P<nn>\d{1,3}(?:\.\d{2})?)|(?P<kk>\d{1,3}) kobo)\s*(?:only)?\s*\)",proven,text)

# The one-page NGX form: "Proposed Dividend: 75k", "DIVIDEND (Final):- 660k", "PROPOSED DIVIDEND - 3.5KOBO", "Proposed Distribution: ₦10/unit". There is no "per share", because the
# box is the amount per share. It is read only when the box holds one amount and nothing else, so a total, a second amount or a comment is never taken for it.
FORM_NEXT=r"(?:proposed|bonus|qualification|closure|closing|register|agm\b|annual|payment|date|period|dividend|total|\d\s?\.\s|$)"
FORM_AMOUNT=re.compile(rf"(?i)\b(?:proposed\s+|final\s+|interim\s+)*(?:dividend|distribution)\s*(?:\(\s*(?:final|interim|proposed)[^)]{{0,14}}\)\s*)?(?:[:\-–—]\s*){{1,3}}(?:(?P<cur>₦|NGN|N)\s*)?(?P<v>\d{{1,4}}(?:\.\d{{1,4}})?)(?!\d|\.\d)\s*(?P<u>kobo\b)?\s*(?:/\s?unit|/\s?share)?\s*(?:\(\s*(?P<w>[^)]{{1,40}})\)\s*)?\.?\s*(?={FORM_NEXT})")

def form_amounts(text):
    """[(naira per share, span)] from the boxes of an NGX form."""
    out=[]
    for m in FORM_AMOUNT.finditer(text):
        v=float(m.group("v"))
        if m.group("cur"): naira=v
        elif m.group("u") and v>=1: naira=v/100
        else: continue          # no unit, or a part of a kobo: which unit was meant is not certain
        out.append((naira,m.span(),m.span("v"),m.group(0)))
    return out

# The sentence of the NGX form and of most resolutions: "a Final Dividend of <amount> ...". The amount follows the word directly, so what comes after it may be worded in any
# way ("per Nominal value of the Ordinary Shares", "gross for every ordinary share", "was approved"). Used only when no closer wording gave an amount. A scan may lose the spaces.
_MONEY=r"(?:(?P<cur>₦|NGN|N)\s*)?(?P<v>\d{1,4}(?:\.\d{1,4})?)(?!\d|\.\w|,\d|[a-jl-zA-JL-Z])\s*(?P<u>kobo)?"
STATED=re.compile(rf"(?i)(?:dividend|distribution)\s*(?:payment\s*)?(?:of|at\s*the\s*rate\s*of|in\s*the\s*sum\s*of)\s*{_MONEY}\s*(?P<w>\([^)]{{3,60}}\))?\s*(?=gross|per|for\s*(?:every|each)|on\s*(?:every|each)|subject|was\s*approved|recommended|declared|proposed|be\s*(?:and|paid)|payable|to\s*be\s*paid|[,.;]|$)")
STATED_BEFORE=re.compile(rf"(?i)(?:payment\s+of|approved|declared?|declaration\s+of|recommended)\s+(?:a\s+|an\s+|the\s+)?{_MONEY}\s*(?:final\s+|interim\s+)?(?:dividend|distribution)\s+(?:per|for\s+(?:every|each)|on\s+(?:every|each))")

def stated_amounts(text):
    """[(naira per share, span, amount span, words, doubt)]. A part of a kobo ("0.05k") cannot be paid: the unit was probably meant to be naira. It is returned as naira with that
    doubt attached, so it is never published on its own word."""
    out=[]
    for pat in (STATED,STATED_BEFORE):
        for m in pat.finditer(text):
            v=float(m.group("v")); doubt=""
            if v<=0 or re.search(r"(?i)(?:full[\s-]*year|total|aggregate|cumulative|annual)\s*(?:gross\s*)?$",text[max(0,m.start()-24):m.start()]): continue      # the year's total, not this dividend
            if m.group("cur"): naira=v
            elif m.group("u") and v>=1: naira=v/100
            elif m.group("u"): naira=v; doubt=f"'{m.group('v')} kobo' is a part of a kobo; the unit was probably meant to be naira"
            elif "w" in m.groupdict() and m.group("w") and re.search(r"(?i)naira|kobo|N\d",m.group("w")) and "." in m.group("v"): naira=v
            else: continue
            out.append((naira,m.span(),m.span("v"),m.group(0),doubt))
    return out

# "a final dividend of 40k ... out of which 6k had been paid": what this notice pays is the rest.
PART_PAID=re.compile(rf"(?i)out\s+of\s+which\s+(?:an?\s+interim\s+(?:dividend\s+)?(?:of\s+)?)?{_MONEY}(?:[^.;]|\.(?=\d)){{0,60}}?\s(?:had|has|have|was|were)\s+(?:already\s+|earlier\s+|since\s+)?(?:been\s+)?paid")
def rest_to_pay(text,total):
    """(rest, True when the notice also writes the rest itself) or None."""
    m=PART_PAID.search(text)
    if not m or not total: return None
    v=float(m.group("v")); paid=v if m.group("cur") or v<1 else v/100 if m.group("u") else None
    if not paid or paid>=total: return None
    rest=round(total-paid,6); forms={f"{rest*100:g}\\s*kobo",f"(?:₦|N)\\s*{rest:g}",f"(?:₦|N)\\s*{rest:.2f}"}
    return rest,any(re.search(r"(?i)(?<![\d.])"+f+r"(?!\d)",text) for f in forms)

NAIRA_WITH_KOBO_SUFFIX=re.compile(r"(?<![A-Za-z0-9])(?:₦|NGN|N)\s*(\d+\.\d{1,2})\s*kobo\b(?=\s+per\b)|(?<![A-Za-z0-9])(?:₦|NGN|N)\s*(\d+\.\d{1,2})kobo\b(?=\s*(?:\(|,|;|subject\b|will\b|per\b|for\b|\.))",re.I)

# OCR reads the naira sign as the digit 8: "Final Dividend in the sum of 87.03 per Ordinary Share" is N7.03.
OCR_NAIRA_AS_EIGHT=re.compile(r"(?i)\b(in\s+the\s+sum\s+of|dividend\s+of|dividend\s+per\s+share\s+of)\s+8(\d{1,2}\.\d{2})(?=(?:\s*k(?:obo)?\b)?\s+per\s+(?:50\s*k(?:obo)?\s+)?(?:ordinary\s+)?share)")

# Scans also turn the naira sign into "&": "A Final Dividend of &3.50k", "Three Naira Fifty Kobo (&3.50k)".
OCR_NAIRA_AS_AMPERSAND=re.compile(r"(?i)&\s?(?=\d{1,4}\.\d{2}\s*(?:k(?:obo)?\b|per\b))")

_SPLIT_WORDS=re.compile(r"(?i)\b(?:"+"|".join(r"\s?".join(w) for w in ("dividends","dividend","distribution","payable","payment","qualification","register","shareholders","ordinary","interim","approved","credited"))+r")\b")

def normalize_ngx_dividend_text(text: str) -> str:
    """Normalize common NGX/PDF extraction and OCR quirks."""
    text=OCR_NAIRA_AS_AMPERSAND.sub("N",text or "")
    text=re.sub(r"=\s?N\s?=\s*(?=\d)","N",text)      # the typed naira sign
    text=re.sub(r"(?i)(?<=\d)(\s*)k[e0]b[o0]\b",r"\1kobo",text)      # a scan's "40 kebo"
    text=re.sub(r"(?i)((?:US\s?\$|USD)\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:US\s*)?cents?)\s?/\s?(share|unit)\b",r"\1 per \2",text)
    text=OCR_NAIRA_AS_EIGHT.sub(lambda m:m.group(1)+" N"+m.group(2),text or "")
    # "N1:10kobo" is N1.10 (the colon is a misread decimal point and kobo a stray suffix), not 10 kobo.
    # Labels on the NGX form: "PAYMENT DATE:- June 4, 2015", "QUALIFICATION DATE: - April 10, 2015", and "Dividend payment: 18 August, 2015" for the payment date.
    text=re.sub(r"(?i)\b((?:qualification|record|payment|closure)\s+date)\s*:\s*[-–—]+\s*",r"\1: ",text)
    text=re.sub(rf"(?i)\bdividend\s+payment\s*(?:date\s*)?:\s*[-–—]?\s*(?=(?:{_WEEKDAY}\s*,?\s*)?(?:\d{{1,2}}(?:st|nd|rd|th)?\s*(?:day\s+of\s+|of\s+)?(?:{MONTHS})|(?:{MONTHS})\s+\d))","Payment date: ",text)
    text=re.sub(r"(?i)\bd\s+ividends?\b",lambda m:"dividend"+("s" if m.group(0).lower().endswith("s") else ""),text)  # a broken word: "d ividend"
    text=re.sub(r"(?i)(?<![A-Za-z0-9])(?:₦|NGN|N)\s*(\d{1,3})\s*[:;]\s*(\d{1,2})\s*kobo\b",lambda m:"N%s.%s"%(m.group(1),m.group(2)),text)
    # "N1.56kobo per ordinary share": the N sign and a decimal point make this naira (a stray "kobo" suffix), not 1.56 kobo
    text=NAIRA_WITH_KOBO_SUFFIX.sub(lambda m:"N"+(m.group(1) or m.group(2)),text or "")
    text=normalize_number_words(text or "")
    # "1 6th May 202 4", "24th May 2 02 4": digits of a day or year split by spaces
    # "Ma y 9, 2025", "Nov ember 12": a month name split by the PDF
    for _full in MONTHS.split("|"):
        if len(_full)>=3: text=re.sub(r"\b"+r"\s?".join(_full)+r"\b(?=\s*,?\s*\d)",_full,text)
    # An amount split at its decimal point: "N0. 22 per unit", "N1 .50k". Only after a naira or dollar sign and only when payout wording follows.
    text=re.sub(r"(?i)((?:₦|NGN|(?<![A-Za-z])N|US\s?\$|USD)\s*\d{1,4})(?:\s+\.\s*|\.\s+)(\d{1,4})(?=\s*(?:k(?:obo)?\b|per\b|for\s+(?:every|each)\b|\())",r"\1.\2",text)
    # Words the reader relies on, split by the PDF: "pa yable", "divi dend", "quali fication". Long words only, so nothing else can match.
    text=_SPLIT_WORDS.sub(lambda m:re.sub(r"\s+","",m.group(0)),text)
    text=re.sub(r"(?i)\b(on\s+or)\s+a\s+round\b",r"\1 around",text)
    _M="(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    text=re.sub(r"\b([0-3])\s([0-9])(st|nd|rd|th)\b",r"\1\2\3",text)
    text=re.sub(rf"(?i)\b({_M})\s*,?\s+(2)\s?(0)\s?(\d)\s?(\d)\b",lambda m:f"{m.group(1)} {m.group(2)}{m.group(3)}{m.group(4)}{m.group(5)}",text)
    # Scans turn "th" into stray marks: 14" of August 2020, 14* day of August. Only between a day number and a month, so nothing else can match.
    text=re.sub(rf"(?i)(?<![\d.,])(\d{{1,2}})\s*[\"“”'‘’`´*°™®^~!?]{{1,3}}\s*(?=,?\s*(?:day\s+)?(?:of\s+)?(?:{MONTHS})\b)",r"\1th ",text)
    # PDF text often splits ordinals from their number: "21 st August 2025", "11 th September"
    text=re.sub(r"(?i)\b(\d{1,2})\s+(st|nd|rd|th)\b(?=\s+(?:day\s+of\s+|of\s+)?(?:January|February|March|April|May|June|July|August|September|October|November|December))",r"\1\2",text)
    text=re.sub(r'(\d{1,2})[\u201c\u201d\u2018\u2019"\']+\s*(?:st|nd|rd|th)?\s+(January|February|March|April|May|June|July|August|September|October|November|December)',lambda m:m.group(1)+"th "+m.group(2),text,flags=re.I)
    text=re.sub(r'(\d{1,2})[\u201c\u201d\u2018\u2019"\']+\s+day\s+of',lambda m:m.group(1)+"th day of",text,flags=re.I)
    text=re.sub(r"(?i)(?<![\d.,])(\d)\s+(\d)\s*(kobo|kobos|k)\b",lambda m:f"{m.group(1)}{m.group(2)} {m.group(3)}",text)
    text=re.sub(r"(?i)\b(\d+(?:\.\d+)?)\s*k\b",r"\1 kobo",text)
    text=re.sub(r"((?:January|February|March|April|May|June|July|August|September|October|November|December)),?\s*\n\s*(\d{4})",r"\1 \2",text,flags=re.I)
    text=re.sub(r'\$8(0\.\d+)',r'₦\1',text); text=re.sub(r'\$80\.',r'₦0.',text)

    # Patch 57: NGX/OCR amount repairs belong in the real parser, not sitecustomize.
    # GTCO scans can render a decimal colon: "N1:00 per Ordinary Share".
    text=re.sub(r"(?i)(?<![A-Z0-9])(?P<cur>₦|NGN|N)\s*(?P<whole>\d{1,3})\s*:\s*(?P<frac>\d{1,2})(?=\s|\b)",lambda m:f"{m.group('cur')}{m.group('whole')}.{m.group('frac')}",text)
    # If an explicit naira marker precedes a decimal amount, a trailing "Kobo"
    # is contradictory OCR/filing noise. Keep the explicit currency semantics:
    # "N2.05 Kobo per share" -> "N2.05 per share", not 0.0205 naira.
    text=re.sub(r"(?i)(?<![A-Z0-9])(?P<cur>₦|NGN|N)\s*(?P<amount>\d+(?:\.\d+)?)\s+kobo\b",lambda m:f"{m.group('cur')}{m.group('amount')}",text)
    return text

def dividend_context_windows(text: str):
    anchors=(r"\binterim\s+dividend\b",r"\bfinal\s+dividend\b",r"\bspecial\s+dividend\b",r"\bdividend\s+announcement\b",r"\bcorporate\s+action\b",r"\bqualification\s+date\b",r"\bpayment\s+date\b",r"\bclosure\s+of\s+register\b",r"\bregister\s+of\s+members\b",r"\bper\s+(?:ordinary\s+)?share\b",r"\bper\s+unit\b",r"\bkobo\s+per\s+(?:ordinary\s+)?share\b",r"\bkobo\s+per\s+unit\b",r"\bincome\s+distribution\b",r"\bquarterly\s+distribution\b",r"\bapproved\s+(?:a\s+)?(?:final\s+|interim\s+)?dividend\b",r"\bresolved\s+(?:that\s+)?(?:a\s+)?(?:final\s+|interim\s+)?dividend\b",r"\brecommended\s+(?:a\s+)?(?:final\s+|interim\s+)?dividend\b",r"\bdividend\s+of\b",r"\bdistribution\s+of\b")
    windows=[]; seen=set()
    for pattern in anchors:
        for match in re.finditer(pattern,text,re.I):
            start=max(0,match.start()-500); end=min(len(text),match.end()+500); bucket=start//250
            if bucket in seen: continue
            seen.add(bucket); windows.append(text[start:end])
    if text: windows.insert(0,text[:2500])
    return windows

def window_has_current_dividend_evidence(window: str) -> bool:
    low=window.lower()
    if "dividend" not in low and "distribution" not in low: return False
    payout_value_language=bool(re.search(r"(?:per\s+(?:ordinary\s+)?share|for\s+every\s+(?:ordinary\s+)?share|per\s+unit|for\s+every\s+unit|\bkobo\b|(?:₦|ngn|naira)\s*\d)",low,re.I))
    action_language=any(p in low for p in ("approved","resolved","resolution","recommended","declared","proposed","qualification date","record date","payment date","closure of register","register of members","book closure","payable on","will be paid","payment will be made"))
    return payout_value_language and action_language

# a poor scan runs the words together ("AfinalDividendof12koboPer50kobo")
DIVIDEND_WORD_RE=re.compile(r"\b(dividend|distribution|cash distribution)\b|(?:final|interim|special)dividend|dividend\s*of\s*(?:n|₦)?\s*\d",re.I)
PER_SHARE_RE=re.compile(r"(?:₦|N|NGN|US\$|USD|cents?|kobo).{0,100}(?:per\s+(?:\d+(?:\.\d+)?\s*kobo\s+)?(?:ordinary\s+)?share|/share)|(?:per\s+(?:\d+(?:\.\d+)?\s*kobo\s+)?(?:ordinary\s+)?share|/share).{0,100}(?:₦|N|NGN|US\$|USD|cents?|kobo)",re.I|re.S)
DATE_CONTEXT_RE=re.compile(r"\b(qualification\s+date|record\s+date|payment\s+date|closure\s+of\s+register|register\s+of\s+members|close\s+of\s+business)\b",re.I)
APPROVAL_CONTEXT_RE=re.compile(r"\b(recommended|declared|approved|proposed|payable|will\s+be\s+paid)\b",re.I)

def has_dividend_evidence(text: str) -> bool:
    text=separate(text)
    if not DIVIDEND_WORD_RE.search(text): return False
    supporting=sum([bool(PER_SHARE_RE.search(text)),bool(DATE_CONTEXT_RE.search(text)),bool(APPROVAL_CONTEXT_RE.search(text))])
    return supporting>=1

def iso_date(value: str) -> str:
    if not value: return ""
    value=value.strip(" .,:;\n\t")
    try: return dateparser.parse(value,dayfirst=True,fuzzy=True).date().isoformat()
    except Exception: return ""

def first_match(patterns,text,flags=re.I|re.S):
    for pattern in patterns:
        m=re.search(pattern,text,flags)
        if m: return m.group(1).strip()
    return ""

_OTHER_ENTITY_AFTER=re.compile(r"^(?:(?!\.\s+[A-Z])(?!\bdividend\b).){0,160}?\b(?:is|are|was|were)\s+(?:proposed|declared|recommended|approved|payable)\s+by\s+(?:[A-Z][\w&.\-]*\s+){1,5}(?:Limited|Ltd|Company)\b",re.S)
_OTHER_ENTITY_BEFORE=re.compile(r"\b(?:proposed|declared|recommended|approved)\s+by\s+(?:[A-Z][\w&.\-]*\s+){1,5}(?:Limited|Ltd)\s*,?\s*(?:while\s+)?(?:a|an|the)?\s*(?:final\s+|interim\s+)?dividend\s+(?:of\s+)?$",re.S)
def is_other_entity_dividend(window: str, start: int, end: int) -> bool:
    """True when the amount belongs to a subsidiary or another named company ("a dividend of N1.35 per share ... is proposed by Vitablom Nigeria Limited")."""
    return bool(_OTHER_ENTITY_AFTER.match(window[end:end+200]) or _OTHER_ENTITY_BEFORE.search(window[max(0,start-160):start+40]))

CONFLICT_MARGIN=20
COMPONENT=re.compile(r"(?i)\b(interim|final|special)\s+(?:dividend|distribution)\s+(?:at\s+a\s+rate\s+of\s+|of\s+|in\s+the\s+(?:sum|amount)\s+of\s+)?\(?(US\$|USD|US|N|₦|NGN)?\s*([0-9]+(?:\.[0-9]+)?)\s*(cents?|kobo)?")
def dividend_components(windows):
    """One announcement that declares two parts to be paid together (for example an interim and a special dividend in US cents).
    The two parts must be named next to each other and joined by 'and' / 'plus'. A past interim mentioned beside a new final is not a part."""
    for w in windows:
        found=[]
        for m in COMPONENT.finditer(w):
            kind=m.group(1).lower(); sym=(m.group(2) or "").upper(); u=(m.group(4) or "").lower(); val=float(m.group(3))
            if u.startswith("cent"): cur,amt="USD",val/100.0
            elif u=="kobo": cur,amt="NGN",val/100.0
            elif sym in ("N","₦","NGN"): cur,amt="NGN",val
            elif sym in ("US$","USD"): cur,amt="USD",val
            else: continue
            if amount_not_this_dividend(w,m.start(3)): continue
            found.append((m,kind,cur,amt))
        for (m1,k1,c1,a1),(m2,k2,c2,a2) in zip(found,found[1:]):
            gap=w[m1.end():m2.start()]
            if k1!=k2 and c1==c2 and len(gap)<=140 and re.search(r"(?i)\b(?:and|plus)\b",gap) and not re.search(r"\.\s+[A-Z]",gap):
                return c1,{k1:a1,k2:a2}
    return None

# An amount that is written as already paid, as the year's running total, or as a different earlier dividend is not the dividend this notice announces.
NOT_THIS_DIVIDEND=re.compile(r"(?i)(declared\s+and\s+paid|(?:already|previously)\s+paid|(?:has|have)\s+(?:already\s+)?been\s+paid|(?:was|were)\s+(?:already\s+)?paid|paid\s+an?\s+(?:interim|final|special)\s+(?:dividend|distribution)|br(?:ing|ings|inging|ought)\s+(?:the\s+|our\s+|its\s+)?total|total\s+(?:of\s+)?(?:the\s+)?(?:dividends?|distributions?)|in\s+addition\s+to\s+(?:the\s+)?(?:interim|final|special)|(?:with|together\s+with)\s+the\s+(?:interim|final|special)\s+(?:dividend|distribution)|having\s+paid\s+an?\s+(?:interim|final|special)|aggregate\s+(?:dividend|distribution))")
_LAST_PREFIX=""
PAID_CLAUSE=re.compile(r"(?i)(?:having\s+paid|already\s+paid|previously\s+paid|declared\s+and\s+paid|paid\s+an?|(?:in\s+addition\s+to|together\s+with|with)\s+the)\s+(?:an?\s+|the\s+)?(?:interim|final|special)\s+(?:dividend|distribution)[^.;]{0,90}")
# the same said the other way round: "an interim dividend of 10 kobo per share had earlier been paid"
PAID_CLAUSE_AFTER=re.compile(r"(?i)\b(?:interim|final|special)\s+(?:dividend|distribution)(?:(?!dividend|distribution)(?:[^.;]|\.(?=\d))){0,130}?(?:(?:had|has|have)\s+(?:earlier\s+|already\s+|previously\s+|also\s+)?been\s+paid|(?:was|were)\s+(?:earlier\s+|already\s+|previously\s+)?paid|(?:earlier|already|previously)\s+paid)")
def _kobo_suffix_needs_review(match):
    """A naira sign, a decimal amount with exactly two decimal places and a trailing 'kobo' label ("N0.35 Kobo", "N 0.55 Kobo", "N1.05kobo") is a naira amount: the
    explicit naira sign wins over the trailing label. One decimal place ("N0.5 kobo") stays under review."""
    if not match: return False
    num=match.group(1) or match.group(2) or ""
    return not re.fullmatch(r"\d+\.\d{2}",num)

# "65 kobo for every share of 50 kobo", "per ordinary share of N0.50 each": what follows "share of" is the share's face value, never the dividend.
NOMINAL_VALUE_BEFORE=re.compile(r"(?i)\bshares?\s+(?:of|at)\s+(?:₦|NGN|N)?\s*$")

def amount_not_this_dividend(window,start):
    before=window[max(0,start-110):start]
    if NOMINAL_VALUE_BEFORE.search(before): return True
    # "a full year dividend of N5.50 per share comprising an interim of N1.50 paid in August and a final of N4.00": the year's total
    if re.search(r"(?i)full[\s-]*year\s+(?:dividend|distribution)\s+of\s*(?:₦|NGN|N)?\s*$",before) and re.search(r"(?i)^[^.;]{0,20}(?:\.\d[^.;]{0,60})?\s(?:comprising|consisting\s+of|made\s+up\s+of|being)\b",window[start:start+130]): return True
    if any(m.start()<=start<m.end() and not re.search(r"(?i)out\s+of\s+which",window[start:m.end()]) for m in PAID_CLAUSE_AFTER.finditer(window)): return True
    cut=max(before.rfind("."),before.rfind(";"))
    return bool(NOT_THIS_DIVIDEND.search(before[cut+1:] if cut>=0 else before))

def infer_currency_and_dps(text: str, doc_type: str="unknown", trace=None, info=None):
    global _LAST_PREFIX
    _LAST_PREFIX=""     # nothing may carry over from the document read before this one
    if info is not None:
        m0=NAIRA_WITH_KOBO_SUFFIX.search(text or "")
        if m0 and _kobo_suffix_needs_review(m0): info['kobo_suffix']=m0.group(0)
    text=normalize_number_words(text or "")
    windows=dividend_context_windows(text)
    if doc_type in ("financial_statement","agm"): windows=[w for w in windows if window_has_current_dividend_evidence(w)]
    if not windows: return "",None
    _face=r"(?:(?:₦|NGN|N)?\s*\d+(?:\.\d+)?\s*(?:k(?:obo)?|naira)?\s+)?"          # "per 50 kobo ordinary share", "per N1.00 ordinary share"
    _one=r"(?:(?:1|one)\s*(?:\(\s*(?:1|one)\s*\)\s*)?)?"                            # "for every 1 (One) share"
    recipient=(rf"(?:(?:per|for)\s+(?:every\s+|each\s+)?{_one}{_face}(?:ordinary\s+)?share(?:\s+of\s+(?:\d+(?:\.\d+)?)\s*kobo(?:\s+each)?)?|(?:per|for)\s+(?:every\s+|each\s+)?{_one}unit)")
    payout=r"(?:dividend|distribution)"; candidates=[]
    contexts={}
    def add(currency,value,score,window,matched="",pos=None,apos=None):
        if apos is not None and amount_not_this_dividend(window,apos[0]):
            if trace is not None: trace.append({'score':score,'currency':currency,'value':float(value),'window':'','match':'EXCLUDED, already paid or a running total: '+re.sub(r'\s+',' ',matched)[:200]})
            return
        if pos is not None and is_other_entity_dividend(window,pos[0],pos[1]):
            if trace is not None: trace.append({'score':score,'currency':currency,'value':float(value),'window':'','match':'EXCLUDED, another company\'s dividend: '+re.sub(r'\s+',' ',matched)[:200]})
            return
        try: value=float(value)
        except Exception: return
        if value<=0 or value>500: return
        low=window.lower()
        if "qualification date" in low or "record date" in low: score+=20
        if "payment date" in low or "payable on" in low: score+=20
        if "approved" in low or "resolved" in low or "declared" in low: score+=20
        if "recommended" in low or "proposed" in low: score+=12
        if "interim dividend" in low or "final dividend" in low: score+=18
        if "per ordinary share" in low or "per share" in low or "per unit" in low: score+=15
        candidates.append((score,currency,value))
        if apos is not None: contexts.setdefault((score,currency,value),window[max(0,apos[0]-90):apos[0]])
        if trace is not None: trace.append({'score':score,'currency':currency,'value':value,'window':re.sub(r'\s+',' ',window)[:400],'match':re.sub(r'\s+',' ',matched)[:300]})
    naira_patterns=[(125,rf"(?:final|interim|special|gross)?\s*{payout}\s+(?:of\s+)?(?:₦|NGN|N)\s*([0-9]+(?:\.[0-9]+)?)\s*(?:k(?:obo)?\b\s*)?(?:\([^)]*\)\s*)?(?:only\s+)?{recipient}"),(110,rf"(?:approved|resolved|recommended|declared|proposed)?[^.\n]{{0,140}}?(?:final|interim|special|gross)?\s*{payout}[^.\n]{{0,220}}?(?:of|at|being|equivalent\s+to|amounting\s+to)?\s*(?:₦|NGN|N)\s*([0-9]+(?:\.[0-9]+)?)\s*(?:k(?:obo)?\b\s*)?(?:\([^)]*\)\s*)?(?:only\s+)?{recipient}"),(95,rf"(?:₦|NGN|N)\s*([0-9]+(?:\.[0-9]+)?)\s*(?:\([^)]*\)\s*)?(?:only\s+)?{recipient}[^.\n]{{0,180}}?{payout}")]
    naira_patterns+=[(112,rf"(?:{payout})[^.\n]{{0,160}}?\bof\s+([0-9]+(?:\.[0-9]+)?)\s+naira\s+{recipient}")]
    kobo_patterns=[(118,rf"(?:pay|paid|payment\s+of)\s+(?:a\s+)?(?:final\s+|interim\s+)?{payout}\s+of\s+([0-9]+(?:\.[0-9]+)?)\s*kobo\s+each\b"),(130,rf"(?:dividend|distribution)[^.\n]{{0,180}}?([0-9](?:\s+[0-9])+)\s*kobo"),(125,rf"(?:final|interim|special|gross)?\s*{payout}\s+(?:of\s+)?([0-9]+(?:\.[0-9]+)?)\s*kobo\s*(?:\([^)]*\)\s*)?(?:only\s+)?{recipient}"),(120,rf"(?:approved|resolved|recommended|declared|proposed)[^.\n]{{0,180}}?{payout}[^.\n]{{0,180}}?([0-9]+(?:\.[0-9]+)?)\s*kobo\s*(?:\([^)]*\)\s*)?(?:only\s+)?{recipient}"),(115,rf"(?:approved|resolved|recommended|declared|proposed)?[^.\n]{{0,140}}?(?:final|interim|special|gross)?\s*{payout}[^.\n]{{0,220}}?([0-9]+(?:\.[0-9]+)?)\s*kobo\s*(?:\([^)]*\)\s*)?(?:only\s+)?{recipient}"),(100,rf"([0-9]+(?:\.[0-9]+)?)\s*kobo\s*(?:\([^)]*\)\s*)?(?:only\s+)?{recipient}[^.\n]{{0,180}}?{payout}"),(90,rf"{payout}[^.\n]{{0,240}}?([0-9]+(?:\.[0-9]+)?)\s*kobo[^.\n]{{0,100}}?{recipient}")]
    # "A final dividend of N0.50 subject to appropriate withholding tax" -- no "per share" wording, but the amount follows the payout word directly and
    # is followed by the usual tax/approval condition.
    naira_patterns+=[(104,rf"(?:final|interim|special)\s+{payout}\s+of\s+(?:₦|NGN|N)\s*([0-9]+\.[0-9]{{1,4}})(?:\s*\([^)]*\))?\s*(?=,?\s*(?:subject|will\s+be\s+paid|payable))")]
    naira_patterns+=[(100,rf"(?:i\.e\.?,?|that\s+is,?|equivalent\s+to)\s+(?:₦|NGN|N)\s*([0-9]+(?:\.[0-9]+)?)\s*(?:only\s+)?{recipient}")]
    kobo_patterns+=[(100,rf"(?:i\.e\.?,?|that\s+is,?|equivalent\s+to)\s+([0-9]+(?:\.[0-9]+)?)\s*kobo\s+{recipient}")]
    # "A dividend payment of N1.2 billion, representing 60 kobo per ordinary share ... was approved": the aggregate's own decimal point stops the broader patterns.
    kobo_patterns+=[(106,rf"(?:representing|being|working\s+out\s+to)\s+([0-9]+(?:\.[0-9]+)?)\s*kobo\s+{recipient}")]
    naira_patterns+=[(106,rf"(?:representing|being|working\s+out\s+to)\s+(?:₦|NGN|N)\s*([0-9]+(?:\.[0-9]+)?)\s*{recipient}")]
    usd_patterns=[(110,rf"(?:approved|resolved|recommended|declared|proposed)?[^.\n]{{0,140}}?(?:final|interim|special|gross)?\s*{payout}[^.\n]{{0,220}}?(?:USD|US\$|US\s*)?([0-9]+(?:\.[0-9]+)?)\s*(?:US\s*)?cents?\s*(?:\([^)]*\)\s*)?(?:only\s+)?{recipient}")]
    for window in windows:
        for score,pattern in naira_patterns:
            for m in re.finditer(pattern,window,re.I|re.S): add("NGN",m.group(1),score,window,m.group(0),m.span(),m.span(1))
        for score,pattern in kobo_patterns:
            for m in re.finditer(pattern,window,re.I|re.S):
                raw_value=m.group(1)
                if re.search(r"\s",raw_value): raw_value=re.sub(r"\s+","",raw_value)
                raw_kobo=float(raw_value)
                if raw_kobo<1: continue
                add("NGN",raw_kobo/100.0,score,window,m.group(0),m.span(),m.span(1))
        # "US$0.045 per ordinary share", "USD 0.045 per share": whole dollars, not cents
        for m in re.finditer(rf"(?:{payout})[^.\n]{{0,220}}?(?:US\s?\$|USD|\$)\s*([0-9]+(?:\.[0-9]+)?)(?!\s*(?:US\s*)?cents?\b)\s*(?:\([^)]*\)\s*)?(?:only\s+)?{recipient}",window,re.I|re.S):
            add("USD",float(m.group(1)),126,window,m.group(0),m.span(),m.span(1))
        for score,pattern in usd_patterns:
            for m in re.finditer(pattern,window,re.I|re.S): add("USD",float(m.group(1))/100.0,score,window,m.group(0),m.span(),m.span(1))
        for v,sp,ap,said in form_amounts(window): add("NGN",round(v,6),121,window,said,sp,ap)
    if not candidates:
        for window in windows:
            for v,sp,ap,said,doubt in stated_amounts(window):
                add("NGN",round(v,6),90,window,said,sp,ap)
                if doubt and info is not None: info['unit']=(round(v,6),doubt)
    if not candidates: return "",None
    candidates.sort(key=lambda item:item[0],reverse=True); top,currency,value=candidates[0]
    comp=dividend_components(windows)
    if comp and any(abs(v-value)<1e-9 for v in comp[1].values()) and comp[0]==currency:
        value=round(sum(comp[1].values()),6)
        if info is not None: info['components']=comp[1]
    _LAST_PREFIX=contexts.get((top,currency,value),"")
    if info is not None:
        parts=list((info.get('components') or {}).values())
        rivals=sorted({round(v,6) for sc,cu,v in candidates if sc>=top-CONFLICT_MARGIN and cu==currency and abs(v-value)>0.01*max(value,1e-9) and not any(abs(v-q)<1e-9 for q in parts)})
        if rivals: info['conflict']=[value]+rivals
    return currency,value

def infer_dividend_type(text: str)->str:
    low=text.lower()
    if "distribution announcement" in low or "income distribution" in low or "quarterly distribution" in low or ("distribution" in low and "per unit" in low): return "distribution"
    if "special dividend" in low and "interim dividend" in low: return "interim+special"
    if "special dividend" in low and "final dividend" in low: return "final+special"
    if "special dividend" in low: return "special"
    if "interim dividend" in low: return "interim"
    if "final dividend" in low: return "final"
    if "distribution" in low: return "distribution"
    return "dividend"

def extract_labeled_date(label: str,text: str)->str:
    return first_date([rf"{label}\s*[:\-]?\s*(?:is|of|on)?\s*(?:or\s+before\s+)?{DATE_TOKEN}",rf"{label}[^.]{{0,80}}?(?:will\s+be|shall\s+be|is)\s+{DATE_TOKEN}"],text)

_SHUT_ON=rf"(?:register|books?)\b[^.;]{{0,90}}?\bclosed\s+(?:from|on)\s+(?:the\s+)?{DATE_TOKEN}"
_HELD_ON=(rf"(?:register\s+of|registered\s+(?:in|on|as)|names?\s+(?:are\s+|were\s+)?(?:registered|appear))[^.]{{0,160}}?close\s+of\s+business\s*(?:on|as\s+at|as\s+of)?\s+(?:the\s+)?{DATE_TOKEN}",
          rf"qualification\s+date\W{{0,6}}close\s+of\s+business\s+(?:on|of)\s+(?:the\s+)?{DATE_TOKEN}")
def extract_qualification_date(text: str)->str:
    """The last day on which a holder must be registered. Nobody can be registered on a day the books are shut: where the day read is the day the closing begins, and the paper names one single day at whose close of business holders must be registered, a few days before, that one is meant.
    (A table of dates printed with the day in front of its label, "20 November Qualification date 21 November Register close date", reads one line too low.)"""
    day=_read_qualification_date(text)
    if not day or day not in _all_dates(_SHUT_ON,text):return day
    held={d for p in _HELD_ON for d in _all_dates(p,text)}
    if len(held)!=1:return day
    other=held.pop(); gap=(datetime.fromisoformat(day)-datetime.fromisoformat(other)).days
    return other if 1<=gap<=7 else day

def _read_qualification_date(text: str)->str:
    explicit=extract_labeled_date(r"(?:qualification\s+date|record\s+date)",text)
    if explicit:return explicit
    text=re.sub(r"(?i)\b((?:mon|tues|wednes|thurs|fri|satur|sun)day)\s*\.\s*(?=\d|[a-z]+\s+\d)",r"\1, ",text)
    # The register wording that defines entitlement: "... register of members at the close of business on April 25th". It outranks the day the register closes.
    strict=first_date([rf"(?:register\s+of|registered\s+(?:in|on|as)|names?\s+(?:are\s+|were\s+)?(?:registered|appear))[^.]{{0,160}}?close\s+of\s+business\s*(?:on|as\s+at|as\s+of)?\s+(?:the\s+)?{DATE_TOKEN}"],text)
    if strict:return strict
    loose=_loose_qualification_date(text)
    # Minutes open with "the Annual General Meeting held on Monday, April 27, 2026": the day of the meeting, or the day the register closes, is not the qualification date.
    for other in (rf"(?:meeting|agm)[^.;]{{0,200}}?\bheld\b[^.;]{{0,60}}?\bon\s+(?:the\s+)?{DATE_TOKEN}", rf"\bdated\s+(?:this\s+)?(?:the\s+)?{DATE_TOKEN}"):
        if loose and loose in _all_dates(other,text): return ""
    return loose

def _all_dates(pattern,text):
    out=set()
    for m in re.finditer(pattern,text,re.I):
        try: out.add(str(date_from_match(m)))
        except Exception: pass
    return out

def _loose_qualification_date(text: str)->str:
    entitlement=first_date([rf"(?:register\s+of\s+(?:members|shareholders|unit\s*holders|the\s+(?:bank|company))|names\s+are\s+registered)[^.]{{0,120}}?(?:close\s+of\s+business\s+on|as\s+at|as\s+of|on)\s+(?:the\s+)?{DATE_TOKEN}"],text)
    if entitlement:return entitlement
    entitlement_patterns=[rf"(?:dividend|distribution)[\s\S]{{0,500}}?(?:shareholders?\s+whose\s+names\s+appear\s+in\s+the\s+register|shareholders?\s+whose\s+names\s+are\s+registered|names\s+are\s+registered|register\s+of\s+members)[\s\S]{{0,320}}?(?:close\s+of\s+business\s+on|as\s+at\s+the\s+close\s+of\s+business\s+on|as\s+at|on)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)?\s*,?\s*(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\s+\d{{4}})",rf"(?:shareholders?\s+whose\s+names\s+appear\s+in\s+the\s+register|shareholders?\s+whose\s+names\s+are\s+registered|names\s+are\s+registered|register\s+of\s+members)[\s\S]{{0,320}}?(?:close\s+of\s+business\s+on|as\s+at\s+the\s+close\s+of\s+business\s+on|as\s+at|on)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)?\s*,?\s*(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\s+\d{{4}})[\s\S]{{0,400}}?(?:dividend|distribution)"]
    result=iso_date(first_match(entitlement_patterns,text))
    if result:return result
    wider_patterns=[rf"(?:shareholders?\s+whose\s+names\s+appear\s+in\s+the\s+register|register\s+of\s+members\s+as\s+at|register\s+of\s+members\s+at\s+the\s+close)[\s\S]{{0,200}}?(?:close\s+of\s+business\s+on|as\s+at|on)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)?\s*,?\s*(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\s+\d{{4}})",rf"paid\s+to\s+shareholders?[\s\S]{{0,200}}?as\s+of\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)?\s*,?\s*(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\s+\d{{4}})",rf"qualification\s+date[\s|:·]+\s*(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)?\s*,?\s*(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\s+\d{{4}})",rf"(?:close\s+of\s+business\s+on|close\s+of\s+business)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)?\s*,?\s*(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\s+\d{{4}})"]
    day_of_patterns=[rf"close\s+of\s+business\s+on\s+(\d{{1,2}}(?:st|nd|rd|th)?\s+day\s+of\s+(?:{MONTHS})\s+\d{{4}})",rf"(\d{{1,2}}(?:st|nd|rd|th)?\s+day\s+of\s+(?:{MONTHS})\s+\d{{4}})",rf"qualification\s+date[\s\n]+.{{0,30}}?(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\s+\d{{4}})",rf"qualification\s+date[\s\n]+.{{0,30}}?(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS}))"]
    result=iso_date(first_match(day_of_patterns,text))
    if result:return result
    return iso_date(first_match(wider_patterns,text))

# How notices introduce the day the money goes out. "on or around", "by", "on Friday, the 30th of May".
_WHEN=r"(?:on|by)\s+(?:or\s+(?:before|around|about)\s+)?(?:the\s+)?(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day\s*,?\s*(?:the\s+)?)?"

# "the payment date for shareholders listed on the London Stock Exchange is ...": a date for holders elsewhere is not the payment date in Nigeria.
_OTHER_HOLDERS=r"(?:shareholders|holders|members|investors)\s+(?:listed\s+|registered\s+|holding\s+(?:shares\s+)?)?on\s+(?:the\s+)?(?:lse|jse|brvm|gse|london|johannesburg|ghana)|depositary"

def extract_payment_date(text: str)->str:
    text=re.sub(r"(?i)\b(\d{1,2})\s*(?:[%*\u2122\u00ae\u00b0?|'\u2018\u2019\u201c\u201d\"]+)\s*(?=(?:day\s+of\s+)?(?:"+MONTHS+r")\b)",r"\1 ",text)   # 25% May, 22(tm) November: a scanned "th"
    # A statement of when shareholders are paid. None of these may cross the register or qualification wording, a "dated this" line or an earlier dividend.
    gap=rf"(?:(?!{_OTHER_HOLDERS}|register|close\s+of\s+business|dated|qualification|announcement|had\s+(?:earlier\s+)?been\s+paid)[^.])"
    first=first_date([
        rf"payment\s+date\s*[:\-]?\s*(?:is\s+)?{_WHEN}{DATE_TOKEN}",
        rf"\b{_WHEN}{DATE_TOKEN}\s*,?\s*(?:the\s+)?(?:cash\s+|final\s+|interim\s+|special\s+|total\s+)*(?:dividends?|distributions?)\s+(?:will|shall)\s+be\s+(?:paid|credited|remitted)",
        rf"(?:dividends?|distributions?|warrants)\b{gap}{{0,40}}?\b(?:will|shall|to|is|are)\s+(?:be\s+|become\s+)*(?:paid|payable|credited|remitted)\b{gap}{{0,60}}?\b{_WHEN}{DATE_TOKEN}",
        rf"accounts?\s+(?:will\s+be\s+|shall\s+be\s+)?credited\b{gap}{{0,80}}?\b{_WHEN}{DATE_TOKEN}",
        rf"\b(?:will|shall)\s+be\s+credited\s+{_WHEN}{DATE_TOKEN}",
        rf"\bpay\s+the\s+same\s+{_WHEN}{DATE_TOKEN}",
        rf"payment\s+date{gap}{{0,90}}?\b(?:will|shall)\s+be\s+{_WHEN}{DATE_TOKEN}",
        rf"payment\s+date\s+of\s+(?:the\s+)?{DATE_TOKEN}",
    ],text)
    if first: return first
    patterns=[rf"dividend\s+of\s+[0-9.]+\s*kobo\s+each\s+on\s+(?:all\s+(?:the\s+)?)?(?:issued\s+)?(?:ordinary\s+)?shares?\s+on\s+{DATE_TOKEN}",rf"(?<![A-Za-z])j?on\s+(?:or\s+before\s+)?{DATE_TOKEN}\s*,?\s*(?:the\s+)?(?:cash\s+|final\s+|interim\s+|total\s+)*(?:dividends?|distributions?)\s+(?:will\s+be|shall\s+be|is\s+to\s+be)\s+['\u2018\u2019\"]?(?:paid|credited|remitted)",rf"(?:payment|distribution)\s+date(?:(?!{_OTHER_HOLDERS})[^.]){{0,100}}?\b(?:will\s+be|shall\s+be|is)\s+(?:on\s+)?(?:the\s+)?{DATE_TOKEN}",rf"(?:cash\s+dividend\s+)?(?:payment|distribution)\s+date\s*[:\-]?\s*(?:on\s+(?:or\s+around\s+|the\s+)?|by\s+|around\s+|no\s+later\s+than\s+)?(?:or\s+before\s+)?{DATE_TOKEN}",rf"payable\s+on\s+(?:the\s+)?{DATE_TOKEN}",
        # Verb before date; do not cross register or qualification wording.
        rf"(?:dividends?|distributions?)\s+(?:will|shall|was|were)\s+(?:be\s+)?(?:paid|credited|remitted)(?:(?!register|close\s+of\s+business)[^.]){{0,60}}?\bon\s+(?:or\s+before\s+)?{DATE_TOKEN}",
        # the subject can be far from the verb: "(bringing the total to N4.00K) will be paid via e-mandate on May 8th, 2024"
        rf"\)\s*(?:will|shall)\s+be\s+(?:paid|credited|remitted)(?:(?!register|close\s+of\s+business)[^.]){{0,60}}?\bon\s+(?:or\s+before\s+)?{DATE_TOKEN}"]
    return first_date(patterns,text)

def extract_closure_date(text: str)->str:
    """First day the register is closed, as an ISO date."""
    labeled=extract_labeled_date(r"(?:closure\s+of\s+register|closure\s+date)",text)
    if labeled:return labeled
    m=re.search(rf"register\s+of\s+(?:members|shareholders|unit\s*holders)\s+(?:will|shall)\s+be\s+closed\s+(?:from\s+)?(?:{_WEEKDAY}\s*,?\s*)?(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:({MONTHS})\s*,?\s*)?(?:((?:19|20)\d\d)\s*)?(?:to|and|-|–)\s*(?:{_WEEKDAY}\s*,?\s*)?\d{{1,2}}(?:st|nd|rd|th)?\s*({MONTHS})\s*,?\s*((?:19|20)\d\d)",text,re.I|re.S)
    if not m:return ""
    day,month,year,end_month,end_year=m.groups()
    month=month or end_month
    if not year:
        year=end_year
        if _MONTH_NUM[month.lower()]>_MONTH_NUM[end_month.lower()]:year=str(int(end_year)-1)
    return iso_date(f"{day} {month} {year}")

def extract_announcement_date(text: str)->str:
    head=text[:2500]; patterns=[rf"(?:^|\n)\s*(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS})\s+\d{{4}})\s*(?:\n|$)",rf"(?:^|\n)\s*((?:{MONTHS})\s+\d{{1,2}}(?:st|nd|rd|th)?[,]?\s+\d{{4}})\s*(?:\n|$)",r"(?:^|\n)\s*(\d{1,2}[/-]\d{1,2}[/-]\d{4})\s*(?:\n|$)"]
    return iso_date(first_match(patterns,head,flags=re.I|re.M))

def clean_company_name(raw: str)->str:
    raw=re.sub(r"\s+"," ",raw).strip(" :-")
    raw=re.split(r"\s*-\s*(?:POST BOARD MEETING|ANNUAL GENERAL MEETING|AGM|ANNOUNCEMENT|BOARD APPROVAL|RESOLUTION|DIVIDEND|CORPORATE ACTION|QUARTER\s+\d+)",raw,maxsplit=1,flags=re.I)[0]
    return raw[:160]

_TICKER_TO_COMPANY={"GTCO":"Guaranty Trust Holding Company Plc","ZENITHBANK":"Zenith Bank Plc","MTNN":"MTN Nigeria Communications Plc","ACCESSCORP":"Access Holdings Plc","UBA":"United Bank for Africa Plc","DANGCEM":"Dangote Cement Plc","BUAFOODS":"BUA Foods Plc","BUACEMENT":"BUA Cement Plc","SEPLAT":"Seplat Energy Plc","AIRTELAFRI":"Airtel Africa Plc","STANBIC":"Stanbic IBTC Holdings Plc","FIDELITYBK":"Fidelity Bank Plc","FCMB":"FCMB Group Plc","FIRSTHOLDCO":"First HoldCo Plc","FBNH":"FBN Holdings Plc","OKOMUOIL":"Okomu Oil Palm Plc","PRESCO":"Presco Plc","NESTLE":"Nestle Nigeria Plc","GUINNESS":"Guinness Nigeria Plc","NB":"Nigerian Breweries Plc","UPDCREIT":"UPDC Real Estate Investment Trust","NIDF":"Nigeria Infrastructure Debt Fund","AFRIPRUD":"Africa Prudential Plc","HONYFLOUR":"Honeywell Flour Mill Plc","DANGSUGAR":"Dangote Sugar Refinery Plc","WAPCO":"Lafarge Africa Plc","UACN":"UAC of Nigeria Plc","TRANSCORP":"Transcorp Plc","CUSTODIAN":"Custodian Investment Plc","UCAP":"United Capital Plc","VFDGROUP":"VFD Group Plc","CAP":"Chemical and Allied Products Plc","BETAGLAS":"Beta Glass Plc","UNILEVER":"Unilever Nigeria Plc","FLOURMILL":"Flour Mills of Nigeria Plc","NASCON":"NASCON Allied Industries Plc","CADBURY":"Cadbury Nigeria Plc","VITAFOAM":"Vitafoam Nigeria Plc","CUTIX":"Cutix Plc","WEMABANK":"Wema Bank Plc","IKEJAHOTEL":"Ikeja Hotel Plc","REDSTAREX":"Red Star Express Plc","UPL":"University Press Plc","LEARNAFRCA":"Learn Africa Plc","ACADEMY":"Academy Press Plc","ARADEL":"Aradel Holdings Plc","AIICO":"AIICO Insurance Plc","TIP":"The Initiates Plc","CORNERST":"Cornerstone Insurance Plc","MANSARD":"AXA Mansard Insurance Plc","JAIZBANK":"Jaiz Bank Plc","STERLINGNG":"Sterling Financial Holdings Company Plc","MAYBAKER":"May & Baker Nigeria Plc","FIDSON":"Fidson Healthcare Plc","PZ":"P.Z. Cussons Nigeria Plc","NGXGROUP":"Nigerian Exchange Group Plc","TRANSCOHOT":"Transcorp Hotels Plc","JBERGER":"Julius Berger Nigeria Plc","TOTAL":"TotalEnergies Marketing Nigeria Plc"}

def infer_company(text: str,source_title: str,ticker: str="")->str:
    if ticker:
        clean=_TICKER_TO_COMPANY.get(ticker.upper().strip(),"")
        if clean:return clean
    if source_title:
        candidate=clean_company_name(source_title.replace("_"," ").strip())
        if len(candidate)>=3:return candidate
    candidate=first_match([r"^\s*([A-Z][A-Z0-9&().,'' \-]{3,100}?(?:PLC|LIMITED))\b",r"([A-Z][A-Z0-9&().,'' \-]{3,100}?(?:PLC|LIMITED))\s+(?:hereby|announces?|has announced)"],text,flags=re.I|re.M)
    return clean_company_name(candidate)

def make_event_id(ticker: str,company: str,qual: str,pay: str,dps,dtype: str)->str:
    canonical="|".join([ticker.upper().strip(),company.upper().strip(),qual,pay,f"{dps:.6f}" if dps is not None else "",dtype.lower().strip()])
    return hashlib.sha1(canonical.encode("utf-8")).hexdigest()[:16]

def infer_status(text: str)->str:
    low=text.lower()
    if "cancelled dividend" in low or "dividend has been cancelled" in low:return "cancelled"
    proposed_patterns=[r"dividend[\s\S]{0,400}?proposed\s+to\s+(?:the\s+)?members",r"dividend[\s\S]{0,400}?for\s+approval\s+at",r"dividend[\s\S]{0,400}?subject\s+to\s+shareholders?[’']?\s+approval",r"recommended\s+(?:a\s+)?(?:final|interim|special)?\s*dividend",r"proposed\s+(?:final|interim|special)?\s*dividend"]
    if any(re.search(p,low,re.I|re.S) for p in proposed_patterns):return "proposed"
    if "revised dividend" in low or "amended dividend" in low:return "amended"
    return "declared"

def parse_dividend_pdf(text: str,source_url: str,source_title: str="",ticker: str=""):
    from .tickers import guard_ticker
    ticker=guard_ticker(ticker,source_title,_TICKER_TO_COMPANY.get((ticker or "").upper().strip(),""))
    # PDF text carries hard line breaks (often " \n" in the middle of a sentence). Every pattern below assumes single spaces, so a break between the
    # amount and its wording used to hide the amount entirely and let another document lend its own. Read the text as one line.
    text=re.sub(r"\s+"," ",separate(text))
    text=OCR_NAIRA_AS_AMPERSAND.sub("N",text)
    _ks=NAIRA_WITH_KOBO_SUFFIX.search(text or ""); _o8=OCR_NAIRA_AS_EIGHT.search(text or ""); _orig=text or ""
    text=normalize_ngx_dividend_text(text); doc_type=classify_document(source_title,text); info={}; currency,dps=infer_currency_and_dps(text,doc_type,None,info)
    _rest=rest_to_pay(text,float(dps)) if dps and currency=="NGN" else None
    if _rest: dps,info['rest']=_rest[0],_rest
    elif dps and re.search(r"(?i)out\s+of\s+which[^;]{0,90}\bpaid\b",text): info['part']=True
    if _ks and _kobo_suffix_needs_review(_ks): info['kobo_suffix']=_ks.group(0)
    # "N45 Kobo": forty-five naira or forty-five kobo. The document does not say, so neither do we.
    _ik=re.search(r"(?i)(?<![A-Za-z0-9])(?:₦|NGN|N)\s*(\d+)\s*k(?:obo)?\b(?!\s*each)",_orig)
    if _ik and dps and round(float(dps),8) in (float(_ik.group(1)),float(_ik.group(1))/100.0): info['kobo_suffix']=_ik.group(0)
    for _cm in re.finditer(r"(?i)(?:₦|NGN|\bN)\s*(\d+\.\d{2})\s*kobo\s*\(\s*(?:₦|NGN|N)?\s*([\d.]+)\s*(kobo|naira)?\s*\)",normalize_number_words(_orig)):
        _w=float(_cm.group(2)) / (100.0 if (_cm.group(3) or "").lower()=="kobo" else 1.0)
        if abs(_w-float(_cm.group(1)))>0.0001: info['kobo_suffix']=_cm.group(0)+" (the amount in words disagrees with the figure)"
    if _o8 and not re.search(rf"(?i)(?:₦|NGN|\bN)\s*{re.escape(_o8.group(2))}(?!\d)",OCR_NAIRA_AS_EIGHT.sub("",_orig)): info['ocr_eight']=_o8.group(0)
    qualification=extract_qualification_date(text); payment=extract_payment_date(text); closure=extract_closure_date(text); announcement=extract_announcement_date(text)
    company=infer_company(text,source_title,ticker=ticker); dtype=infer_dividend_type(PAID_CLAUSE_AFTER.sub("",PAID_CLAUSE.sub("",text))) or infer_dividend_type(text)
    _near=set(re.findall(r"(?i)\b(interim|final|special)\s+(?:dividend|distribution)",_LAST_PREFIX))
    if len(_near)==1 and dtype not in ("distribution",): dtype=_near.pop().lower()
    status=infer_status(text)
    confidence="high"
    if dps is None or not qualification or not payment or info.get("conflict"):confidence="review"
    elif doc_type in ("financial_statement","agm"):confidence="source_review"
    elif doc_type=="mixed":confidence="medium"
    event_id=make_event_id(ticker,company,qualification,payment,dps or 0.0,dtype)
    event=DividendEvent(event_id=event_id,ticker=ticker.upper().strip(),company=company,dividend_per_share=round(float(dps or 0.0),8),currency=currency or "NGN",dividend_type=dtype,qualification_date=qualification,payment_date=payment,closure_date=closure,announcement_date=announcement,status=status,source_url=source_url,source_title=source_title,last_verified=datetime.now(timezone.utc).date().isoformat(),confidence=confidence)
    if info.get('conflict'): event.unverified=[f"dividend_per_share: competing amounts {info['conflict']}"]
    if info.get('unit') and dps and abs(info['unit'][0]-float(dps))<1e-9: event.unverified=list(event.unverified)+["dividend_per_share: "+info['unit'][1]]
    if info.get('rest'): event.unverified=[u for u in event.unverified if not u.startswith("dividend_per_share: competing")]+([] if info['rest'][1] else [f"dividend_per_share: worked out as the total less the part the notice says was already paid"])
    if info.get('part'): event.unverified=list(event.unverified)+["dividend_per_share: the notice says part of the amount was already paid, and how much is left is not clear"]
    _said=words_against_figure(_orig,dps)
    if _said: event.unverified=list(event.unverified)+[f"dividend_per_share: '{_said}': the amount in words disagrees with the figure"]
    if info.get('ocr_eight'): event.unverified=list(event.unverified)+[f"dividend_per_share: OCR read '{info['ocr_eight']}'; the leading 8 is taken as the naira sign"]
    if info.get('kobo_suffix'): event.unverified=list(event.unverified)+[f"dividend_per_share: wording '{info['kobo_suffix']}' read as naira, not kobo"]
    # Scans turn the naira sign into an 8, so "80.05kobo" with no naira sign may be N0.05. A part of a kobo behind a leading 8 is held at any size.
    _bare_kobo=any(dps and abs(float(m.group(1))/100-float(dps))<1e-9 for m in re.finditer(r"(?i)(?<![₦N\d.,])(?<![₦N]\s)(8\d{1,2}\.\d+|8\d\.\d+)\s*k(?:obo)?\b",_orig))
    if (currency or "").upper()=="NGN" and dps and (float(dps)<0.10 or _bare_kobo) and abs(float(dps)*100-round(float(dps)*100))>1e-6:
        # "3.50 kobo" is far more often N3.50 whose naira sign the scan lost than three and a half kobo: a hundredfold error either way, so a person checks it.
        event.unverified=list(event.unverified)+[f"dividend_per_share: a fraction of a kobo ({float(dps)*100:g} kobo); the naira sign may be missing"]
    try:
        _q=date.fromisoformat(qualification) if qualification else None; _p=date.fromisoformat(payment) if payment else None
        if _q and _p and _q==_p:
            event.unverified=list(event.unverified)+[f"qualification_date: {qualification} is also the payment date; one of the two was probably misread"]
        if _q and _p and not (-1<=(_p-_q).days<=150):
            event.unverified=list(event.unverified)+[f"qualification_date: {qualification} is {(_p-_q).days} days from the payment date {payment}; one of the two dates is probably misprinted or misread"]
    except Exception: pass
    if (currency or "").upper()=="USD" and not re.search(r"(?i)US\s?\$|\bUSD\b|\bcents?\b|US\s+dollars?|United\s+States\s+dollars?",text):
        # A lone "$" with no other sign of US money is usually a naira sign the scan misread.
        event.unverified=list(event.unverified)+["currency: a lone $ sign and nothing else says US dollars", "dividend_per_share: the currency sign is doubtful"]
    if dps and not info.get('components') and "special" not in (dtype or ""):
        for _sm in COMPONENT.finditer(text):
            if _sm.group(1).lower()!="special" or amount_not_this_dividend(text,_sm.start(3)): continue
            _u=(_sm.group(4) or "").lower(); _v=float(_sm.group(3))/(100.0 if _u.startswith("cent") or _u=="kobo" else 1.0)
            if abs(_v-float(dps))>1e-6:
                event.unverified=list(event.unverified)+[f"dividend_per_share: the notice also states a special dividend ({_sm.group(0).strip()[:60]}) that is not included"]; break
    if event.unverified: event.confidence="review"   # never publishable until independently verified
    return event
