"""
collector/reconcile.py — Patch 23

Cross-document dividend evidence reconciliation.

The NGX often publishes one corporate action across several official PDFs:
an earnings release may contain the amount, an AGM resolution the approval,
and a corporate-action notice the qualification/payment dates.

This module merges compatible official evidence conservatively. It never
allows an AGM-only event to become high-confidence without corroboration from
a stronger, non-AGM official source.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Optional
import re
from types import SimpleNamespace
from datetime import date


DATE_FIELDS = (
    "qualification_date",
    "payment_date",
    "closure_date",
    "announcement_date",
)


def source_kind(title: str) -> str:
    low = (title or "").lower().replace("_", " ")

    if "currency exchange rate" in low or "exchange rate" in low:
        return "exchange_rate"

    if (
        "annual general meeting" in low
        or "agm" in low
        or "agm resolution" in low
        or "notice of annual general meeting" in low
    ):
        return "agm"

    if (
        "financial statement" in low
        or "annual report" in low
        or "audited result" in low
        or "unaudited result" in low
        or "quarter 1" in low
        or "quarter 2" in low
        or "quarter 3" in low
        or "quarter 4" in low
    ):
        return "financial_statement"

    if (
        "corporate action" in low
        or "dividend announcement" in low
        or "distribution announcement" in low
        or "interim dividend" in low
        or "final dividend" in low
    ):
        return "corporate_action"

    if "earnings release" in low or "earnings press release" in low:
        return "earnings_release"

    if "board meeting" in low or "outcome of board" in low:
        return "board"

    return "other"


def source_strength(title: str) -> int:
    kind = source_kind(title)
    return {
        "corporate_action": 100,
        "earnings_release": 70,
        "board": 60,
        "other": 50,
        "agm": 35,
        "financial_statement": 25,
        "exchange_rate": 10,
    }.get(kind, 40)


def _float(value) -> float:
    try:
        return float(value or 0)
    except Exception:
        return 0.0


def normalized_source_url(row: Mapping) -> str:
    return (row.get("source_url") or "").strip().lower()


def independent_source(a: Mapping, b: Mapping) -> bool:
    """
    Corroboration must come from a different official document.

    Duplicate rows, re-parses, or review/pending copies of the same PDF do not
    count as independent evidence.
    """
    a_url = normalized_source_url(a)
    b_url = normalized_source_url(b)

    if a_url and b_url:
        return a_url != b_url

    # If either URL is missing, do not claim independence automatically.
    return False


def suspicious_tiny_ngn(amount, currency="NGN") -> bool:
    """Tiny NGN values often indicate unit/percentage extraction mistakes."""
    if (currency or "NGN").upper() != "NGN":
        return False
    value = _float(amount)
    return 0 < value < 0.01


def _iso_date(value: str) -> Optional[date]:
    try:
        return date.fromisoformat((value or "").strip())
    except Exception:
        return None


_MONTHS_ALL=("january","february","march","april","may","june","july","august","september","october","november","december")
def document_date(candidate):
    """The date the source document belongs to: its own announcement date, else the 'MONTH YEAR' ending its title. None when unknown."""
    d=_iso_date(getattr(candidate,"announcement_date","") or "")
    if d: return d
    t=(getattr(candidate,"source_title","") or "").lower()
    m=re.search(r"(%s)\s*,?\s*((?:19|20)\d\d)\s*$"%"|".join(_MONTHS_ALL),t.strip())
    if m: return date(int(m.group(2)),_MONTHS_ALL.index(m.group(1))+1,15)
    return None

def period_compatible(candidate, row: Mapping, before: int = 75, after: int = 300) -> bool:
    if isinstance(candidate, Mapping):
        from types import SimpleNamespace
        candidate = SimpleNamespace(**{k: candidate.get(k, "") for k in (*DATE_FIELDS, "source_title")})
    """Reject a donor row from another financial year.
    Both sides dated: the nearest dates must be close. Candidate undated: the donor's dates must fall just after the candidate document's own date.
    If the document date cannot be established, an undated candidate may not borrow from a dated row."""
    cand=[_iso_date(getattr(candidate,f,"") or "") for f in DATE_FIELDS]; cand=[d for d in cand if d]
    donor=[_iso_date(row.get(f,"") or "") for f in DATE_FIELDS]; donor=[d for d in donor if d]
    if not donor:
        # A donor row with no dates at all (typically a pending row made from an AGM notice) used to be accepted from any year, so a 2023 or 2026 amount
        # could be lent to a 2025 notice. Accept it only when its own document is dated and close to the candidate's document.
        from types import SimpleNamespace
        donor_doc=document_date(SimpleNamespace(announcement_date=row.get("announcement_date","") or "",source_title=row.get("source_title","") or ""))
        cand_doc=document_date(candidate) or (min(cand) if cand else None)
        if donor_doc is None or cand_doc is None: return False
        return -before<=(donor_doc-cand_doc).days<=after or -after<=(donor_doc-cand_doc).days<=before
    if cand: return min(abs((a-b).days) for a in cand for b in donor)<=180
    doc=document_date(candidate)
    if doc is None: return False
    return any(-before<=(d-doc).days<=after for d in donor)

EQUIVALENT_DATE_FIELDS = ("qualification_date", "payment_date", "closure_date")

def currencies_conflict(candidate, row: Mapping) -> bool:
    """True when both sides name a currency and they differ. An amount must never cross a currency."""
    a=(getattr(candidate,"currency","") or "").upper().strip(); b=(row.get("currency") or "").upper().strip()
    return bool(a and b and a!=b)

def same_event_evidence(candidate, row: Mapping, tolerance: int = 7) -> bool:
    """Is there real evidence that this row describes the SAME dividend event as the candidate? Used before an amount is borrowed.
    Equivalent dates are compared (qualification with qualification, payment with payment, closure with closure), never one kind against another:
    one dividend's payment date can sit next to another's qualification date. At least one such pair must agree within a week and none may be far apart.
    Without a date of the same kind on both sides there is no evidence. A different currency is never the same event."""
    if currencies_conflict(candidate,row): return False
    pairs=[]
    for f in EQUIVALENT_DATE_FIELDS:
        a=_iso_date(getattr(candidate,f,"") or ""); b=_iso_date(row.get(f,"") or "")
        if a and b: pairs.append(abs((a-b).days))
    if pairs:
        return min(pairs)<=tolerance and max(pairs)<=30
    return False   # no date of the same kind on both sides. A notice with neither amount nor date states no dividend, so it may not become one.

_FLAG_FIELDS = "dividend_per_share|qualification_date|payment_date|closure_date|currency|dividend_type"

def flagged_fields(row: Mapping) -> set:
    """Which fields of a row carry a warning. The list becomes one line of text when the pending file is saved ("field: why; field: why"), so both forms
    are read. (Reading the saved text as if it were a list found no warnings at all, and flagged rows were published from the second run on.)"""
    v = row.get("unverified") or ""
    if isinstance(v, (list, tuple, set)): v = "; ".join(str(x) for x in v)
    return set(re.findall(r"\b(%s)\s*:" % _FLAG_FIELDS, str(v)))

_APPROVAL_TITLE = re.compile(r"(?i)(?:\b(?:resolutions?|outcome|results?|decisions?)\b.*\b(?:a\.?g\.?m|annual general|general meeting)|\b(?:a\.?g\.?m|annual general|general meeting)\b.*\b(?:resolutions?|outcome|results?|decisions?)\b|\bresolutions? passed\b)")
_NOT_APPROVAL_TITLE = re.compile(r"(?i)\bboard\b|\bproposed resolutions?\b|\bnotices? of (?:the )?(?:\w+ )?(?:annual|extra|agm|general)")

def is_shareholder_approval(row: Mapping) -> bool:
    """Does this row come from a document reporting that shareholders PASSED the dividend? A status of "declared" alone proves nothing: the reader
    gives that label to any document without "proposed" wording, including AGM notices and quarterly accounts. An amount the document did not itself
    state (borrowed or flagged) is not evidence that shareholders approved that amount."""
    title = re.sub(r"[_\-.]+", " ", row.get("source_title") or "")
    if not title or _NOT_APPROVAL_TITLE.search(title) or not _APPROVAL_TITLE.search(title): return False
    # The row's own label is not consulted for "proposed": minutes say "the following resolutions were proposed and duly passed".
    if (row.get("status") or "").lower() == "cancelled": return False
    return _float(row.get("dividend_per_share")) > 0 and "dividend_per_share" not in flagged_fields(row)

def merged_status(rows) -> str:
    """One status for several documents about the same event. A cancellation is never undone by a merge; approval by shareholders beats a proposal;
    without an approval document a proposal stays a proposal, whatever default label the other documents carry."""
    rows = list(rows); st = [(r.get("status") or "").lower().strip() for r in rows]
    if "cancelled" in st: return "cancelled"
    if "approved" in st: return "approved"
    if any(is_shareholder_approval(r) for r in rows): return "declared"
    if "proposed" in st: return "proposed"
    return next((x for x in st if x), "")

def apply_shareholder_approvals(published, evidence):
    """Mark a published proposal as declared when an AGM-resolutions document states the same issuer, currency, amount and qualification date (payment date when
    either has no qualification date). The row then cites that document, so the approval survives later runs. Amounts and dates are never changed here."""
    approvals = [r for r in evidence if is_shareholder_approval(r)]
    changed = []
    for row in published:
        if (row.get("status") or "").lower() != "proposed": continue
        if is_shareholder_approval(row):
            row["status"] = "declared"; changed.append(row); continue
        hits = []
        for a in approvals:
            if (a.get("ticker") or "").upper() != (row.get("ticker") or "").upper(): continue
            if (a.get("currency") or "").upper() != (row.get("currency") or "").upper(): continue
            if abs(_float(a.get("dividend_per_share")) - _float(row.get("dividend_per_share"))) > 1e-6: continue
            aq, rq, ap, rp = a.get("qualification_date"), row.get("qualification_date"), a.get("payment_date"), row.get("payment_date")
            if (aq == rq) if (aq and rq) else bool(ap and ap == rp): hits.append(a)
        if hits:
            a = min(hits, key=lambda r: r.get("source_url") or "")
            row["status"] = "declared"; row["source_url"] = a.get("source_url", ""); row["source_title"] = a.get("source_title", "")
            changed.append(row)
    # Minutes that approve an amount without restating any date: they confirm the status (nothing else) when exactly one event of that amount fits their month.
    for a in approvals:
        if a.get("qualification_date") or a.get("payment_date"): continue
        day = document_date(SimpleNamespace(announcement_date="", source_title=a.get("source_title") or ""))
        if not day: continue
        fits = []
        for row in published:
            q, p = _iso_date(row.get("qualification_date") or ""), _iso_date(row.get("payment_date") or "")
            if (q and p and (row.get("ticker") or "").upper() == (a.get("ticker") or "").upper() and (row.get("currency") or "").upper() == (a.get("currency") or "").upper()
                    and abs(_float(a.get("dividend_per_share")) - _float(row.get("dividend_per_share"))) <= 1e-6 and -31 <= (day - q).days and (day - p).days <= 45):
                fits.append(row)
        if len(fits) == 1 and (fits[0].get("status") or "").lower() == "proposed":
            fits[0]["status"] = "declared"; fits[0]["source_url"] = a.get("source_url", ""); fits[0]["source_title"] = a.get("source_title", "")
            changed.append(fits[0])
    return changed


def mark_unverified(candidate, field, why):
    """Field-level provenance that survives every later confidence recalculation. An unverified field blocks automatic publication."""
    lst=getattr(candidate,"unverified",None) or []
    lst=[lst] if isinstance(lst,str) else list(lst)
    lst.append(f"{field}: {why}")
    candidate.unverified=lst
    candidate.confidence="review"

def missing_fields(candidate) -> set:
    return {f for f in _FLAG_FIELDS.split("|") if not getattr(candidate, f, "")}

def inherit_flags(candidate, donor: Mapping, was_missing: set):
    """A value taken from a flagged record stays flagged; a field the notice stated for itself is not tainted by the other record's warnings."""
    for f in sorted(flagged_fields(donor) & was_missing):
        if getattr(candidate, f, "") and f not in flagged_fields({"unverified": getattr(candidate, "unverified", None)}):
            mark_unverified(candidate, f, "taken from a flagged record (%s)" % str(donor.get("event_id", "")))

def amounts_match(a, b) -> bool:
    a = _float(a)
    b = _float(b)

    if a <= 0 or b <= 0:
        return False

    # Tight tolerance: same dividend, not merely a nearby value.
    return abs(a - b) <= max(0.0001, 0.001 * max(abs(a), abs(b)))


def _normalise_type(value: str) -> str:
    low = (value or "").lower().strip()
    if low in {"", "dividend", "distribution"}:
        return ""
    return low


def compatible_type(a, b) -> bool:
    a = _normalise_type(a)
    b = _normalise_type(b)
    return not a or not b or a == b


def date_proximity_ok(a: Mapping, b: Mapping, max_days: int = 180) -> bool:
    pairs = []

    for field in DATE_FIELDS:
        da = _iso_date(a.get(field, ""))
        db = _iso_date(b.get(field, ""))
        if da and db:
            pairs.append(abs((da - db).days))

    # If both rows contain comparable dates, reject obviously different events.
    if pairs:
        return min(pairs) <= max_days

    # No comparable dates is not itself a rejection; amount/type/ticker still
    # provide useful evidence.
    return True


def event_match_score(candidate, row: Mapping) -> int:
    ticker = (getattr(candidate, "ticker", "") or "").upper().strip()
    row_ticker = (row.get("ticker") or "").upper().strip()

    if not ticker or ticker != row_ticker:
        return -1

    if not compatible_type(
        getattr(candidate, "dividend_type", ""),
        row.get("dividend_type", ""),
    ):
        return -1

    if not period_compatible(candidate, row):
        return -1

    if currencies_conflict(candidate, row):
        return -1

    candidate_dict = {
        field: getattr(candidate, field, "")
        for field in DATE_FIELDS
    }

    if not date_proximity_ok(candidate_dict, row):
        return -1

    ca = _float(getattr(candidate, "dividend_per_share", 0))
    ra = _float(row.get("dividend_per_share"))

    score = 20

    if ca > 0 and ra > 0:
        if not amounts_match(ca, ra):
            return -1
        score += 120
    elif ca > 0 or ra > 0:
        score += 35

    for field in DATE_FIELDS:
        a = getattr(candidate, field, "")
        b = row.get(field, "")
        if a and b:
            if a == b:
                score += 12
            else:
                da, db = _iso_date(a), _iso_date(b)
                if da and db and abs((da - db).days) <= 7:
                    score += 5
        elif a or b:
            score += 2

    score += source_strength(row.get("source_title", "")) // 10
    return score


def _row_has_strong_source(row: Mapping) -> bool:
    return source_kind(row.get("source_title", "")) in {
        "corporate_action",
        "earnings_release",
        "board",
        "other",
    }


def _candidate_has_strong_source(source_title: str) -> bool:
    return source_kind(source_title) in {
        "corporate_action",
        "earnings_release",
        "board",
        "other",
    }


def reconcile_evidence(
    candidate,
    evidence_rows: Iterable[Mapping],
    source_title: str,
    source_url: str = "",
):
    """
    Merge the best compatible official evidence row into candidate.

    Returns:
      candidate,
      matched_row or None,
      corroborated (bool)

    "corroborated" means the event has independent support from at least one
    non-AGM/non-financial-statement source. That is what allows a source_review
    AGM candidate to become publishable after reconciliation.
    """
    matches = []

    for row in evidence_rows:
        if not isinstance(row, Mapping):
            continue

        score = event_match_score(candidate, row)
        if score >= 0:
            matches.append((score, row))

    if not matches:
        return candidate, None, False

    matches.sort(key=lambda item: item[0], reverse=True)
    _, best = matches[0]
    _missing = missing_fields(candidate)

    if _float(getattr(candidate, "dividend_per_share", 0)) <= 0:
        amount = _float(best.get("dividend_per_share"))
        _linked = {(r.get("qualification_date"), r.get("payment_date")) for _, r in matches if same_event_evidence(candidate, r) and _float(r.get("dividend_per_share")) > 0}
        _undated = not any(getattr(candidate, f, "") for f in DATE_FIELDS)
        if amount > 0 and (not same_event_evidence(candidate, best) or (_undated and len(_linked) > 1)):
            # The reader found no amount, and the other row is not clearly the same event: leave the amount empty so the notice is held for review.
            mark_unverified(candidate, "dividend_per_share", "no amount read; the nearest other record is not clearly the same event (%s)" % str(best.get("event_id", "")))
            candidate.confidence = "review"
            amount = 0
        if amount > 0:
            candidate.dividend_per_share = amount
            mark_unverified(candidate, "dividend_per_share", "borrowed from " + str(best.get("event_id", "")))

    if _float(getattr(candidate, "dividend_per_share", 0)) <= 0:
        return candidate, None, False     # still no amount: do not dress it up with another record's dates

    if not getattr(candidate, "currency", ""):
        candidate.currency = best.get("currency") or "NGN"

    if not getattr(candidate, "dividend_type", ""):
        candidate.dividend_type = best.get("dividend_type") or "dividend"

    for field in (
        "qualification_date",
        "payment_date",
        "closure_date",
        "announcement_date",
        "registrar",
    ):
        if not getattr(candidate, field, "") and best.get(field):
            setattr(candidate, field, best.get(field))

    current_status = (getattr(candidate, "status", "") or "").lower()
    old_status = (best.get("status") or "").lower()
    if not current_status or (current_status == "proposed" and is_shareholder_approval(best)):
        candidate.status = old_status or current_status

    inherit_flags(candidate, best, _missing)

    # Independent strong-source support can rehabilitate an AGM/review source.
    candidate_row = {
        "source_title": source_title,
        "source_url": source_url,
    }

    corroborated = (
        independent_source(candidate_row, best)
        and (
            _candidate_has_strong_source(source_title)
            or _row_has_strong_source(best)
        )
    )

    # Exchange-rate notices are supplementary only and never count as
    # independent dividend-declaration evidence.
    if source_kind(source_title) == "exchange_rate":
        corroborated = (
            independent_source(candidate_row, best)
            and _row_has_strong_source(best)
        )

    if source_kind(best.get("source_title", "")) == "exchange_rate":
        corroborated = (
            independent_source(candidate_row, best)
            and _candidate_has_strong_source(source_title)
        )

    return candidate, best, corroborated


def has_strong_corroboration(row: Mapping, evidence_rows) -> bool:
    """
    Require matching ticker/amount/type from a DIFFERENT official PDF.

    This prevents the same document appearing in published/pending/review from
    corroborating itself.
    """
    ticker = (row.get("ticker") or "").upper().strip()
    amount = _float(row.get("dividend_per_share"))

    if not ticker or amount <= 0:
        return False

    for other in evidence_rows or []:
        if not isinstance(other, Mapping):
            continue

        if not independent_source(row, other):
            continue

        if (other.get("ticker") or "").upper().strip() != ticker:
            continue

        if not compatible_type(
            row.get("dividend_type"),
            other.get("dividend_type"),
        ):
            continue

        other_amount = _float(other.get("dividend_per_share"))
        if other_amount <= 0 or not amounts_match(amount, other_amount):
            continue

        if not _row_has_strong_source(other):
            continue

        if not date_proximity_ok(row, other):
            continue

        return True

    return False


def quarantine_uncorroborated_agm(published_rows, evidence_rows):
    """
    Remove AGM-only rows from the public feed unless another stronger official
    source corroborates the same ticker/amount/type.

    Returns:
      safe_published_rows,
      demoted_rows
    """
    safe = []
    demoted = []

    all_evidence = list(evidence_rows or [])

    for row in published_rows:
        if source_kind(row.get("source_title", "")) != "agm":
            safe.append(row)
            continue

        ticker = (row.get("ticker") or "").upper().strip()
        amount = _float(row.get("dividend_per_share"))

        corroborated = False

        for other in all_evidence + published_rows:
            if other is row:
                continue

            if not independent_source(row, other):
                continue

            if (other.get("ticker") or "").upper().strip() != ticker:
                continue

            if not compatible_type(
                row.get("dividend_type"),
                other.get("dividend_type"),
            ):
                continue

            if amount > 0 and _float(other.get("dividend_per_share")) > 0:
                if not amounts_match(amount, other.get("dividend_per_share")):
                    continue

            if not _row_has_strong_source(other):
                continue

            if not date_proximity_ok(row, other):
                continue

            corroborated = True
            break

        if corroborated:
            safe.append(row)
        else:
            demoted_row = dict(row)
            demoted_row["confidence"] = "review"
            demoted.append(demoted_row)

    return safe, demoted


def fill_missing_dates_from_archive(pending_rows, all_evidence_rows):
    """
    Patch 48: Self-healing date reconciliation.

    Scans ALL evidence rows in the archive for each incomplete pending event
    and fills in any missing qualification or payment dates found in other
    documents for the same ticker and amount.

    This runs after every parse cycle so no event stays permanently stuck
    due to dates being split across multiple documents.

    Rules:
    - Only fills missing fields — never overwrites extracted dates
    - Amount must match within tolerance
    - Date must be plausible (after 2024-01-01)
    - Source must not be a financial statement or exchange rate notice
    - Both rows must have the same ticker
    """
    from datetime import date as _date
    MIN_DATE = _date(2024, 1, 1)

    filled_count = 0
    evidence_list = list(all_evidence_rows or [])

    for row in pending_rows:
        ticker = (row.get("ticker") or "").upper().strip()
        if not ticker:
            continue

        amount = _float(row.get("dividend_per_share") or 0)
        if amount <= 0:
            continue

        # Only process incomplete rows
        missing_qual = not row.get("qualification_date")
        missing_pay = not row.get("payment_date")
        if not missing_qual and not missing_pay:
            continue

        # Search all evidence for same ticker and matching amount
        for other in evidence_list:
            if not isinstance(other, Mapping):
                continue

            other_ticker = (other.get("ticker") or "").upper().strip()
            if other_ticker != ticker:
                continue

            # Skip weak sources
            sk = source_kind(other.get("source_title", ""))
            if sk in ("financial_statement", "exchange_rate"):
                continue

            other_amount = _float(other.get("dividend_per_share") or 0)
            if other_amount <= 0:
                continue

            if not amounts_match(amount, other_amount):
                continue

            # a donor from another financial year must never lend its dates
            if not period_compatible(row, other):
                continue

            changed = False

            # Fill missing qualification date
            if missing_qual and other.get("qualification_date"):
                d = _iso_date(other["qualification_date"])
                if d and d >= MIN_DATE:
                    row["qualification_date"] = other["qualification_date"]
                    missing_qual = False
                    changed = True

            # Fill missing payment date
            if missing_pay and other.get("payment_date"):
                d = _iso_date(other["payment_date"])
                if d and d >= MIN_DATE:
                    row["payment_date"] = other["payment_date"]
                    missing_pay = False
                    changed = True

            if changed:
                filled_count += 1

            # Stop searching if both dates are now filled
            if not missing_qual and not missing_pay:
                break

    return pending_rows, filled_count
