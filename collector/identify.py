"""Which company a document is about, for the feed.

The feed used to know companies only by a list of names. A filing whose file name writes the company a little differently ("C AND I LEASING", "MAY AND BAKER", "E-TRANZACT",
"IMG Plc") matched nothing, and the dividend in it was read and then thrown away. The exchange's own names and symbols, old and new, are now the second way to recognise it.
"""
import re

from .tickers import guard_ticker, resolve_ticker

FUND = re.compile(r"(?i)\b(?:ETF|FUND|REIT|TRUST|INFRASTRUCTURE)\b|REIT|ETF")


def recognise(company, title, text="", hint=""):
    title = " ".join((title or "").replace("_", " ").split())
    known = resolve_ticker(company, title) or (hint or "").upper().strip()
    if known or not (title or text): return known
    from .share_actions import document_issuer, issuer
    # the registrar and the trustee are named in every notice, often more clearly than the issuer. They are not who it is about
    body = re.sub(r"(?i)(?:registrars?|trustees?|receiving\s+agents?|custodian)\b[^.]{0,160}", " ", text or ""); body = re.sub(r"(?i)[^.]{0,90}\b(?:registrars?|trustees?)\b", " ", body)
    found = issuer(document_issuer(title if title.lower().endswith(".pdf") else title + ".pdf", body))[0]
    if found and re.search(r"(?i)\bunit\s?holders?\b|\bper\s+unit\b", text or "") and not FUND.search(" ".join(_names(found))): return ""      # a fund's notice is never an operating company's
    return guard_ticker(found, title)


def _names(symbol):
    from .share_actions import official_names
    v = official_names().get(symbol) or next((x for x in official_names().values() if symbol in x["symbols"]), {"names": []}); return [symbol, *v["names"]]
