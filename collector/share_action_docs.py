"""Step 1 of the share-action collector: find every official document that may speak about bonus issues, splits or share reconstructions, for every issuer
and every year NGX still publishes, and keep the passages that do. Read-only: it prints, and never writes to the feed.

    python -m collector.share_action_docs <shard> <shards>
"""
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor

WEEKLY = "/market_data-site/other-market-information-site/Week Market Report"
# Titles that can carry a share action. Broad on purpose: the passage filter below decides, not the title.
TITLES = re.compile(r"BONUS|RECONSTRUCT|SHARE_?_SPLIT|STOCK_SPLIT|SUB.?DIVISION|CONSOLIDATION_OF|SCRIP|LISTING_OF|SUPPLEMENTARY|CANCEL|WITHDRAW|RESCI|RESOLUTION|ANNUAL_GENERAL|[_-]AGM|GENERAL_MEETING|DIVIDEND|CORPORATE_ACTION_|CORPORATE_ACTIONS?_ANN|DECLARATION|SCHEME|ALLOT|CREDITED|CREDITING|CAPITALI[SZ]|SHARE_CAPITAL|NOTIFICATION|PROPOSED|PRESS_RELEASE|PUBLIC_NOTICE|EXPLANATORY|OUTCOME|BOARD_MEETING|DECISION")
TALKS = re.compile(r"(?i)bonus|re-?construct\w*|\bshare\s+split|stock\s+split|sub-?divi(?:de|sion)|scrip|fractional\s+(?:shares?|entitle\w*)|consolidat\w+\s+(?:of\s+)?(?:every|the\s+(?:issued|existing|ordinary)?\s*shares|ordinary\s+shares|and\s+divi)"
                   r"|(?:one|two|three|four|five|1|2|3|4|5)\s*(?:\(\s*\w+\s*\)\s*)?(?:new|additional|fully\s+paid|ordinary)[^.]{0,60}?for\s+(?:every|each)")
NOTHING = re.compile(r"(?i)^bonus\W{0,8}(?:nil|none|n\s*/?\s*a\b|not\s+applicable|no\b|-)")
# "Notification of share dealing by insiders": a director bought or sold. Never a corporate action.
INSIDER = re.compile(r"(?i)insider|share[_\s]*dealing|dealings?\s+in\s+(?:the\s+)?(?:issuer|shares)|persons?\s+discharging\s+managerial")
WEEK = re.compile(r"(?i)price\s+adjust\w*|adjusted\s+price|mark(?:ed)?\s+down|ex-?\s?div|bonus|re-?construct\w*|share\s+split|scrip")


def passages(text, pattern, before=260, after=520, limit=9000):
    """The parts of a document that match, joined where they overlap."""
    spans = []
    for m in pattern.finditer(text):
        if NOTHING.match(text[m.start():m.start() + 40]): continue
        a, b = max(0, m.start() - before), min(len(text), m.end() + after)
        if spans and a <= spans[-1][1]: spans[-1][1] = max(b, spans[-1][1])
        else: spans.append([a, b])
    out, n = [], 0
    for a, b in spans:
        if n > limit: break
        out.append(text[a:b]); n += b - a
    return out


def _job(r):
    from . import sharepoint_index as sp
    from .pdf_extract import download_pdf_text
    name, url, day, weekly = r
    try:
        t = re.sub(r"\s+", " ", download_pdf_text(url) or "")
    except Exception as exc:
        return name, url, day, weekly, None, repr(exc)[:80]
    found = passages(t, WEEK if weekly else TALKS)
    from .share_actions import read_document
    rows = []
    # a bulletin is read passage by passage, so two companies are never read together; a company's own filing is read whole
    for part in (found if weekly else [t] if found else []): rows += read_document(name, url, day, weekly, part)
    from .share_actions import document_issuer, issuer
    who = "" if weekly else (lambda x: issuer(x)[0] or x)(document_issuer(name, t))
    form = "" if weekly else "insider" if INSIDER.search(name) or INSIDER.search(t[:1500]) else ""
    return name, url, day, weekly, found, dict(chars=len(t), head=t[:160], rows=rows, who=who[:80], form=form)


def candidates():
    from . import sharepoint_index as sp
    from .doc_text import listing
    out = []
    for r in listing("2003-01-01T00:00:00Z"):
        n = r.get("Name") or ""
        if n.lower().endswith(".pdf") and TITLES.search(re.sub(r"[ .-]+", "_", n.upper())): out.append((n, sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10], False))
    # The exchange's second library: its own bulletins, and notices some companies file only there. Titles there follow no pattern, so every document is read.
    # Leaving it out hid a whole company notice (ratio and qualification date) that was public all along.
    for folder, web in ((sp.ALT_FOLDER, sp.ALT_WEB), ("/CompanyAnnouncements", "")):
        for r in listing("2003-01-01T00:00:00Z", folder, web):
            n = r.get("Name") or ""
            if n.lower().endswith(".pdf"): out.append((n, sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10], False))
    for r in listing("2003-01-01T00:00:00Z", WEEKLY, WEEKLY.rsplit("/", 1)[0]):
        n = r.get("Name") or ""
        if n.lower().endswith(".pdf"): out.append((n, sp._to_url(r["ServerRelativeUrl"]), (r.get("TimeCreated") or "")[:10], True))
    return sorted(out, key=lambda x: x[1])


def main():
    shard, shards = int(sys.argv[1]), int(sys.argv[2])
    mine = [c for i, c in enumerate(candidates()) if i % shards == shard]
    print(f"SHARD {shard}/{shards} documents={len(mine)}", flush=True)
    empty = failed = kept = 0
    with ProcessPoolExecutor(int(os.environ.get("READERS", "4"))) as ex:
        for name, url, day, weekly, found, info in ex.map(_job, mine, chunksize=2):
            if found is None: failed += 1; print("FAILED", name[:100], info, flush=True); continue
            if info["chars"] < 80: empty += 1; print("EMPTY", json.dumps([name, day, url]), flush=True); continue
            print("DOC", json.dumps([name, day, weekly, bool(found), info["who"], info["form"]]), flush=True)
            for r in info["rows"]: print("READING", json.dumps(r, ensure_ascii=False), flush=True)
            if found:
                kept += 1; print("PASSAGE", json.dumps({"name": name, "url": url, "filed": day, "weekly": weekly, "head": info["head"], "text": found}, ensure_ascii=False), flush=True)
    print(f"SHARDDONE {shard} documents={len(mine)} kept={kept} empty={empty} failed={failed}", flush=True)


if __name__ == "__main__":
    main()
