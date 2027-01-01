"""Revision notices: a company changes, postpones or cancels something it announced earlier.

Such a notice carries no dividend amount of its own, so it must never borrow one from an older pending record (the Okomu change-of-date
notice used to pick up an unrelated N8 interim). Instead it is read for the OLD and NEW payment date and, only when it can be tied to exactly
one earlier event of the same issuer, applied to that event. Anything else is listed for a person."""
import re
from datetime import date, timedelta
from .parse import DATE_TOKEN, date_from_match

REVISION_TITLE = re.compile(r"\b(change|changed|postpone\w*|reschedul\w*|amend\w*|revis\w*|cancel\w*|withdraw\w*|correction|extension)\b", re.I)
CANCEL = re.compile(r"\b(cancel(?:led|lation)?|withdr(?:aw|awn|ew)|will not (?:be )?pa(?:y|id)|no longer)\b", re.I)


def cancels_dividend(text):
    """The cancelling word must be about the dividend. Papers on a share reconstruction speak of "cancellation of shares", and that cancels no dividend."""
    for m in CANCEL.finditer(text):
        a = max(text.rfind(".", 0, m.start()), text.rfind(";", 0, m.start()), m.start() - 120); stop = re.search(r"[.;]", text[m.end():m.end() + 90]); b = m.end() + (stop.start() if stop else 90)
        near = text[a + 1:b]
        if re.search(r"(?i)dividend|distribution|payment", near) and not re.search(r"(?i)(?:cancel\w*|withdr\w+)\s+(?:and\s+extinguish\w*\s+)?(?:of\s+)?(?:the\s+|an?\s+|any\s+|\d[\d,]*\s+)*(?:\w+\s+){0,3}?shares", near): return True
    return False


def is_revision_notice(title: str, amount) -> bool:
    return bool(REVISION_TITLE.search((title or "").replace("_", " "))) and not float(amount or 0)

_TERM = r"dividend|qualification\s+date|closure\s+of\s+(?:the\s+)?register|payment\s+date|record\s+date|general\s+meeting|\bA\.?G\.?M\b"
_MOVED = re.compile(r"(?i)\b(?:chang|postpon|re-?schedul|amend|revis|cancel|withdr|correct|erratum|corrigend|adjourn|mov(?:ed|ing)\b|shift|extend|extension|updat|replac|supersed|instead|(?:is|are|will|shall)\s+now\b|new\s+(?:date|payment))")
def about_dividend(title, text):
    """Can this notice change a dividend at all? Its title speaks of the dividend, the register or the meeting, or one of its sentences says that one of these is changed.
    That a paper merely mentions a dividend somewhere proves nothing: nearly every company paper does, in its closing lines about the company."""
    if re.search("(?i)" + _TERM, re.sub(r"[_\s]+", " ", title or "")): return True
    return any(re.search("(?i)" + _TERM, x) and _MOVED.search(x) for x in re.split(r"(?<=[a-z)][.;])\s+(?=[A-Z])|\n\s*\n", text or "") for x in _windows(x))

def _windows(x, size=240):
    """A paper without full stops is one endless sentence: look at it piece by piece."""
    return [x] if len(x) <= size else [x[i:i + size] for i in range(0, len(x), size // 2)]

def _first(pattern, text):
    m = re.search(pattern + DATE_TOKEN, text, re.I)
    return date_from_match(m).__str__() if m else ""

def read_revision(text: str) -> dict:
    t = re.sub(r"(\d)\s*(st|nd|rd|th)\b", r"\1\2", re.sub(r"\s+", " ", text), flags=re.I)
    old = _first(r"(?:initial|original|previous|earlier|prior|first)\w*\s+(?:proposed\s+)?payment\s+date\s+(?:was|had been)\s+(?:set|scheduled|fixed|announced)?\s*(?:for|as|on)?\s*(?:the\s+)?", t)
    new = _first(r"(?:(?:now|has been|been|is)\s+(?:re)?(?:scheduled|moved|postponed|revised|changed|fixed|set)\s+(?:for|to)|new\s+payment\s+date\s+(?:is now|is|will be|shall be)|revised\s+payment\s+date\s+(?:is|will be)|postponed\s+to|rescheduled\s+to|moved\s+to)\s+(?:the\s+)?", t)
    if not new:
        # A change-of-meeting notice often restates the dividend clause: "dividend will be paid on April 7, 2025 to shareholders whose names appear ..."
        new = _first(r"dividend\s+(?:will|shall)\s+be\s+(?:paid|payable)\s+on\s+(?:the\s+)?", t)
    return dict(old_payment=old, new_payment=new, cancelled=cancels_dividend(t))

def target_event(events, ticker, old_payment, notice_day):
    """The one earlier event of this issuer the notice is about, or None when it is not exactly one."""
    hits = [e for e in events if e.get("ticker") == ticker and (
        (old_payment and e.get("payment_date") == old_payment) or
        (not old_payment and e.get("payment_date") and notice_day and 0 <= (date.fromisoformat(e["payment_date"]) - notice_day).days <= 120))]
    return hits[0] if len(hits) == 1 else None


# ---- Pipeline wiring -------------------------------------------------------------------------------------------------------------------
import csv, json
from pathlib import Path
from .parse import make_event_id

NOTICES = Path(__file__).resolve().parents[1] / "data" / "revision_notices.json"
LOG = Path(__file__).resolve().parents[1] / "docs" / "dividend_revisions.csv"
LOG_FIELDS = ["notice_url", "ticker", "old_payment", "new_payment", "cancelled", "result", "event_id_before", "event_id_after"]


def record_notice(url, title, ticker, text, path=None):
    """Store what a revision notice says, so every later run (and a full rebuild) can apply it again to the rebuilt events."""
    path = path or NOTICES
    data = json.loads(path.read_text()) if path.exists() else {}
    r = read_revision(text)
    data[url] = dict(title=title, ticker=ticker, **r)
    path.write_text(json.dumps(data, indent=1, sort_keys=True))
    return data[url]


def _notice_day(url_title):
    from types import SimpleNamespace
    from .reconcile import document_date
    return document_date(SimpleNamespace(announcement_date="", source_title=url_title or ""))


def apply_all(rows, path=None, log_path=None):
    """Apply recorded revision notices to published rows. A notice is applied only when it names the old payment date of exactly one
    event of its issuer (or, with no old date, there is exactly one event paying within 120 days after the notice) and the new date is
    not before the qualification date. Cancellations are never applied automatically. Every notice is logged with its result."""
    path = path or NOTICES
    log_path = log_path or LOG
    notices = json.loads(path.read_text()) if path.exists() else {}
    out = []
    for url, n in sorted(notices.items()):
        before = after = ""
        if n.get("cancelled"):
            result = "cancellation: listed for a person, not applied"
        elif not (n.get("ticker") and n.get("new_payment")):
            result = "unreadable: new payment date or issuer missing"
        else:
            row = target_event(rows, n["ticker"], n.get("old_payment", ""), _notice_day(n.get("title")))
            if row is None:
                result = "no single matching event"
                if any(r.get("ticker") == n["ticker"] and r.get("payment_date") == n["new_payment"] for r in rows):
                    result = "already applied"
            elif n["new_payment"] < (row.get("qualification_date") or ""):
                result = "new date is before the qualification date: not applied"
            else:
                before = row.get("event_id", "")
                row["payment_date"] = n["new_payment"]
                row["event_id"] = after = make_event_id(row["ticker"], row.get("company", ""), row.get("qualification_date", ""),
                                                       row["payment_date"], float(row["dividend_per_share"]), row.get("dividend_type", ""))
                result = "applied"
        out.append(dict(notice_url=url, ticker=n.get("ticker", ""), old_payment=n.get("old_payment", ""), new_payment=n.get("new_payment", ""),
                        cancelled=n.get("cancelled", False), result=result, event_id_before=before, event_id_after=after))
    if out:
        with log_path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=LOG_FIELDS); w.writeheader(); w.writerows(out)
    return rows, out

