"""What kind of change was it when one symbol left the exchange's list and another came in with the same number of shares?

A matching share count is only a lead: a merger or an unrelated listing can match by chance, and a scheme can swap shares at another ratio. Each change therefore needs an
official paper that names it, and is put in one class:

    NAME_CHANGE        the exchange says the company's name was changed. Same company, same shares
    SYMBOL_CHANGE      the exchange says only the trading symbol was changed. Same company, same shares
    HOLDING_COMPANY    a scheme gave shareholders shares in a new parent for their old ones. A different company; the ratio must be stated or follow from the numbers printed
    NOT_PROVEN         nothing official found. Never put in the app

    python -m collector.identity_evidence <evidence log> <symbol_changes.json> <official_names.json> <out.json>
"""
import json
import re
import sys
from pathlib import Path

NAME = re.compile(r"(?i)change\s+of\s+name|name\s+of\s+[^.]{3,80}?\s+(?:has\s+been|was)\s+changed|name\s+change")
SYMBOL = re.compile(r"(?i)(?:change\s+of\s+trading\s+symbol|trading\s+symbol\s+(?:of\s+[^.]{3,90}?\s+)?(?:has\s+)?(?:also\s+)?(?:has\s+)?(?:been\s+|was\s+)?(?:also\s+)?changed|symbol\s+was\s+changed)")
SWAP = re.compile(r"(?i)transferred\s+to\s+(.{3,90}?)\s*(?:\([^)]{0,40}\)\s*)?in\s+exchange\s+for\s+the\s+allotment\s+of\s+([\d,]{9,})")
SWITCH = re.compile(r"(?i)entire\s+([\d,]{9,})\s+issued\s+shares\s+of\s+[^.]{3,60}?delisted[^.]{0,220}?(?:issued\s+share\s+capital\s+of\s+)([\d,]{9,})")
NUMBER = re.compile(r"\d{1,3}(?:,\d{3}){2,}")
COMMON = {"PLC", "NIGERIA", "NIGERIAN", "BANK", "COMPANY", "HOLDINGS", "HOLDING", "GROUP", "INSURANCE", "ASSURANCE", "LIMITED", "TRUST", "FUND", "THE", "AND", "OF", "MORTGAGE", "FINANCIAL", "OIL", "CORPORATION", "INVESTMENT", "REAL", "ESTATE", "CAPITAL", "INTERNATIONAL"}


def words(names): return {w for n in names for w in re.findall(r"[A-Z]{3,}", n.upper())} - COMMON


def speaks_of(passage, symbols, name_words):
    p = passage.upper(); return any(" " in w and w in p for w in name_words) or any(re.search(rf"\b{re.escape(s)}\b", p) for s in symbols) or any(re.search(rf"\b{w}\b", p) for w in name_words if " " not in w)


def plain(n): return re.sub(r"\b(?:PLC|LIMITED|LTD)\b|[^A-Z0-9 ]", "", n.upper()).split()


def classify(change, papers, old_words, new_words, old_names=()):
    """(class, ratio, papers that say so). `papers` are (document, url, filed, [passages])."""
    named, symbol, swap = [], [], []
    from datetime import date
    for doc, url, filed, said in papers:
        if not -500 <= (date.fromisoformat(filed) - date.fromisoformat(change["day"])).days <= 45: continue      # a later change of name is another change
        for p in said:
            for pat, bag in ((NAME, named), (SYMBOL, symbol)):
                for m in pat.finditer(p):
                    s = p[max(0, m.start() - 160):m.end() + 420]
                    if speaks_of(s, [change["new"]], new_words) and speaks_of(s, [change["old"]], old_words) and re.search(r"(?i)implement|has\s+(?:also\s+)?been\s+changed|was\s+(?:also\s+)?changed|were\s+implemented|changed\s+from|has\s+(?:also\s+)?changed|notif|public\s+notice", s): bag.append(dict(document=doc, url=url, filed=filed, words=re.sub(r"\s+", " ", s).strip()[:360])); break
            m = SWAP.search(p) or SWITCH.search(p)
            if m and speaks_of(p, [change["new"]], new_words):
                got = [int(x.replace(",", "")) for x in NUMBER.findall(p[max(0, m.start() - 260):m.end() + 40])]; n = int(m[2].replace(",", ""))
                swap.append(dict(document=doc, url=url, filed=filed, words=re.sub(r"\s+", " ", p[max(0, m.start() - 200):m.end() + 160]).strip()[:420], equal=any(abs(g - n) <= max(2, n * 1e-9) for g in got[:-1]) or SWITCH.search(p) is not None and m[1] == m[2]))
    if swap:
        same = any(s["equal"] for s in swap); return "HOLDING_COMPANY", ([1, 1] if same else None), swap[:3]
    if named: return "NAME_CHANGE", [1, 1], named[:3]
    if symbol: return "SYMBOL_CHANGE", [1, 1], symbol[:3]
    # the exchange's own list printed the very same company name under both symbols, with the same number of shares
    if change["sameShares"] and any(plain(n) == plain(change["name"]) for n in old_names): return "SYMBOL_CHANGE", [1, 1], [dict(document="NGX daily official lists", url="", filed=change["day"], words=f"{change['name']} printed under {change['old']} until {change['lastDay']} and under {change['new']} from {change['day']}")]
    return "NOT_PROVEN", None, []


def main():
    log, changes, names, out = sys.argv[1:5]; changes = json.loads(Path(changes).read_text(encoding="utf-8")); names = json.loads(Path(names).read_text(encoding="utf-8")); every = {}
    for f in log.split(","):
        for l in Path(f).read_text(encoding="utf-8", errors="replace").splitlines():
            if l.startswith("EV ") and '"kind": "IDENTITY"' in l:
                try: r = json.loads(l[3:])
                except ValueError: continue
                every.setdefault((r["about"], r["who"]), {})[r["url"]] = (r["name"], r["url"], r["filed"], r["said"])
    printed = {}
    if len(sys.argv) > 5:
        from .official_record import read
        printed = {s: sorted({v[1] for _, v in seq if v[1]}) for s, seq in read(sys.argv[5])[0].items()}
    done = []
    for c in changes:
        home = next((v for v in names.values() if c["old"] in v["symbols"]), {"names": []}); full = " ".join(re.sub(r"\bPLC\b\.?", "", c["name"].upper()).split()); new_words = words([c["name"]]) | ({full} if " " in full else set()); old_words = words(home["names"]) | new_words
        cls, ratio, papers = classify(c, sorted(every.get((c["old"], c["new"]), {}).values(), key=lambda p: (p[2], p[1])), old_words, new_words, printed.get(c["old"], []))
        done.append({**c, "class": cls, "ratio": ratio, "papers": papers}); print(c["old"], "->", c["new"], c["day"], cls, ratio, "| same count" if c["sameShares"] else "| count differs", "|", papers[0]["document"][:60] if papers else "")
    Path(out).write_text(json.dumps(done, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__": main()
