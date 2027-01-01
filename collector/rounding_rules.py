"""What official papers say about parts of a share, kept as evidence in its own right.

A rule used to be kept only when it stood in the same paper as the ratio, and only while that paper was in the reader's list. A rule in an explanatory note, an EGM
notice or a scheme document outside the exchange's library was lost. Here each statement is stored with its source, and joined to the event it is about afterwards.

    python -m collector.rounding_rules <evidence log> <share_actions_draft.json> <out folder>
"""
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

D = date.fromisoformat
UP = r"round(?:ed|ing)?\s*-?\s*(?:th\s?at\s+fraction\s+|the\s+fractions?\s+)?-?\s*up(?:wards?)?\b"
DOWN = r"round(?:ed|ing)?\s*-?\s*(?:th\s?at\s+fraction\s+|the\s+fractions?\s+)?-?\s*down(?:wards?)?\b|fraction\w*[^.]{0,60}\b(?:shall|will|to)\s+be\s+(?:disregarded|ignored)|cancellation\s+of\s+the\s+(?:remaining\s+)?[\d,\s]*(?:unissued\s+)?(?:residual\s+)?fractional"
CASH = r"fraction\w*[^.]{0,120}(?:in\s+cash|cash\s+(?:equivalent|payment))|(?:aggregated|consolidated)\s+and\s+sold|proceeds\s+(?:distributed|shared)"
NEAR = r"round\w*\s+to\s+the\s+nearest"
OPEN = r"(?:deal|settle)\w*\s+with[^.]{0,40}fraction\w*|fraction\w*[^.]{0,160}(?:deem\w*\s+fit|terms\s+to\s+be\s+contained)|rounding\s+adjustments?\s+to\s+fraction"
SPLIT, BONUS = r"consolidat\w+|re-?construct\w*|retention\s+shares|capital\s+reduction", r"bonus|scrip"


def classify(passage):
    """[(kind, rule, words)] for each statement about parts of a share. kind is BONUS or SPLIT by the subject nearest before the statement; rule is ROUND_UP, ROUND_DOWN, NEAREST, CASH,
    CHOICE (the paper offers more than one way) or LEFT_TO_DIRECTORS."""
    out = []
    for m in re.finditer(r"(?i)(?<![a-z])fractions?\b|(?<![a-z])fractional\b", passage):
        a = max(passage.rfind(". ", 0, m.start()), m.start() - 240); near = passage[max(0, a):m.end() + 260]; stop = re.search(r"\.\s+(?=[A-Z\d(“\"])", near[m.end() - max(0, a):]); near = near[:m.end() - max(0, a) + stop.start()] if stop else near
        if not re.search(r"(?i)share|holding|entitle", near): continue
        rules = [r for r, p in (("ROUND_UP", UP), ("ROUND_DOWN", DOWN), ("CASH", CASH)) if re.search("(?i)" + p, near)]
        rule = "CHOICE" if len(rules) > 1 and "/" in near else rules[0] if rules else "NEAREST" if re.search("(?i)" + NEAR, near) else "LEFT_TO_DIRECTORS" if re.search("(?i)" + OPEN, near) else ""
        if not rule: continue
        before = passage[max(0, m.start() - 900):m.end() + 40]; last = lambda p: max((x.start() for x in re.finditer("(?i)" + p, before)), default=-1)
        s, b = last(SPLIT), last(BONUS); kind = "SPLIT" if s > b else "BONUS" if b > s else ""
        if (kind, rule) not in [(k, r) for k, r, _ in out]: out.append((kind, rule, re.sub(r"\s+", " ", near).strip(" .")[:320]))
    for k in {k for k, r, _ in out if r == "CHOICE"}: out = [o for o in out if o[0] != k or o[1] == "CHOICE"]      # one of several ways is not a rule
    return out


def gather(rows):
    """One record per paper, company, kind and rule."""
    got = {}
    for r in rows:
        for p in r["said"]:
            for kind, rule, words in classify(p):
                got.setdefault((r["who"], r["url"], kind, rule), dict(company=r["who"], kind=kind, rule=rule, words=words, document=r["name"], url=r["url"], filed=r["filed"], found=r.get("found", "exchange_library")))
    return sorted(got.values(), key=lambda x: (x["company"], x["filed"], x["url"], x["kind"], x["rule"]))


def settle(action, rules, others, every=()):
    """(rule, papers, reason). Papers filed from 500 days before the event to 250 after it, of its own kind, and not nearer to another event of that kind."""
    day = D(action["effectiveDate"] or action["qualificationDate"] or action["exDate"])
    def mine(x):
        if x["company"] != action["issuer"] or x["kind"] not in (action["kind"], "") or not x["filed"]: return False
        if not x["kind"] and (sum(-60 <= (o - D(x["filed"])).days <= 250 for o in every) != 1 or not -60 <= (day - D(x["filed"])).days <= 250): return False      # the paper does not say which: only when one event can be meant
        gap = (D(x["filed"]) - day).days
        if not -500 <= gap <= 250: return False
        rival = [abs((D(x["filed"]) - o).days) for o in others if o != day and (D(x["filed"]) - o).days <= 60]
        return not rival or abs(gap) <= min(rival)
    use = [x for x in rules if mine(x)]; firm = [x for x in use if x["rule"] not in ("LEFT_TO_DIRECTORS", "CHOICE")]
    said = {x["rule"] for x in firm}
    if len(said) == 1: return firm[0]["rule"], firm, ""
    if len(said) > 1: return "", firm, "official papers disagree: " + ", ".join(sorted(said))
    if any(x["rule"] == "CHOICE" for x in use): return "", use, "the approved terms allow more than one way"
    if use: return "", use, "left to the directors; no paper found that says what they decided"
    return "", [], "no paper found that states a rule"


def apply(actions, rules):
    """Every rule in the register reaches the event it is about. Returns the rules that reached none, so a lost rule is seen at once."""
    days, both, used = defaultdict(list), defaultdict(list), set()
    for a in actions:
        a.setdefault("fractions", ""); a.setdefault("fractionReason", ""); a.setdefault("fractionSources", [])
        if a.get("stage", "CONFIRMED") not in ("CONFIRMED", "ESTIMATED"): continue
        d = a["effectiveDate"] or a["qualificationDate"] or a["exDate"]
        if d: days[(a["issuer"], a["kind"])].append(D(d)); both[a["issuer"]].append(D(d))
    for a in actions:
        if not (a["effectiveDate"] or a["qualificationDate"] or a["exDate"]): continue
        rule, papers, why = settle(a, rules, days[(a["issuer"], a["kind"])], both[a["issuer"]])
        if a.get("fractions") and rule and a["fractions"] != rule: rule, why = "", f"official papers disagree: {a['fractions']}, {rule}"
        a["fractions"] = rule or (a.get("fractions", "") if not papers else ""); a["fractionReason"] = "" if a["fractions"] else why
        a["fractionSources"] = [dict(document=x["document"], url=x["url"], words=x["words"]) for x in papers[:4]]; used |= {(x["company"], x["url"], x["kind"], x["rule"]) for x in papers}
    return actions, [x for x in rules if (x["company"], x["url"], x["kind"], x["rule"]) not in used and x["rule"] != "LEFT_TO_DIRECTORS"]


def rows(log):
    for l in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
        if l.startswith("EV "):
            try: r = json.loads(l[3:])
            except ValueError: continue
            if r.get("kind") in ("RULE", "OUTSIDE", "OFFER") and r["who"]: yield {**r, "found": "company_or_adviser_site" if r["kind"] == "OUTSIDE" else "exchange_library"}


def main():
    out = Path(sys.argv[3]); keep = out / "rounding_rules.json"; new = [r for f in sys.argv[1].split(",") for r in gather(rows(f))]
    old = json.loads(keep.read_text(encoding="utf-8")) if keep.exists() else []        # a rule once found is kept, even when a later run does not meet the paper again
    seen = {(x["company"], x["url"], x["kind"], x["rule"]) for x in new}; every = sorted(new + [x for x in old if (x["company"], x["url"], x["kind"], x["rule"]) not in seen], key=lambda x: (x["company"], x["filed"], x["url"], x["kind"], x["rule"]))
    keep.write_text("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in every) + "\n]\n", encoding="utf-8")
    d = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")); acts, lost = apply(d["actions"], every); Path(sys.argv[2]).write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("rules kept", len(every), "events with a rule", sum(bool(a["fractions"]) for a in acts), "rules that reached no event", len(lost), [(x["company"], x["kind"], x["rule"], x["filed"]) for x in lost])
    for a in acts:
        if a["stage"] in ("CONFIRMED", "ESTIMATED") and a["kind"] == "SPLIT" or a["fractions"]: print(a["issuer"], a["kind"], a["ratio"], a["effectiveDate"] or a["qualificationDate"] or a["exDate"], a["fractions"] or "-", a["fractionReason"], [s["document"][:40] for s in a["fractionSources"][:2]])


if __name__ == "__main__": main()
