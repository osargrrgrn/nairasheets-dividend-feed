"""Is tax taken off a dividend? Only what the company's own paper says. Draft: the live feed does not read this.

Nigeria's 10% withholding tax on dividends has been the ordinary rate since before 2000. Dividends paid out of the profits of a tax holiday ("pioneer" profits) are free of it, and the notices say so.
    exempt      the paper says no withholding tax is taken
    pioneer     paid from pioneer profits, and nothing is said about the tax
    mixed       part of the amount comes from pioneer profits, the rest does not
    taxed       the paper says the tax is taken
    unsaid      the paper is silent: the ordinary rate applies, and nobody has confirmed it"""
import re

TAX = r"(?:with-?\s*holding\s+tax(?:es)?|\bWHT\b)"
FREE = re.compile(rf"(?i)\bnot\s+(?:be\s+)?(?:subject(?:ed)?|liable)\s+to\s+(?:(?!subject)\w+\s+){{0,5}}{TAX}|(?:exempt(?:ed)?|free)\s+(?:from|of)\s+(?:\w+\s+){{0,3}}{TAX}|{TAX}\s+(?:is|will|shall|does)\s+not\s+(?:be\s+)?(?:appl|deduct|charg|taken)|\bno\s+{TAX}")
TAKEN = re.compile(rf"(?i)(?<!not )(?<!not be )\b(?:subject(?:ed)?|liable)\s+to\s+(?:\w+\s+|,\s*){{0,8}}{TAX}|\b(?:less|net\s+of|after)\s+(?:\w+\s+){{0,4}}{TAX}|{TAX}\s+(?:will|would|shall|is\s+to)\s+be\s+(?:deducted|taken|withheld|applied)")
PIONEER = re.compile(r"(?i)\bpioneer\W{0,3}\s*(?:profits?|reserves?|earnings?|status\s+profits?|income)")
PART = re.compile(r"(?i)\b(?:composed|made\s+up|comprising|consisting)\b[^.]{0,160}\bpioneer|(?:\d\s*k(?:obo)?|\d)\s+(?:is\s+|will\s+be\s+)?(?:from|out\s+of|arising\s+from)\s+(?:the\s+)?(?:\w+\s+){0,4}pioneer[^.]{0,120}\band\b[^.]{0,80}\bfrom\b")
MENDED = re.compile(r"(?i)\bcorrection\s+is\s+that\b|\bshould\s+(?:now\s+)?read\b|\bnow\s+(?:wish(?:es)?\s+to\s+)?(?:advise|clarif\w+)\b")


def basis(text):
    """What one paper says. In a correction only the words after "the correction is that" count: before them the paper repeats what was wrong."""
    t = re.sub(r"\s+", " ", " ".join(text) if isinstance(text, (list, tuple)) else text or "")
    m = None
    for m in MENDED.finditer(t): pass
    if m: t = t[m.end():]
    part, free, taken, pioneer = PART.search(t), FREE.search(t), TAKEN.search(t), PIONEER.search(t)
    if part and not free: return "taxed" if taken and re.search(r"(?i)will\s+be\s+subject|appropriate\s+rate", taken[0] + t[taken.end():taken.end() + 30]) else "mixed"
    if free and taken: return "mixed"
    return "exempt" if free else "taxed" if taken else "pioneer" if pioneer else "unsaid"


def is_correction(text): return bool(MENDED.search(re.sub(r"\s+", " ", " ".join(text) if isinstance(text, (list, tuple)) else text or "")))


def settle(papers):
    """(basis, note) of one dividend from its papers, [(day filed, basis, corrects)]. A paper that is silent decides nothing. A later correction replaces what came before it.
    "exempt" next to "pioneer" is one story; "exempt" next to "taxed" is not, and stays open."""
    said = sorted((p for p in papers if p[1] != "unsaid"), key=lambda p: p[0] or "")
    for i in range(len(said) - 1, -1, -1):
        if said[i][2]: said = said[i:]; break
    kinds = {k for _, k, _ in said}
    if not kinds: return "unsaid", ""
    if kinds == {"exempt", "pioneer"}: return "exempt", ""
    if len(kinds) == 1: return kinds.pop(), ""
    return "open", "the papers disagree on the tax: " + ", ".join(sorted(kinds))


YEAR_TOTAL = re.compile(rf"(?i)\btotal\s+(?:\w+\s+){{0,3}}dividends?\s+(?:\w+\s+){{0,2}}(?:for|of|in\s+respect\s+of)\s+the\s+(?:financial\s+)?year\b")
FINAL_ONE = re.compile(r"(?i)\b(?:additional|final|proposed)\s+(?:\w+\s+)?dividends?\b")
def year_free(snips, filed_year, about=None):
    """Financial years for which an annual report says that its TOTAL dividend of the year carries no withholding tax. A sentence about one dividend (an "additional" or final one) settles nothing for the
    others, and this is only ever used for a dividend whose own notice says "pioneer profits" and no more: a notice that says tax is taken always stands."""
    out = []
    for s in snips:
        t = re.sub(r"\s+", " ", s); m = (about or YEAR_TOTAL).search(t)
        if not m: continue
        rest = re.split(r"(?<=[a-z\d)])\.{1,2}\s+(?=[A-Z])", t[m.start():])[0]
        if FREE.search(rest) and not TAKEN.search(rest) and PIONEER_WORD.search(rest):
            y = re.search(r"(?i)year\s+(?:ended\s+)?(?:\d{1,2}\w{0,2}\s+)?(?:[A-Z][a-z]+,?\s+)?((?:19|20)\d\d)", rest); out.append(int(y[1]) if y else filed_year - 1)
    return sorted(set(out))


PIONEER_WORD = re.compile(r"(?i)\bpioneer\b")


def final_free(snips, filed_year):
    """The same for a sentence about the final (or "additional", or "proposed") dividend. It settles that one dividend and no other."""
    return year_free(snips, filed_year, FINAL_ONE)
