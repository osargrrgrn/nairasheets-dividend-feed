"""Every dividend any company notice on the exchange's site speaks of, whatever its year. The daily feed only looks back to last year; this looks at everything.

    python -m collector.historic_dividends <shard> <shards>       read-only; prints JSON lines

    READ    one notice: what the feed's own reader takes from it, and the sentences about the dividend
    TABLE   the dividend history or unclaimed dividend table of an annual report: number, amount, year, day paid

Same documents and same shards as the share-action reader, so its saved text is used again and no page is fetched or scanned twice.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor

# Papers that never announce a dividend. Everything else is read: what a title fails to say has cost whole dividends ("CORPORATE_DISCLOSURE", "..._PLC_CORPORATE_ACTIONS_JULY_2018").
NEVER = re.compile(r"FINANCIAL_STATEMENT|ANNUAL_REPORT|UNAUDITED|_UFS|EARNINGS?_FORECAST|FORECAST|INSIDER|SHARE_DEALING|CLOSED?_PERIOD|NOTICES?_OF_BOARD_MEETING|SHAREHOLDING_PATTERN|FREE_FLOAT|DIRECTORS?_DEALING|APPOINTMENT|RESIGNATION|RETIREMENT|COMMERCIAL_PAPER|VOTING_RIGHTS")
HISTORY = re.compile(r"(?i)unclaimed\s+dividend|dividend\s+(?:payment\s+)?(?:history|record|track)|(?:ten|five|10|5)[- ]year\s+dividend|history\s+of\s+dividend")


SUMMARY = re.compile(r"(?i)(?:five|5|four|4|ten|10)\s*[-–]?\s*years?'?s?\s+(?:group\s+|company\s+)?(?:financial|summary|performance|record|statistic)|financial\s+summary|historical\s+(?:financial\s+)?(?:data|record)")
NONE_PAID = re.compile(r"(?i)[^.]{0,160}\b(?:(?:do|does|did|has|have)\s+not\s+(?:recommend|propose|declare)\w*\s[^.]{0,60}\bdividends?\b|\bno\s+dividends?\s+(?:was|were|has|have|is|are|had)\s[^.]{0,80}(?:recommend|propos|declar|paid|pay))[^.]{0,120}")
MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
LOOK = str.maketrans({"l": "1", "I": "1", "L": "1", "|": "1", "t": "1", "!": "1", "o": "0", "O": "0", "z": "2", "Z": "2", "g": "9", "q": "9", "S": "5", "s": "5", "B": "8"})


def clean_dates(t):
    """What a scan does to the digits of a date: "May L3, 2Ot9" is 13 May 2019. Only a day and a year on either side of a month's name are touched, each must hold a real digit, and the result has
    to be a possible day and a year from 1990 to 2039; anything else stays as it is and is then not read as a date."""
    def day(x): y = x.translate(LOOK); return y if re.search(r"\d", x) and y.isdigit() and 1 <= int(y) <= 31 else x
    def year(x): y = x.translate(LOOK); return y if re.search(r"\d", x) and re.fullmatch(r"(?:199\d|20[0-3]\d)", y) else x
    C = r"[\dlILt|!oOzZgqSsB]"
    t = re.sub(rf"(?i)\b({MONTH})(\s+)({C}{{1,2}})((?:st|nd|rd|th)?\s*,?\s+)({C}{{4}})(?![A-Za-z\d])", lambda m: m[1] + m[2] + day(m[3]) + m[4] + year(m[5]), t)
    return re.sub(rf"(?i)(?<![A-Za-z\d])({C}{{1,2}})((?:st|nd|rd|th)?\s+(?:day\s+of\s+)?)({MONTH})(\s*,?\s+)({C}{{4}})(?![A-Za-z\d])", lambda m: day(m[1]) + m[2] + m[3] + m[4] + year(m[5]), t)


def summaries(pages):
    """The pages of an annual report that give the dividend per share of several years: the heading, the line of years and every line about dividends or amounts per share."""
    out = []
    for p in pages:
        if not SUMMARY.search(p) or not re.search(r"(?i)dividends?", p): continue
        ls = [re.sub(r"\s{2,}", "  ", l).strip()[:200] for l in p.splitlines() if l.strip()]
        if not any(len(set(re.findall(r"\b(?:19|20)\d\d\b", l))) >= 3 for l in ls) or not any(re.search(r"(?i)dividend", l) and re.search(r"\d", l) for l in ls): continue
        out.append([l for i, l in enumerate(ls) if i < 6 or len(set(re.findall(r"\b(?:19|20)\d\d\b", l))) >= 2 or re.search(r"(?i)dividend|per\s+share|kobo|\bDPS\b", l)][:40])
    return out[:4]


PAID = re.compile(r"(?i)\bdividends?\b[^.;]{0,160}?(?:\b\d+(?:\.\d+)?\s*k(?:obo)?\b|(?:[N₦#]|NGN|naira)\s?\d+(?:\.\d+)?)[^;]{0,40}?\bper\s+(?:\w+\s+){0,4}share|\b(?:kobo|k|\d)\s+per\s+(?:\w+\s+){0,4}share[^;]{0,80}?\((?:19|20)\d\d\s*[:;\-–]")
FRONT, BACK = 30, 12


def result_form(pages):
    """The exchange's old results form ends with the corporate action: dividend, closure of register and payment, this year's column next to last year's. Kept line by line, because the columns carry the meaning."""
    for page in pages:
        ls = [re.sub(r"\s{2,}", "  ", l).strip()[:200] for l in page.splitlines() if l.strip()]
        for i, l in enumerate(ls):
            if re.match(r"(?i)(?:proposed\s+|final\s+|interim\s+)?dividends?\b|(?:proposed\s+)?bonus\b|corporate\s+actions?\b", l) and any(re.match(r"(?i)(?:closure|closing|clo\w*\s+date|register|qualification)", x) for x in ls[i:i + 9]) and any(re.search(r"(?i)payment", x) for x in ls[i:i + 14]): return ls[max(0, i - 3):i + 18]
    return []


def trigger():
    try: return open("data/historic_dividends_trigger.txt").read().split("\n")[1:]
    except OSError: return []


def picked_pages(pdf, texts, deep=False):
    """Pages that are pictures, turned into text one at a time. Quick: the directors' report near the front and the five-year summary near the end. Deep: every such page, because the notes to the accounts sit in between.
    Returns (texts, how many picture pages gave nothing)."""
    import pytesseract
    from pdf2image import convert_from_path
    n = len(texts); out = list(texts); empty = 0
    for i in (range(n) if deep else [*range(min(FRONT, n)), *range(max(FRONT, n - BACK), n)]):
        if len(texts[i].strip()) > 200: continue
        for how in (dict(dpi=170), dict(dpi=100, grayscale=True)):      # a page too large for the memory limit is tried once more, smaller
            try: out[i] = pytesseract.image_to_string(convert_from_path(pdf, first_page=i + 1, last_page=i + 1, **how)[0], lang="eng", config="--psm 6 -c preserve_interword_spaces=1") or ""; break
            except TimeoutError: raise
            except Exception: pass
        empty += len(out[i].strip()) < 20
    return out, empty


def unreadable_text(t, pages):
    """A long report whose text layer never says profit, share or dividend has letters that mean nothing (a font without a table): its pictures have to be read instead."""
    return pages > 8 and len(t.strip()) > 2000 and not re.search(r"(?i)profit|share|dividend|director", t)


def other_ways(pdf):
    """A paper the usual tools cannot open: rewritten by two other programs, its pictures taken out as they are, and a second renderer. Returns (page texts, what each way gave)."""
    import glob, shutil
    import pytesseract
    from PIL import Image
    from pdf2image import convert_from_path
    Image.MAX_IMAGE_PIXELS = None; how = {}; best = []
    size = lambda ps: sum(len(p.strip()) for p in ps)
    def read(img):
        try: img = img.convert("L"); img.thumbnail((2400, 2400)); return pytesseract.image_to_string(img, lang="eng", config="--psm 6 -c preserve_interword_spaces=1")
        except Exception: return ""
    with tempfile.TemporaryDirectory() as d:
        def run(name, *cmd):
            if not shutil.which(cmd[0]): how[name] = "not installed"; return False
            r = subprocess.run(cmd, capture_output=True, timeout=400); how[name] = (r.stderr.decode("latin-1").strip()[-160:] or f"exit {r.returncode}"); return True
        run("info", "pdfinfo", pdf); files = [pdf]
        for name, cmd in (("qpdf", ("qpdf", pdf, d + "/q.pdf")), ("gs", ("gs", "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=pdfwrite", "-o", d + "/g.pdf", pdf))):
            if run(name, *cmd) and os.path.exists(cmd[2] if name == "qpdf" else d + "/g.pdf"): files.append(d + ("/q.pdf" if name == "qpdf" else "/g.pdf"))
        for f in files:
            t = subprocess.run(["pdftotext", "-layout", f, "-"], capture_output=True, timeout=180).stdout.decode("utf-8", "replace").split("\f")
            if size(t) > size(best): best = t
        if size(best) >= 300: return best, how
        run("pictures", "pdfimages", "-all", files[-1], d + "/p"); got = sorted(glob.glob(d + "/p*")); how["pictures"] = f"{len(got)} found. {how.get('pictures', '')}"
        for p in got[:120]:
            try: best = best + [read(Image.open(p))]
            except Exception as e: how["picture"] = repr(e)[:80]
        if size(best) >= 300: return best, how
        try:
            import pypdfium2
            doc = pypdfium2.PdfDocument(pdf); how["pdfium"] = f"{len(doc)} pages"; best = [read(doc[i].render(scale=1.6).to_pil()) for i in range(min(len(doc), 120))]
        except Exception as e: how["pdfium"] = repr(e)[:120]
    return best, how


def _notice(r):
    from .evidence_run import _text, around
    from .parse import parse_dividend_pdf
    from .share_actions import document_issuer, issuer
    from .sharepoint_index import _tier
    name, url, day, _ = r
    try:
        t = clean_dates(_text(url))
        if not re.search(r"(?i)dividend|distribution", t): return None
        e = parse_dividend_pdf(t, url, name)
        got = {k: getattr(e, k, "") for k in ("ticker", "dividend_per_share", "currency", "dividend_type", "qualification_date", "payment_date", "closure_date", "announcement_date", "status", "confidence", "unverified")} if e else None
        return "READ", dict(name=name, url=url, filed=day, who=issuer(document_issuer(name, t))[0], tier=_tier(name), read=got, tax=around(t, re.compile(r"(?i)with-?\s*holding\s+tax|\bWHT\b|\bpioneer\b"), 260, 260, 5), said=around(t, re.compile(r"(?i)dividend\s+(?:of|per|for|payment|payable|will|warrant|recommend|declared|-|:)|kobo\s+(?:per|for)|qualification\s+date|payment\s+date|closure\s+of\s+register"), 120, 260, 4))
    except Exception as exc: return "FAILED", dict(name=name, url=url, why=repr(exc)[:100])


def _report(r):
    import requests
    from . import sharepoint_index as sp
    from .share_actions import document_issuer, issuer
    name, url, day = r
    try:
        for wait in (5, 20, None):      # the library sometimes does not answer
            try: g = requests.get(url, headers=sp.HEADERS, timeout=120); g.raise_for_status(); break
            except requests.RequestException:
                if wait is None: raise
                time.sleep(wait)
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(g.content); f.flush(); t = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=180).stdout.decode("utf-8", "replace")
            pages = t.split("\f"); pages = pages[:-1] if len(pages) > 1 and not pages[-1].strip() else pages; scan = len(t.strip()) < 100 * len(pages); deep = "deep" in trigger(); empty = 0
            if unreadable_text(t, len(pages)): scan, pages = True, [""] * len(pages)
            if scan or deep: pages, empty = picked_pages(f.name, pages, deep); t = "\f".join(pages)
        keep = []
        for page in pages:
            if not HISTORY.search(page): continue
            ls = [re.sub(r"\s{2,}", "  ", l).strip()[:180] for l in page.splitlines() if l.strip()]
            if sum(bool(re.search(r"\b(?:19|20)\d\d\b", l) and re.search(r"\d\.\d|\bkobo|\d\s*k\b", l)) for l in ls) >= 3: keep.append(ls[:80])
        from .evidence_run import around
        flat = re.sub(r"\s+", " ", t); rows = summaries(pages); none = [re.sub(r"\s+", " ", m[0]).strip()[:320] for m in NONE_PAID.finditer(flat)][:4]
        if len(t.strip()) < 300:
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f: f.write(g.content); f.flush(); pages, how = other_ways(f.name)
            t = "\f".join(pages); flat = re.sub(r"\s+", " ", t); rows = summaries(pages); none = [re.sub(r"\s+", " ", m[0]).strip()[:320] for m in NONE_PAID.finditer(flat)][:4]; scan = True
            if len(t.strip()) < 300: return "FAILED", dict(name=name, url=url, why="no text by any way", bytes=len(g.content), starts=g.content[:24].decode("latin-1"), tried=how)
        return "BOOK", dict(name=name, url=url, filed=day, who=issuer(document_issuer(name, t))[0], pages=keep[:3], summary=rows, none=none, paid=around(flat, PAID, 120, 160, 14 if deep else 5), deep=deep, empty=empty, scan=scan, sheets=len(pages), tax=around(flat, re.compile(r"(?i)(?:with-?\s*holding\s+tax|\bWHT\b)"), 330, 160, 40), form=result_form(pages), head=[l.strip()[:120] for l in t.splitlines() if l.strip()][:8])
    except Exception as exc: return "FAILED", dict(name=name, url=url, why=repr(exc)[:100])


LIMIT_MB, LIMIT_S = 3000, 900


def guard(mb=LIMIT_MB):
    """One paper may not take the machine down: memory and file size are capped for the reader and for every program it starts."""
    import resource
    for what, n in ((resource.RLIMIT_AS, mb << 20), (resource.RLIMIT_FSIZE, 1 << 30)):
        hard = resource.getrlimit(what)[1]; n = n if hard == resource.RLIM_INFINITY else min(n, hard); resource.setrlimit(what, (n, hard))


def bounded(job, r, seconds=LIMIT_S):
    """The job's result, or a FAILED line that names the paper. Nothing is lost without a trace."""
    import signal
    def late(*_): raise TimeoutError(f"more than {seconds} seconds")
    signal.signal(signal.SIGALRM, late); signal.alarm(seconds)
    try: return job(r)
    except BaseException as exc: return "FAILED", dict(name=r[0], url=r[1], why=repr(exc)[:100])
    finally: signal.alarm(0)


def _notice_b(r): return bounded(_notice, r)
def _report_b(r): return bounded(_report, r, 2400 if "deep" in trigger() else LIMIT_S)


def wanted(shard):
    """Later lines of the trigger file may name the shards to read again; without any, all are read."""
    try: only = [int(x) for l in open("data/historic_dividends_trigger.txt").read().split("\n")[1:] if l.startswith("only ") for x in l[5:].split()]
    except OSError: only = []
    return not only or shard in only


def books_only():
    """A line "books" in the trigger file reads the annual reports alone; the notices were read before."""
    try: return "books" in open("data/historic_dividends_trigger.txt").read().split("\n")[1:]
    except OSError: return False


def filed_before():
    """A line "before 2019-01-01" in the trigger file leaves out the annual reports filed from that day on."""
    try: return next((l[7:].strip() for l in open("data/historic_dividends_trigger.txt").read().split("\n")[1:] if l.startswith("before ")), "9")
    except OSError: return "9"


def other_notices(known):
    """Every filing whose title does not rule it out and which the share-action reader does not already cover."""
    from . import sharepoint_index as sp
    from .doc_text import listing
    out = {}
    for r in listing("2003-01-01T00:00:00Z"):
        n = r.get("Name") or ""; u = sp._to_url(r["ServerRelativeUrl"])
        if n.lower().endswith(".pdf") and u not in known and not NEVER.search(re.sub(r"[^A-Z0-9]+", "_", n.upper())): out[u] = (n, u, (r.get("TimeCreated") or "")[:10], False)
    return [out[u] for u in sorted(out)]


def main():
    from . import sharepoint_index as sp
    from .capital_history import ANNUAL, NOT_ANNUAL
    from .doc_text import listing
    from .share_action_docs import candidates
    shard, shards = int(sys.argv[1]), int(sys.argv[2])
    if not wanted(shard): print("SHARDSKIPPED", shard); return
    every = candidates()
    mine = [c for i, c in enumerate(every) if i % shards == shard and not c[3]]
    more = other_notices({c[1] for c in every}); mine += [c for i, c in enumerate(more) if i % shards == shard]; print("NOTICES", len(every), "and", len(more), "others", flush=True)
    books = []
    for folder, web in ((sp.FOLDER, ""), (sp.ALT_FOLDER, sp.ALT_WEB)):
        for r in listing("2003-01-01T00:00:00Z", folder, web):
            n = r.get("Name") or ""; k = "_" + re.sub(r"[^A-Z0-9]+", "_", n.upper()) + "_"
            if n.lower().endswith(".pdf") and ANNUAL.search(k) and not NOT_ANNUAL.search(k): books.append((n, sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10]))
    books = [b for i, b in enumerate(sorted(set(books), key=lambda b: b[1])) if i % shards == shard]
    books = [b for b in books if (b[2] or "0") < filed_before()]
    named = [l[6:].strip() for l in trigger() if l.startswith("paper ")]
    if named: books = [b for b in books if any(n in b[0] for n in named)]
    print("JOBS", shard, len(mine), len(books), flush=True)
    if books_only(): mine = []
    with ProcessPoolExecutor(int(os.environ.get("READERS", "4")), initializer=guard) as ex:
        for job, work in ((_notice_b, mine), (_report_b, books)):
            for r in ex.map(job, work, chunksize=2):
                if r: print(r[0], json.dumps(r[1], ensure_ascii=False), flush=True)
    print("SHARDDONE", shard, flush=True)


if __name__ == "__main__": main()
