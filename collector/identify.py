"""Which company a document is about, for the feed.

The feed used to know companies only by a list of names. A filing whose file name writes the company a little differently ("C AND I LEASING", "MAY AND BAKER", "E-TRANZACT",
"IMG Plc") matched nothing, and the dividend in it was read and then thrown away. The exchange's own names and symbols, old and new, are now the second way to recognise it.
"""
from .tickers import guard_ticker, resolve_ticker


def recognise(company, title, text="", hint=""):
    title = " ".join((title or "").replace("_", " ").split())
    known = resolve_ticker(company, title) or (hint or "").upper().strip()
    if known or not (title or text): return known
    from .share_actions import document_issuer, issuer
    found = issuer(document_issuer(title if title.lower().endswith(".pdf") else title + ".pdf", text or ""))[0]
    return guard_ticker(found, title)
