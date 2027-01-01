"""Read-only: what do the documents we already have say about bonus issues, splits and share reconstructions?

It writes nothing and feeds nothing. It prints every document that states a bonus or a change in the number of shares, so the historical coverage of
corporate actions can be judged. The dividend template has a "Proposed Bonus" box, so most of these documents were read before for their dividend only.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NIL = re.compile(r"(?i)^\W*(?:nil|none|n\s*/\s*a|not\s+applica\w*|no\s+bonus|-|closure|qualification|the\s+register)")
BOX = re.compile(r"(?i)proposed\s+bonus\s*:?\s*(.{0,260})")
RATIO = re.compile(r"(?i)\b(?:(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s*(?:\(\s*\w+\s*\)\s*)?)(?:new\s+|bonus\s+|additional\s+|ordinary\s+|fully\s+paid\s+)*(?:shares?|units?)?\s*(?:of\s+\S+\s+(?:kobo|naira|k)?\s*(?:each\s+)?)?"
                   r"for\s+(?:every|each|everyone)\s*(?:\(?\s*)?(\d+|one|two|three|four|five|six|seven|eight|nine|ten)?\b")
OTHER = re.compile(r"(?i)bonus\s+(?:issue|shares?)|share\s+(?:reconstruction|consolidation|split)|reverse\s+(?:stock\s+|share\s+)?split|sub-?divi(?:de|sion)|consolidat\w+\s+(?:of\s+)?(?:every|the\s+(?:issued\s+)?(?:ordinary\s+)?shares)|capitali[sz]\w+[^.]{0,120}(?:shares|distribut)|scrip\s+dividend")


def main():
    from .pdf_extract import compact, download_pdf_text
    from .tickers import resolve_ticker
    from .parse import extract_qualification_date, normalize_ngx_dividend_text
    d = ROOT / ".pdf_text_cache" / "_frozen" / "manifest.json"
    items = json.loads(d.read_text()) if d.exists() else json.loads((ROOT / "disclosure_archive.json").read_text())
    boxes = other = 0
    for a in sorted(items, key=lambda x: x["url"]):
        try:
            t = re.sub(r"\s+", " ", compact(download_pdf_text(a["url"]) or ""))
        except Exception:
            continue
        name = a["url"].split("/")[-1]
        tk = resolve_ticker("", a.get("title", "")) or a.get("ticker") or "?"
        m = BOX.search(t)
        if m and not NIL.search(m.group(1)) and re.search(r"(?i)share|unit|for\s+every|\d", m.group(1)[:140]):
            boxes += 1
            q = extract_qualification_date(normalize_ngx_dividend_text(t))
            print("BONUSBOX", tk, "Q", q or "-", name[:70], "||", m.group(1)[:230], flush=True)
            continue
        hits = list(OTHER.finditer(t))
        if hits and re.search(r"(?i)resolution|bonus|reconstruct|split|scrip|corporate_action", name):
            other += 1
            h = hits[0]
            print("ACTIONTEXT", tk, name[:80], "||", t[max(0, h.start() - 160): h.end() + 260], flush=True)
    print(f"ACTIONSCAN documents={len(items)} bonus_boxes={boxes} other_mentions={other}")


if __name__ == "__main__":
    main()
