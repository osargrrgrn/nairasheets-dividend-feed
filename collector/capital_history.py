"""What companies' own accounts, annual reports and offer documents say about their shares. Two questions, for every company the exchange has listed:

    1. do audited accounts show the new number of shares after a bonus or reconstruction, and the number of bonus shares issued?
    2. what does the "share capital history" table say about bonuses given before the exchange's notices are online?

    python -m collector.capital_history <shard> <shards>        prints CAPITAL and HISTORY lines; read-only

Scanned pages are not read (counted as SCAN): this is supporting evidence, so a missed page can only leave something unproven, never prove something wrong.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

ANNUAL = re.compile(r"ANNUAL_REPORT|AUDITED|CIRCULAR|PROSPECTUS|MEMORANDUM|FULL_YEAR|YEAR_END|YEAR_ENDED|_FY_|RIGHTS_ISSUE|SCHEME")
NOT_ANNUAL = re.compile(r"UNAUDITED|QUARTER|_Q[1-4]_|HALF|NINE_MONTH|INSIDER|DEALING|NOTICE_OF")
YEAR = re.compile(r"\b((?:19|20)\d\d)\b")
W = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty"
VALUE = {w: i for w, i in zip(W.split("|"), (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 15, 20))}
RATIO = re.compile(rf"(?i)\b(\d{{1,2}}|{W})\s*(?:\(\d+\)\s*)?(?:new\s+)?(?:shares?\s+)?[- ]?for[- ]?\s*(?:every\s+)?(\d{{1,2}}|{W})\b")


def _n(s): return VALUE.get(s.lower()) or int(s)


def history(lines):
    """Rows such as '2010   1,000,000,000   137,500,000   687,500,000   1 for 4 bonus issue'. The year, the ratio and the word bonus must stand on one line, with one year only."""
    out = []
    for l in lines:
        if not re.search(r"(?i)\bbonus|\bscrip\b|capitali[sz]", l) or re.search(r"(?i)\brights?\b", l): continue
        r = RATIO.findall(l); y = sorted(set(YEAR.findall(re.sub(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", " ", l))))
        if len(r) != 1 or len(y) != 1: continue
        a, b = _n(r[0][0]), _n(r[0][1])
        if not a or not b or a > 20: continue
        figures = [int(x.replace(",", "")) for x in re.findall(r"(?<![\d.,])\d{1,3}(?:,\d{3}){2,}(?![\d,])", l)]
        out.append([int(y[0]), a, b, figures[:6], re.sub(r"\s+", " ", l).strip()[:220]])
    return out


def shown(text, seq):
    """Which of the exchange's share counts, and which bonus sizes, are printed in full in these accounts."""
    have = {int(x.replace(",", "")) for x in re.findall(r"(?<![\d.,])\d{1,3}(?:,\d{3}){2,}(?![\d,])", text)}
    near = lambda n: any(k in have for k in (n - 1, n, n + 1))
    return [[b[0], near(b[1]), near(abs(b[1] - a[1]))] for a, b in zip(seq, seq[1:]) if abs(b[1] / a[1] - 1) > 1e-3 and (near(b[1]) or near(abs(b[1] - a[1])))]


def _job(r):
    import requests
    from . import sharepoint_index as sp
    from .share_actions import OFFICIAL, document_issuer, issuer
    name, url, day = r
    try:
        g = requests.get(url, headers=sp.HEADERS, timeout=120); g.raise_for_status()
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(g.content); f.flush()
            t = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=180).stdout.decode("utf-8", "replace")
    except Exception as exc: return name, day, None, repr(exc)[:80], None, None
    if len(t.strip()) < 2000: return name, day, "", "scan", None, None
    who = issuer(document_issuer(name, t))[0]
    counts = json.loads((OFFICIAL / "share_counts.json").read_text(encoding="utf-8"))
    return name, day, who, "", history(t.splitlines()), shown(t, counts.get(who, []))


def main():
    from . import sharepoint_index as sp
    from .doc_text import listing
    shard, shards = int(sys.argv[1]), int(sys.argv[2]); files = {}
    for folder, web in ((sp.FOLDER, ""), (sp.ALT_FOLDER, sp.ALT_WEB)):
        for r in listing("2003-01-01T00:00:00Z", folder, web):
            n = r.get("Name") or ""; k = "_" + re.sub(r"[^A-Z0-9]+", "_", n.upper()) + "_"
            if n.lower().endswith(".pdf") and ANNUAL.search(k) and not NOT_ANNUAL.search(k): files[sp._to_url(r["ServerRelativeUrl"])] = (n, (r.get("TimeCreated") or "")[:10])
    mine = [(n, u, d) for i, (u, (n, d)) in enumerate(sorted(files.items())) if i % shards == shard]
    print(f"SHARD {shard} documents={len(mine)} of {len(files)}", flush=True); scans = failed = 0
    with ProcessPoolExecutor(int(os.environ.get("READERS", "6"))) as ex:
        for name, day, who, note, hist, seen in ex.map(_job, mine, chunksize=2):
            if who is None: failed += 1; print("FAILED", name[:90], note, flush=True); continue
            if note == "scan": scans += 1; continue
            print("CAPITAL", json.dumps([name, day, who, seen]), flush=True)
            if hist: print("HISTORY", json.dumps([name, day, who, hist], ensure_ascii=False), flush=True)
    print(f"SHARDDONE {shard} documents={len(mine)} scans={scans} failed={failed}", flush=True)


if __name__ == "__main__": main()
