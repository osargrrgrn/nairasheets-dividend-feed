"""Revision notices: a company changes, postpones or cancels something it announced earlier.

Such a notice carries no dividend amount of its own, so it must never borrow one from an older pending record (the Okomu change-of-date
notice used to pick up an unrelated N8 interim). Instead it is read for the OLD and NEW payment date and, only when it can be tied to exactly
one earlier event of the same issuer, applied to that event. Anything else is listed for a person."""
import re
from datetime import date, timedelta
from .parse import DATE_TOKEN, date_from_match

REVISION_TITLE = re.compile(r"\b(change|changed|postpone\w*|reschedul\w*|amend\w*|revis\w*|cancel\w*|withdraw\w*|correction|extension)\b", re.I)
CANCEL = re.compile(r"\b(cancel(?:led|lation)?|withdr(?:aw|awn|ew)|will not (?:be )?pa(?:y|id)|no longer)\b", re.I)

def is_revision_notice(title: str, amount) -> bool:
    return bool(REVISION_TITLE.search((title or "").replace("_", " "))) and not float(amount or 0)

def _first(pattern, text):
    m = re.search(pattern + DATE_TOKEN, text, re.I)
    return date_from_match(m).__str__() if m else ""

def read_revision(text: str) -> dict:
    t = re.sub(r"(\d)\s*(st|nd|rd|th)\b", r"\1\2", re.sub(r"\s+", " ", text), flags=re.I)
    old = _first(r"(?:initial|original|previous|earlier|prior|first)\w*\s+(?:proposed\s+)?payment\s+date\s+(?:was|had been)\s+(?:set|scheduled|fixed|announced)?\s*(?:for|as|on)?\s*(?:the\s+)?", t)
    new = _first(r"(?:(?:now|has been|been|is)\s+(?:re)?(?:scheduled|moved|postponed|revised|changed|fixed|set)\s+(?:for|to)|new\s+payment\s+date\s+(?:is now|is|will be|shall be)|revised\s+payment\s+date\s+(?:is|will be)|postponed\s+to|rescheduled\s+to|moved\s+to)\s+(?:the\s+)?", t)
    return dict(old_payment=old, new_payment=new, cancelled=bool(CANCEL.search(t)))

def target_event(events, ticker, old_payment, notice_day):
    """The one earlier event of this issuer the notice is about, or None when it is not exactly one."""
    hits = [e for e in events if e.get("ticker") == ticker and (
        (old_payment and e.get("payment_date") == old_payment) or
        (not old_payment and e.get("payment_date") and notice_day and 0 <= (date.fromisoformat(e["payment_date"]) - notice_day).days <= 120))]
    return hits[0] if len(hits) == 1 else None
