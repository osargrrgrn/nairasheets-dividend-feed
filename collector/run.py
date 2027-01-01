from pathlib import Path
from datetime import date, datetime, timezone
from types import SimpleNamespace
import json
import os
import re

from .discover import discover_official_pdfs, title_is_strongly_irrelevant
from .pdf_extract import download_pdf_text, compact
from .parse import parse_dividend_pdf, has_dividend_evidence, make_event_id
from .tickers import resolve_ticker
from .validate import validate_event
from .publish import read_csv, merge_events, write_csv, write_html
from .backfill import (
    BACKFILL_YEARS,
    discover_ngx_api_backfill,
    discover_year_backfill,
)
from .trw_scraper import update_known_dates_from_trw
from .reconcile import (
    reconcile_evidence,
    suspicious_tiny_ngn,
    has_strong_corroboration,
    fill_missing_dates_from_archive,
    period_compatible,
    mark_unverified,
)

from .pending_resolver import resolve_pending_events
from .feed_integrity import validate_published_feed, quality_report, finalize_published_rows
ROOT = Path(__file__).resolve().parents[1]
KNOWN_DATES_FILE = ROOT / "known_dates.json"
DOCS = ROOT / "docs"
STATE = ROOT / "collector_state.json"
ARCHIVE = ROOT / "disclosure_archive.json"
FEED = DOCS / "dividends.csv"
PENDING_FEED = DOCS / "pending_dividends.csv"
ENTITLEMENTS_SINCE = "2024-01-01"      # the feed's first year; earlier years are built separately (collector.history)

# Patch 21: never re-download the entire archive on every run.
# New PDFs are always processed immediately. Older unresolved documents are
# revisited in a rotating batch so parser/ticker improvements can still
# recover them over successive runs.
MAX_HISTORICAL_RECHECK = 40  # Reduced from 30 — OCR makes per-PDF processing slower

RECHECKABLE_STATES = {
    "pending",
    "review",
    "error",
}

MAX_BACKFILL_PROCESS_PER_RUN = 40  # Reduced from 40 — OCR makes per-PDF processing slower

STABLE_SKIP_STATES = {
    "accepted",
    "not_dividend",
    "statement_noise",
    "non_actionable_noise",
    "revision",
}

# ---------------------------------------------------------------------------
# Patch 33: High-value title signals that jump the rotating recheck queue.
# ---------------------------------------------------------------------------
HIGH_VALUE_TITLE_SIGNALS = (
    "CORPORATE_ACTION_ANNOUNCEMENT",
    "CORPORATE_ACTIONS_ANNOUNCEMENT",
    "DIVIDEND_ANNOUNCEMENT",
    "INTERIM_DIVIDEND_ANNOUNCEMENT",
    "FINAL_DIVIDEND_ANNOUNCEMENT",
    "CORPORATE_ACTION_CORPORATE_ACTIONS",
    "CORPORATE_DISCLOSURE_CORPORATE_ACTIONS",
    "NGX_NOTIFICATION",
    "NGX_DIV_ANNOUNCEMENT",
    "DISTRIBUTION_PAYMENT",
    "AGM_RESOLUTION",
    "AGM_RESOLUTIONS",
    "RESOLUTIONS_PASSED",
    "OUTCOME_OF_THE",
    "NOTICE_OF_DECISION",
)

MAX_PRIORITY_RECHECK = 10  # Reduced from 20 — OCR makes per-PDF processing slower


def is_high_value_unprocessed(item, processed):
    url = item.get("url", "").upper()
    title = item.get("title", "").upper().replace(" ", "_")
    status = processed.get(item.get("url", ""), "")
    if status in STABLE_SKIP_STATES:
        return False
    return any(signal in url or signal in title for signal in HIGH_VALUE_TITLE_SIGNALS)


def select_priority_documents(archive, processed, already_selected_urls):
    priority = []
    for item in reversed(archive):
        url = item.get("url", "")
        if not url or url in already_selected_urls:
            continue
        if is_high_value_unprocessed(item, processed):
            priority.append(item)
        if len(priority) >= MAX_PRIORITY_RECHECK:
            break
    return priority


def below_ngn_hard_floor(event) -> bool:
    """
    Hard publication floor.

    Any NGN payout below N0.01 is never auto-published, regardless of
    corroboration. It remains available in pending/review for manual checking.
    """
    currency = (getattr(event, "currency", "") or "NGN").upper().strip()

    if currency != "NGN":
        return False

    try:
        amount = float(getattr(event, "dividend_per_share", 0) or 0)
    except Exception:
        return True

    return 0 <= amount < 0.01


# Above this many days between qualification and payment, an event is more
# likely to be two different filings stitched together (e.g. an old interim's
# qualification date paired with a later final's payment date) than a single
# unusually slow payout. This does not reject the event or touch its dates —
# it only stops it from auto-publishing so it gets another look. A found
# case: AFRIPRUD's 0.10/share interim carried a qualification date from a
# July 2025 filing against a payment actually made in July 2026 (346 days),
# while the feed's normal qualification-to-payment gap is under 30 days and
# the next largest, a REIT's year-end record date, is 164 days.
QUALIFICATION_TO_PAYMENT_GAP_LIMIT_DAYS = 180


def qualification_payment_gap_suspect(event) -> bool:
    """
    Flag events whose qualification-to-payment gap is implausibly long.

    Returns False (not suspect) whenever either date is missing or
    unparsable, so this never manufactures a new failure mode on top of
    validate_event's own missing-date checks — it only adds scrutiny where
    both dates parsed and disagree by an unusual amount.
    """
    qualification = _safe_iso_date(getattr(event, "qualification_date", ""))
    payment = _safe_iso_date(getattr(event, "payment_date", ""))

    if not qualification or not payment:
        return False

    gap_days = (payment - qualification).days

    return gap_days > QUALIFICATION_TO_PAYMENT_GAP_LIMIT_DAYS


def _safe_iso_date(value):
    try:
        return date.fromisoformat((value or "").strip())
    except Exception:
        return None

FINANCIAL_STATEMENT_HINTS = (
    "financial statement",
    "financial statements",
    "quarter 1",
    "quarter 2",
    "quarter 3",
    "quarter 4",
    "quarter 5",
    "annual report",
)

NON_ACTIONABLE_TITLE_HINTS = (
    "notice of annual general meeting",
    "notices of annual general meeting",
    "agm notice",
    "notice of meeting",
)

DATE_FIELDS = (
    "qualification_date",
    "payment_date",
    "closure_date",
    "announcement_date",
)

CURRENT_ACTION_PATTERNS = (
    r"\bboard\b[\s\S]{0,180}\b(?:proposed|recommended|approved|declared)\b[\s\S]{0,180}\b(?:dividend|distribution)\b",
    r"\b(?:proposed|recommended|approved|declared)\b[\s\S]{0,180}\b(?:interim|final|special)?\s*(?:dividend|distribution)\b",
    r"\bsubsequent\s+to\s+(?:the\s+)?(?:balance\s+sheet|reporting)\s+date\b[\s\S]{0,300}\b(?:dividend|distribution)\b",
    r"\b(?:interim|final|special)\s+dividend\b[\s\S]{0,250}\b(?:per\s+(?:ordinary\s+)?share|kobo)\b",
)

def financial_statement_has_current_dividend_action(text, provisional):
    """
    Financial statements often contain historical dividend notes.
    Keep one only when there is evidence of a current actionable dividend.
    """
    low = text.lower()

    if provisional.qualification_date or provisional.payment_date:
        return True

    if float(provisional.dividend_per_share or 0) <= 0:
        return False

    return any(re.search(pattern, low, re.I | re.S) for pattern in CURRENT_ACTION_PATTERNS)

def load_json(path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default

def save_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )

def load_state():
    return load_json(STATE, {"processed": {}})

def save_state(state):
    save_json(STATE, state)

def merge_archive(existing, newly_discovered):
    by_url = {}

    for item in existing:
        url = item.get("url", "")
        if url:
            by_url[url] = item

    for item in newly_discovered:
        url = item.get("url", "")
        if not url:
            continue

        previous = by_url.get(url, {})
        merged = dict(previous)
        merged.update(item)
        by_url[url] = merged

    return sorted(by_url.values(), key=lambda x: x.get("url", ""))

def normalise_type(value):
    value = (value or "").strip().lower()

    aliases = {
        "dividend": "",
        "distribution": "",
    }

    return aliases.get(value, value)

def same_dividend_type(a, b):
    a = normalise_type(a)
    b = normalise_type(b)

    if not a or not b:
        return True

    return a == b

def amounts_match(a, b):
    try:
        a = float(a or 0)
        b = float(b or 0)
    except Exception:
        return False

    if a <= 0 or b <= 0:
        return False

    return abs(a - b) <= max(0.0001, 0.001 * max(abs(a), abs(b)))

def pending_match_score(candidate, pending):
    if not candidate.ticker or candidate.ticker.upper() != (pending.get("ticker") or "").upper():
        return -1

    if not period_compatible(candidate, pending):
        return -1   # a different financial year must never lend its dates or amount

    if not same_dividend_type(candidate.dividend_type, pending.get("dividend_type")):
        return -1

    from .reconcile import currencies_conflict
    if currencies_conflict(candidate, pending):
        return -1

    candidate_dps = float(candidate.dividend_per_share or 0)
    pending_dps = float(pending.get("dividend_per_share") or 0)

    score = 0

    if amounts_match(candidate_dps, pending_dps):
        score += 100
    elif candidate_dps > 0 and pending_dps > 0:
        return -1
    else:
        score += 15

    candidate_dates = sum(bool(getattr(candidate, field, "")) for field in DATE_FIELDS)
    pending_dates = sum(bool(pending.get(field)) for field in DATE_FIELDS)

    score += candidate_dates * 5
    score += pending_dates * 2

    return score

def find_pending_match(candidate, pending_rows):
    matches = []

    for row in pending_rows:
        score = pending_match_score(candidate, row)
        if score >= 0:
            matches.append((score, row))

    if not matches:
        return None

    matches.sort(key=lambda x: x[0], reverse=True)

    if float(candidate.dividend_per_share or 0) <= 0:
        best_score = matches[0][0]
        equally_good = [row for score, row in matches if score == best_score]
        if len(equally_good) > 1:
            return None

    return matches[0][1]

def enrich_from_pending(candidate, pending):
    if not pending:
        return candidate
    from .revisions import is_revision_notice
    if is_revision_notice(getattr(candidate, "source_title", ""), candidate.dividend_per_share):
        # A change/postponement/cancellation notice has no amount of its own. It must not borrow an older record's amount or dates;
        # collector.revisions reads it separately and applies it to the one event it is about.
        candidate.confidence = "review"
        return candidate

    from .reconcile import inherit_flags, missing_fields
    _missing = missing_fields(candidate)

    if float(candidate.dividend_per_share or 0) <= 0:
        from .reconcile import same_event_evidence
        if same_event_evidence(candidate, pending):
            candidate.dividend_per_share = float(pending.get("dividend_per_share") or 0)
        else:
            mark_unverified(candidate, "dividend_per_share", "no amount read; the pending record is not clearly the same event (%s)" % str(pending.get("event_id", "")))
            candidate.confidence = "review"
        if candidate.dividend_per_share > 0: mark_unverified(candidate, "dividend_per_share", "borrowed from " + str(pending.get("event_id", "")))

    if not candidate.currency:
        candidate.currency = pending.get("currency") or "NGN"

    if float(candidate.dividend_per_share or 0) <= 0:
        return candidate     # still no amount: do not dress it up with another record's dates

    if normalise_type(candidate.dividend_type) == "":
        candidate.dividend_type = pending.get("dividend_type") or candidate.dividend_type

    for field in (
        "qualification_date",
        "payment_date",
        "closure_date",
        "announcement_date",
        "registrar",
    ):
        if not getattr(candidate, field, "") and pending.get(field):
            setattr(candidate, field, pending.get(field))

    if (candidate.status or "").lower() == "proposed":
        from .reconcile import is_shareholder_approval
        if is_shareholder_approval(pending):
            candidate.status = (pending.get("status") or "").lower()

    inherit_flags(candidate, pending, _missing)

    candidate.event_id = make_event_id(
        candidate.ticker,
        candidate.company,
        candidate.qualification_date,
        candidate.payment_date,
        candidate.dividend_per_share,
        candidate.dividend_type,
    )

    return candidate

def pending_key(row):
    return "|".join([
        (row.get("ticker") or "").upper().strip(),
        (row.get("dividend_type") or "").lower().strip(),
        (row.get("currency") or "").upper().strip(),
        str(row.get("dividend_per_share") or "").strip(),
    ])

def merge_pending(existing, incoming, promoted_keys=None):
    promoted_keys = promoted_keys or set()
    by_key = {}

    for row in existing + incoming:
        key = pending_key(row)

        if not row.get("ticker") or not row.get("dividend_per_share"):
            continue

        if key in promoted_keys:
            continue

        current = by_key.get(key)

        if current is None:
            by_key[key] = row
            continue

        def score(r):
            return sum(bool(r.get(k)) for k in [
                "qualification_date",
                "payment_date",
                "closure_date",
                "announcement_date",
                "registrar",
                "source_url",
            ])

        if score(row) >= score(current):
            by_key[key] = row

    return sorted(
        by_key.values(),
        key=lambda r: (
            r.get("announcement_date", ""),
            r.get("ticker", ""),
            r.get("dividend_type", ""),
        )
    )

def is_obvious_statement_noise(title, provisional, text=""):
    low_title = (title or "").lower()

    if not any(hint in low_title for hint in FINANCIAL_STATEMENT_HINTS):
        return False

    return not financial_statement_has_current_dividend_action(text, provisional)

def is_non_actionable_review_noise(title, provisional):
    """
    Suppress documents that contain a stray dividend/distribution word but
    produce no actionable dividend data at all.

    This intentionally does NOT suppress:
      - any positive dividend amount
      - any qualification/payment date
      - any resolved ticker with other useful evidence
    """
    dps = float(provisional.dividend_per_share or 0)
    has_dates = bool(provisional.qualification_date or provisional.payment_date)

    if dps > 0 or has_dates:
        return False

    low_title = (title or "").lower()

    # No ticker + no amount + no dates is not useful enough for manual review.
    if not provisional.ticker:
        return True

    # A plain AGM notice with no extracted dividend amount or dates is also
    # non-actionable. If it actually contains dividend terms, the parser should
    # have extracted them and it will not be suppressed by the checks above.
    if any(hint in low_title for hint in NON_ACTIONABLE_TITLE_HINTS):
        return True

    return False


def refresh_confidence(candidate):
    """
    Recalculate completeness after reconciliation while preserving source
    quality assigned by the parser.
    """
    original = (candidate.confidence or "").lower().strip()

    complete = (
        bool(candidate.ticker)
        and float(candidate.dividend_per_share or 0) > 0
        and bool(candidate.qualification_date)
        and bool(candidate.payment_date)
    )

    if not complete or getattr(candidate, "unverified", None):
        candidate.confidence = "review"   # an unverified field is never promoted by completeness alone
        return candidate

    if original == "source_review":
        candidate.confidence = "source_review"
        return candidate

    if original == "medium":
        candidate.confidence = "medium"
        return candidate

    candidate.confidence = "high"
    return candidate

def published_event_key(row):
    """
    Identify the corporate action itself rather than the source PDF.

    Published events have qualification and payment dates, so these can be
    used safely with ticker, amount and dividend type to collapse duplicate
    disclosures such as MTNN's corporate-action notice and earnings release.
    """
    try:
        amount = float(row.get("dividend_per_share") or 0)
    except Exception:
        amount = 0.0

    return "|".join([
        (row.get("ticker") or "").upper().strip(),
        normalise_type(row.get("dividend_type")),
        (row.get("currency") or "").upper().strip(),
        f"{amount:.6f}",
        (row.get("qualification_date") or "").strip(),
        (row.get("payment_date") or "").strip(),
    ])


def published_row_score(row):
    """
    Prefer the strongest source when several official PDFs describe one event.
    Corporate-action/dividend notices beat generic earnings releases, while
    complete metadata still receives the highest weight.
    """
    title = (row.get("source_title") or "").lower()
    score = 0

    for field in (
        "ticker",
        "company",
        "dividend_per_share",
        "currency",
        "dividend_type",
        "qualification_date",
        "payment_date",
        "closure_date",
        "announcement_date",
        "registrar",
        "source_url",
        "source_title",
    ):
        if row.get(field):
            score += 2

    if "dividend" in title:
        score += 12
    if "corporate action" in title:
        score += 8
    if "distribution" in title:
        score += 5
    if "earnings release" in title:
        score -= 2
    if (row.get("confidence") or "").lower() == "high":
        score += 4

    return score


def merge_published_rows(primary, secondary):
    """
    Merge two rows representing the same published dividend.
    Keep the better source as the base but fill any missing metadata from the
    other official document.
    """
    if published_row_score(secondary) > published_row_score(primary):
        primary, secondary = secondary, primary

    merged = dict(primary)

    for field, value in secondary.items():
        if not merged.get(field) and value:
            merged[field] = value

    # Stabilise event_id so duplicate source documents cannot create separate
    # identities for the same corporate action.
    merged["event_id"] = make_event_id(
        merged.get("ticker", ""),
        merged.get("company", ""),
        merged.get("qualification_date", ""),
        merged.get("payment_date", ""),
        float(merged.get("dividend_per_share") or 0),
        merged.get("dividend_type", ""),
    )

    # Lifecycle: only a document reporting shareholder approval lifts a proposal; a cancellation is never undone. When approval wins, cite its document.
    from .reconcile import merged_status, is_shareholder_approval
    merged["status"] = merged_status([primary, secondary]) or merged.get("status", "")
    if (primary.get("status") or "").lower() == "proposed" and is_shareholder_approval(secondary):
        merged["source_url"], merged["source_title"] = secondary.get("source_url", ""), secondary.get("source_title", "")

    merged["confidence"] = "high"
    return merged


def dedupe_published_events(rows):
    by_event = {}

    for row in rows:
        key = published_event_key(row)

        # Never collapse malformed rows with no ticker or amount.
        if not row.get("ticker") or float(row.get("dividend_per_share") or 0) <= 0:
            fallback_key = "EVENT_ID|" + (row.get("event_id") or row.get("source_url") or repr(row))
            by_event[fallback_key] = row
            continue

        current = by_event.get(key)

        if current is None:
            by_event[key] = dict(row)
        else:
            by_event[key] = merge_published_rows(current, row)

    return sorted(
        by_event.values(),
        key=lambda r: (
            r.get("qualification_date", ""),
            r.get("ticker", ""),
            r.get("dividend_type", ""),
        )
    )


def review_reason_codes(provisional, errors):
    reasons = []
    if (provisional.confidence or "").lower() == "source_review":
        reasons.append("lower_quality_source")
    elif (provisional.confidence or "").lower() == "medium":
        reasons.append("mixed_source_quality")

    if not provisional.ticker:
        reasons.append("ticker_unresolved")

    if float(provisional.dividend_per_share or 0) <= 0:
        reasons.append("dividend_amount_unresolved")

    if not provisional.qualification_date:
        reasons.append("qualification_date_missing")

    if not provisional.payment_date:
        reasons.append("payment_date_missing")

    if qualification_payment_gap_suspect(provisional):
        reasons.append("qualification_payment_gap_suspect")

    if errors:
        reasons.append("validation_failed")

    return reasons


_MONTHS = {m: i for i, m in enumerate("JANUARY FEBRUARY MARCH APRIL MAY JUNE JULY AUGUST SEPTEMBER OCTOBER NOVEMBER DECEMBER".split(), 1)}


def document_order(item):
    """Oldest filing first, and the same order on every run: NGX's running document number, else the month in the title, then the address.
    Reading order matters (a proposal, then its amendment, then its approval), so it must never depend on the order a website answers in."""
    url = item.get("url", "")
    name = url.rsplit("/", 1)[-1]
    num = re.match(r"(\d{3,6})_", name)
    m = re.search(r"(" + "|".join(_MONTHS) + r")[_ ]+(20\d\d)", (name + " " + (item.get("title") or "")).upper())
    month = int(m.group(2)) * 12 + _MONTHS[m.group(1)] if m else 10 ** 6
    return (month, int(num.group(1)) if num else 10 ** 9, url)


def select_documents_for_run(archive, current_discovered, processed, state):
    """
    Process all newly discovered documents plus a bounded rotating sample of
    older unresolved documents.

    This prevents every workflow run from re-downloading the full archive,
    while still allowing later parser/ticker patches to improve older pending,
    review, and error items.
    """
    current_urls = {
        item.get("url", "")
        for item in current_discovered
        if item.get("url")
    }

    by_url = {
        item.get("url", ""): item
        for item in archive
        if item.get("url")
    }

    selected = []
    selected_urls = set()

    # 1) New/current discovery always gets first priority.
    for item in sorted((by_url[u] for u in current_urls if u in by_url), key=document_order):
        selected.append(item)
        selected_urls.add(item.get("url", ""))

    # 2) Patch 33: Priority recheck — high-value unprocessed documents jump
    #    the rotating queue so they are never starved by less useful items.
    priority_docs = select_priority_documents(archive, processed, selected_urls)
    for item in priority_docs:
        url = item.get("url", "")
        if url and url not in selected_urls:
            selected.append(item)
            selected_urls.add(url)
    if priority_docs:
        print(
            f"[Patch 33] Priority recheck: {len(priority_docs)} high-value "
            "unprocessed documents added to selection",
            flush=True,
        )

    # 3) Build unresolved historical pool only.
    historical = []
    for item in archive:
        url = item.get("url", "")
        if not url or url in current_urls:
            continue

        status = processed.get(url, "")

        # Never waste time reprocessing stable classifications on each run.
        if status in STABLE_SKIP_STATES:
            continue

        # Revisit unresolved states and legacy/unclassified URLs.
        if status in RECHECKABLE_STATES or not status:
            historical.append(item)

    historical.sort(key=lambda item: item.get("url", ""))

    # 4) Rotate through the historical pool so the same first 30 do not
    # starve the rest of the archive.
    if historical:
        cursor = int(state.get("historical_recheck_cursor", 0) or 0)
        cursor %= len(historical)

        take = min(MAX_HISTORICAL_RECHECK, len(historical))

        for offset in range(take):
            item = historical[(cursor + offset) % len(historical)]
            url = item.get("url", "")
            if url and url not in selected_urls:
                selected.append(item)
                selected_urls.add(url)

        state["historical_recheck_cursor"] = (cursor + take) % len(historical)
    else:
        state["historical_recheck_cursor"] = 0

    return selected, len(historical)



def _apply_known_dates(pending_rows, known=None, report=None):
    """Fill a MISSING qualification or payment date from known_dates.json.

    That file is a third-party table (TRW Stockbrokers), not an official filing, so a date taken from it:
    - is used only when exactly one entry has the same ticker, currency and amount AND belongs to the same financial period as the row
      (the row's own dates, or else its source document's date, must be close to the entry's dates, the same rule as every other donor);
    - is recorded as an unverified field, so the event cannot publish automatically until an official notice confirms it;
    - never overwrites a date the document itself gave. When the table disagrees with such a date it is counted as a conflict.
    `report` (a dict) receives the counts so a run can state how many events relied on the table."""
    from .reconcile import period_compatible, mark_unverified
    from types import SimpleNamespace
    report = report if report is not None else {}
    report.update(filled_fields=0, events_filled=0, conflicts=0, ambiguous=0, rejected_other_period=0)
    if known is None:
        if not KNOWN_DATES_FILE.exists():
            return pending_rows
        try:
            known = json.loads(KNOWN_DATES_FILE.read_text(encoding="utf-8"))
        except Exception:
            return pending_rows

    for row in pending_rows:
        ticker = (row.get("ticker") or "").upper().strip()
        if ticker not in known or ticker.startswith("_"):
            continue
        dps = float(row.get("dividend_per_share") or 0)
        currency = (row.get("currency") or "NGN").upper()
        same = [e for e in known[ticker] if abs(float(e.get("dividend_per_share", 0)) - dps) <= 0.001 and e.get("currency", "NGN").upper() == currency]
        ok = [e for e in same if period_compatible(row, e)]
        if same and not ok:
            report["rejected_other_period"] += 1
        if len(ok) > 1:
            report["ambiguous"] += 1
            continue
        if not ok:
            continue
        entry = ok[0]
        filled = []
        for field in ("qualification_date", "payment_date"):
            theirs = entry.get(field)
            if not theirs:
                continue
            if not row.get(field):
                row[field] = theirs
                filled.append(field)
            elif row[field] != theirs:
                report["conflicts"] += 1
        if filled:
            carrier = SimpleNamespace(unverified=row.get("unverified") or [], confidence=row.get("confidence", ""))
            for field in filled:
                mark_unverified(carrier, field, "filled from the third-party TRW table (known_dates.json); needs an official notice")
            row["unverified"] = carrier.unverified
            row["confidence"] = "review"
            report["filled_fields"] += len(filled)
            report["events_filled"] += 1
    if report["events_filled"] or report["conflicts"] or report["rejected_other_period"]:
        print(f"[KnownDates] events relying on the table: {report['events_filled']} ({report['filled_fields']} fields); conflicts with a document date: "
              f"{report['conflicts']}; entries rejected for another period: {report['rejected_other_period']}; ambiguous: {report['ambiguous']}", flush=True)
    return pending_rows


def main():
    state = load_state()
    processed = state.setdefault("processed", {})

    # Normal live discovery remains unchanged.
    current_discovered = discover_official_pdfs()

    old_archive = load_json(ARCHIVE, [])

    # Patch 31 / 56: one-time historical backfills, one per year.
    # Each year is swept once, then marked completed in collector_state.json.
    # To go further back, add a year to BACKFILL_YEARS in collector/backfill.py.
    backfill_discovered = []

    known_urls = {
        item.get("url", "")
        for item in old_archive
        if isinstance(item, dict) and item.get("url")
    }

    for backfill_year in BACKFILL_YEARS:
        flag = f"backfill_{backfill_year}_completed"

        if state.get(flag):
            print(
                f"[Backfill {backfill_year}] already completed — skipping sweep",
                flush=True,
            )
            continue

        try:
            found, backfill_stats = discover_year_backfill(
                backfill_year, known_urls
            )

            state[flag] = True
            state[f"backfill_{backfill_year}_candidates_added"] = len(found)
            state[f"backfill_{backfill_year}_stats"] = backfill_stats
            backfill_discovered.extend(found)
            known_urls.update(item.get("url", "") for item in found)

            print(
                f"[Backfill {backfill_year}] added {len(found)} "
                "historical candidate PDFs",
                flush=True,
            )

        except Exception as exc:
            # Do not mark completed on failure; next run may retry.
            print(
                f"[Backfill {backfill_year}] failed: {repr(exc)}",
                flush=True,
            )

    # NGX official disclosure API: finds 2024 announcements that the
    # NaijaTicker pages (recent months only) cannot reach. Runs once.
    ngx_flag = "ngx_api_backfill_2024_completed"

    if state.get(ngx_flag):
        print(
            "[NGX-API 2024] already completed \u2014 skipping sweep",
            flush=True,
        )
    else:
        try:
            found, ngx_stats = discover_ngx_api_backfill("2024", known_urls)

            state[ngx_flag] = True
            state["ngx_api_backfill_2024_candidates_added"] = len(found)
            state["ngx_api_backfill_2024_stats"] = ngx_stats
            backfill_discovered.extend(found)
            known_urls.update(item.get("url", "") for item in found)

            print(
                f"[NGX-API 2024] added {len(found)} "
                "historical candidate PDFs",
                flush=True,
            )

        except Exception as exc:
            # Do not mark completed on failure; next run may retry.
            print(f"[NGX-API 2024] failed: {repr(exc)}", flush=True)

    # Merge live + historical discoveries into the persistent archive.
    all_new_discovered = current_discovered + backfill_discovered
    archive = merge_archive(old_archive, all_new_discovered)
    save_json(ARCHIVE, archive)

    # Prioritize a bounded slice of backfill documents immediately.
    priority_backfill = backfill_discovered[:MAX_BACKFILL_PROCESS_PER_RUN]
    selection_discovered = current_discovered + priority_backfill

    if priority_backfill:
        print(
            f"[Backfill] prioritizing {len(priority_backfill)} "
            "historical documents this run",
            flush=True,
        )

    discovered, historical_recheck_pool = select_documents_for_run(
        archive,
        selection_discovered,
        processed,
        state,
    )

    existing_pending = read_csv(PENDING_FEED)
    # Entitlements without a payment day are worked out again from the documents on every run, so the old rows are not carried along.
    existing_published = [r for r in read_csv(FEED) if r.get("payment_date")]

    prior_review_items = load_json(ROOT / "review_queue.json", [])
    prior_review_evidence = [
        item.get("parsed")
        for item in prior_review_items
        if isinstance(item, dict) and isinstance(item.get("parsed"), dict)
    ]

    accepted = []
    pending = []
    review = []
    promoted_pending_keys = set()

    rejected_non_dividend = 0
    rejected_statement_noise = 0
    rejected_non_actionable = 0
    priority_recheck_count = 0
    pending_omitted_from_review = 0
    inspected = 0
    dividend_candidates = 0
    reconciled_events = 0
    cross_document_reconciliations = 0
    agm_rows_demoted = 0
    tiny_amount_rows_held = 0
    gap_suspect_rows_held = 0

    from .assemble import assemble, document_labels, held_list, load as load_readings, make_reading, save as save_readings, says_update
    readings = load_readings()

    if os.environ.get("REBUILD_FROZEN") != "1" and os.environ.get("DISCOVER_GAPS") == "1":
        from .gap_discovery import discover_for_gaps
        discovered = list(discovered) + discover_for_gaps(set(readings) | {i["url"] for i in discovered} | {u for u, st in processed.items() if st == "not_dividend"})

    for item in discovered:
        url = item["url"]
        title = item.get("title", "")

        if is_high_value_unprocessed(item, processed):
            priority_recheck_count += 1

        if item.get("source") != "exchange_list_gap" and title_is_strongly_irrelevant(title, url):
            rejected_non_dividend += 1
            continue

        if processed.get(url) in STABLE_SKIP_STATES and url not in {
            item.get("url", "") for item in current_discovered
        }:
            continue

        try:
            text = compact(download_pdf_text(url))
            inspected += 1

            if not has_dividend_evidence(text):
                rejected_non_dividend += 1
                processed[url] = "not_dividend"
                continue

            dividend_candidates += 1

            provisional = parse_dividend_pdf(
                text=text,
                source_url=url,
                source_title=title,
                ticker="",
            )

            from .identify import recognise
            provisional.ticker = recognise(provisional.company, title, text, item.get("ticker"))

            from .revisions import about_dividend, is_revision_notice, record_notice
            if is_revision_notice(title, provisional.dividend_per_share) and about_dividend(title, text):
                # A change, postponement or cancellation notice: read it, store what it says, and apply it to the event it is about.
                readings[url] = make_reading(provisional, record_notice(url, title, provisional.ticker, text))
                if item.get("filed"): readings[url]["filed"] = item["filed"][:10]
                processed[url] = "revision"
                continue

            # What this document says by itself, before anything is borrowed. The dividends are built from these records only (collector.assemble).
            readings[url] = make_reading(provisional)
            if says_update(text): readings[url]["says_update"] = True
            if item.get("filed"): readings[url]["filed"] = item["filed"][:10]

            if is_obvious_statement_noise(title, provisional, text):
                rejected_statement_noise += 1
                processed[url] = "statement_noise"
                continue

            _trace = [k for k in (os.environ.get("TRACE_DOCS") or "").split(",") if k and k in url]
            if _trace:
                print(f"TRACE {url.split('/')[-1][:60]} parsed amount={provisional.dividend_per_share} type={provisional.dividend_type} qual={provisional.qualification_date} pay={provisional.payment_date} conf={provisional.confidence}", flush=True)

            matched_pending = find_pending_match(provisional, existing_pending + pending)

            if matched_pending:
                provisional = enrich_from_pending(provisional, matched_pending)
                if _trace:
                    print(f"TRACE   enriched from pending {matched_pending.get('event_id')} {matched_pending.get('dividend_per_share')} {matched_pending.get('qualification_date')} -> amount={provisional.dividend_per_share}", flush=True)

            evidence_rows = (
                existing_pending
                + pending
                + existing_published
                + accepted
                + prior_review_evidence
            )

            provisional, cross_match, corroborated = reconcile_evidence(
                provisional,
                evidence_rows,
                title,
                url,
            )

            if cross_match:
                cross_document_reconciliations += 1
                if _trace:
                    print(f"TRACE   reconciled with {cross_match.get('event_id')} {cross_match.get('dividend_per_share')} {cross_match.get('qualification_date')} {(cross_match.get('source_url') or '').split('/')[-1][:40]} -> amount={provisional.dividend_per_share}", flush=True)

            # A lower-quality AGM/financial-statement source can become
            # publishable only when independently corroborated by stronger
            # official evidence.
            if corroborated and not getattr(provisional, "unverified", None) and provisional.confidence in {
                "source_review",
                "medium",
                "review",
            }:
                provisional.confidence = "high"

            provisional.event_id = make_event_id(
                provisional.ticker,
                provisional.company,
                provisional.qualification_date,
                provisional.payment_date,
                provisional.dividend_per_share,
                provisional.dividend_type,
            )

            # Patch 17: reconciliation may have completed an event that the
            # original PDF marked "review". Recalculate confidence now.
            provisional = refresh_confidence(provisional)

            errors = validate_event(provisional)

            current_evidence_rows = (
                existing_pending
                + pending
                + existing_published
                + accepted
                + prior_review_evidence
            )

            # Patch 26 hard floor:
            # Any NGN payout below N0.01 can never auto-publish.
            hard_floor_hold = below_ngn_hard_floor(provisional)

            if hard_floor_hold:
                provisional.confidence = "review"
                tiny_amount_rows_held += 1

            # An implausible qualification-to-payment gap usually means two
            # filings were merged into one event (see
            # qualification_payment_gap_suspect). Hold it back from
            # auto-publishing rather than rejecting it outright — the amount
            # and payment date can still be correct even when one date isn't.
            gap_suspect = qualification_payment_gap_suspect(provisional)

            if gap_suspect:
                provisional.confidence = "review"
                gap_suspect_rows_held += 1

            if provisional.confidence == "high" and not errors and not getattr(provisional, "unverified", None):
                accepted.append(provisional.to_dict())
                processed[url] = "accepted"

                if matched_pending:
                    promoted_pending_keys.add(pending_key(matched_pending))
                    reconciled_events += 1

            elif (
                provisional.ticker
                and provisional.dividend_per_share > 0
                and provisional.dividend_type
            ):
                # Genuine but incomplete dividends belong in the pending feed,
                # not in the manual review queue as well.
                pending.append(provisional.to_dict())
                pending_omitted_from_review += 1
                processed[url] = "pending"

            elif is_non_actionable_review_noise(title, provisional):
                rejected_non_actionable += 1
                processed[url] = "non_actionable_noise"

            else:
                review.append({
                    "url": url,
                    "title": title,
                    "reason_codes": review_reason_codes(provisional, errors),
                    "errors": errors,
                    "parsed": provisional.to_dict(),
                    "classification": "review",
                    "matched_existing_pending": bool(matched_pending),
                })

                processed[url] = "review"

        except Exception as exc:
            review.append({
                "url": url,
                "title": title,
                "reason_codes": ["processing_error"],
                "errors": [repr(exc)],
                "classification": "error",
            })
            processed[url] = "error"

    # Retain unresolved review items until a recheck changes their state.
    seen_review_urls = {item.get("url", "") for item in review}
    review_items_carried_over = 0
    for item in prior_review_items:
        if not isinstance(item, dict):
            continue
        url = item.get("url", "")
        if url and url not in seen_review_urls and processed.get(url) in {"review", "error"}:
            review.append(item)
            seen_review_urls.add(url)
            review_items_carried_over += 1
    if review_items_carried_over:
        print(f"Review items carried over from earlier runs: {review_items_carried_over}", flush=True)

    evidence_for_existing = (
        existing_pending + pending + accepted + prior_review_evidence
    )

    safe_existing = existing_published
    demoted_agm_rows = []
    agm_rows_demoted = 0
    

    safe_after_tiny = []
    demoted_tiny_rows = []
    # Rows already published with an implausible qualification-to-payment
    # gap are NOT removed from the feed here. A payment can be genuinely
    # confirmed (received, reconciled against a bank statement) while its
    # qualification date is the one wrong field — pulling the whole row back
    # to pending would delete a verified payment from the feed to fix an
    # unrelated date, which is worse than the problem it solves. Instead
    # these are only surfaced in the quality report below (see
    # existing_gap_suspect_rows) so a human can correct the specific field.
    # The forward-looking gate above (gap_suspect_rows_held) is what stops
    # new events with this problem from reaching the feed in the first place.
    existing_gap_suspect_rows = []

    for row in safe_existing:
        currency = (row.get("currency") or "NGN").upper().strip()
        try:
            amount = float(row.get("dividend_per_share") or 0)
        except Exception:
            amount = 0.0

        # Patch 26 hard floor applies to existing published rows too.
        if currency == "NGN" and 0 <= amount < 0.01:
            demoted = dict(row)
            demoted["confidence"] = "review"
            demoted["hold_reason"] = f"sub_1kobo_ngn:{amount}"
            demoted_tiny_rows.append(demoted)
            continue

        safe_after_tiny.append(row)

        gap_row = SimpleNamespace(
            qualification_date=row.get("qualification_date"),
            payment_date=row.get("payment_date"),
        )
        if qualification_payment_gap_suspect(gap_row):
            qd = row.get("qualification_date")
            pd = row.get("payment_date")
            gap_days = (date.fromisoformat(pd) - date.fromisoformat(qd)).days
            existing_gap_suspect_rows.append({
                "event_id": row.get("event_id"),
                "ticker": row.get("ticker"),
                "qualification_date": qd,
                "payment_date": pd,
                "gap_days": gap_days,
            })

    tiny_amount_rows_held += len(demoted_tiny_rows)

    # Preserve questionable evidence in pending rather than deleting it.
    pending.extend(demoted_agm_rows)
    pending.extend(demoted_tiny_rows)

    # Patch 32: resolve complementary/duplicate pending evidence already in
    # the archive. Promotion requires independent official PDFs, matching
    # ticker/amount/type, non-conflicting fields, complete qualification and
    # payment dates, strong-source corroboration, and all existing safety rules.
    # Patch 49: update known_dates.json from TRW dividend table (runs once per pipeline execution)
    _trw_debug = {}
    update_known_dates_from_trw(_trw_debug)
    from .symbol_changes import update_ticker_renames
    update_ticker_renames(_trw_debug)

    # Patch 48: self-healing — fill missing dates from archive evidence
    all_pending_before_heal = existing_pending + pending
    all_pending_before_heal, healed_count = fill_missing_dates_from_archive(
        all_pending_before_heal, evidence_for_existing
    )
    if healed_count:
        print(f"[SelfHeal] Filled missing dates for {healed_count} pending events", flush=True)

    # Patch 47: fill known dates from curated known_dates.json
    all_pending_healed = _apply_known_dates(all_pending_before_heal)

    resolved_pending, unresolved_pending, pending_resolution_stats = (
        resolve_pending_events(
            all_pending_healed,
            published_rows=safe_after_tiny + accepted,
        )
    )

    for row in resolved_pending:
        row["event_id"] = make_event_id(
            row.get("ticker", ""),
            row.get("company", ""),
            row.get("qualification_date", ""),
            row.get("payment_date", ""),
            row.get("dividend_per_share", 0),
            row.get("dividend_type", ""),
        )

    accepted.extend(resolved_pending)

    merged = merge_events(safe_after_tiny, accepted)

    # Patch 17: different official PDFs can describe the same corporate action.
    # Collapse them into one published dividend event.
    before_dedupe = len(merged)
    # Build the dividends from the full set of document readings, independent of reading order. Records from before readings were kept stay as they are,
    # unless a reading now covers the same issuer, currency and qualification or payment date.
    save_readings(readings)
    # One company, one symbol: papers filed under an old symbol and a new one are about the same dividend.
    from .symbol_changes import canonical_ticker
    _papers = [dict(r, ticker=canonical_ticker(r["ticker"]) or r["ticker"]) for r in readings.values()]
    _published, _held = assemble(_papers)
    # The exchange's own list settles what the documents leave open. A dividend whose amount and register day are official but whose payment day is not goes to its own file:
    # the published feed keeps its contract that every row can be paid on a stated day.
    from .official_check import exchange_state, settle
    _done, _waiting, _held = settle(_papers, _published, _held, open_days=None, since=ENTITLEMENTS_SINCE)
    for e in _done + _waiting: e["event_id"] = make_event_id(e["ticker"], e["company"], e["qualification_date"], e["payment_date"], e["dividend_per_share"], e["dividend_type"])
    _published = _published + _done
    _known = {(t, r["currency"], d) for r in readings.values() for t in (r["ticker"], canonical_ticker(r["ticker"])) for d in (r["qualification_date"], r["payment_date"]) if d}

    def _legacy(row):
        return (row.get("source_url") not in readings and not any(
            ((row.get("ticker") or "").upper(), (row.get("currency") or "").upper(), row.get(f)) in _known for f in ("qualification_date", "payment_date")))
    merged = [r for r in merged if _legacy(r)] + _published
    unresolved_pending = [r for r in unresolved_pending if _legacy(r)]
    print(f"[Assemble] readings={len(readings)} published={len(_published)} held={len(_held)}", flush=True)
    merged = dedupe_published_events(merged)
    merged, rejected_rows = finalize_published_rows(merged)
    published_duplicates_removed = before_dedupe - len(merged)
    
    # Patch 34: final integrity gate before publishing the buyer-facing feed.
    feed_errors, feed_warnings = validate_published_feed(merged)

    feed_quality = quality_report(
        merged,
        feed_errors,
        feed_warnings,
        duplicates_removed=published_duplicates_removed,
    )
    # Surfaced for a human to correct the specific field — these rows stay
    # published (see existing_gap_suspect_rows above for why).
    feed_quality["published_rows_with_suspect_qualification_gap"] = (
        existing_gap_suspect_rows
    )
    save_json(ROOT / "feed_quality.json", feed_quality)

    if existing_gap_suspect_rows:
        print(
            f"[Patch 34] {len(existing_gap_suspect_rows)} published row(s) have an "
            f"implausible qualification-to-payment gap (>{QUALIFICATION_TO_PAYMENT_GAP_LIMIT_DAYS}d) "
            "and are listed in feed_quality.json for manual correction. "
            "They remain published.",
            flush=True,
        )

    if feed_errors:
        print("[Patch 34] FEED INTEGRITY: FAIL", flush=True)

        for error in feed_errors:
            print(f"[Patch 34] ERROR: {error}", flush=True)

        raise RuntimeError(
            f"Patch 34 blocked publication: "
            f"{len(feed_errors)} feed integrity error(s)"
        )

    print(
        f"[Patch 34] FEED INTEGRITY: PASS | "
        f"rows={len(merged)} "
        f"duplicates_removed={published_duplicates_removed} "
        f"warnings={len(feed_warnings)}",
        flush=True,
    )

    for warning in feed_warnings:
        print(f"[Patch 34] WARNING: {warning}", flush=True)
    
    # Identity gate: one active revision per dividend series, ambiguous pairs listed for review
    from .series_gate import enforce
    merged, series_dropped, series_pairs = enforce(
        merged, DOCS / "dividend_series.csv", today=datetime.now(timezone.utc).date().isoformat(),
        collisions_path=DOCS / "dividend_collisions.csv", superseded_path=DOCS / "dividend_superseded.csv")
    print(f"[Series] one active revision per series: superseded_rows_removed={len(series_dropped)} collisions_for_review={len(series_pairs)}", flush=True)

    from .entitlements import link_papers, rows_without_payment_day, write as write_side_files
    entitled = rows_without_payment_day(_waiting, merged)
    print(f"[Entitlements] payment date not confirmed: {len(entitled)}", flush=True)
    # The link beside each dividend opens the paper that bears out what is shown. Done last, so that no decision depends on it.
    merged, entitled = link_papers(merged, _papers), link_papers(entitled, _papers)
    write_csv(FEED, merged + entitled)
    write_html(DOCS / "index.html", merged + entitled)

    # Every dividend that waits is listed, whatever order the documents were read in. Only rows from before readings were kept go through the old clean-up.
    for row in rejected_rows:
        if not row.get("unverified"): row["unverified"] = [f"feed: {row.get('resolution') or 'left out of the feed'}"]
    merged_pending = held_list(merge_pending([], unresolved_pending, promoted_keys=promoted_pending_keys), rejected_rows, _held)
    labels = document_labels(readings, _published, _held + rejected_rows, lambda r: is_non_actionable_review_noise(r.get("source_title") or "", SimpleNamespace(**r)))
    for url, label in labels.items():
        if processed.get(url) in {"accepted", "pending", "review", "non_actionable_noise"}: processed[url] = label
    noted = {i.get("url"): i for i in review if isinstance(i, dict)}
    review = sorted(({"url": u, "title": readings[u].get("source_title", ""), "reason_codes": review_reason_codes(SimpleNamespace(**{"registrar": "", **readings[u]}), []), "errors": [], "parsed": readings[u], "classification": "review"}
                     if u in labels else i for u, i in {**noted, **{u: None for u, l in labels.items() if processed.get(u) == "review"}}.items() if u not in labels or processed.get(u) == "review"), key=lambda i: i.get("url") or "")
    write_csv(PENDING_FEED, merged_pending, with_provenance=True)
    write_side_files(DOCS, merged + entitled, _published + _waiting, exchange_state)

    (ROOT / "review_queue.json").write_text(
        json.dumps(review, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    save_state(state)

    print(f"Visible/current official PDFs found: {len(current_discovered)}")
    print(f"Archived official PDFs total: {len(archive)}")
    print(f"Historical unresolved recheck pool: {historical_recheck_pool}")
    print(f"[Patch 33] Priority high-value documents processed: {priority_recheck_count}")
    print(f"Documents selected for this run: {len(discovered)}")
    print(f"PDFs inspected this run: {inspected}")
    print(f"Rejected as non-dividend: {rejected_non_dividend}")
    print(f"Rejected financial-statement noise: {rejected_statement_noise}")
    print(f"Rejected non-actionable review noise: {rejected_non_actionable}")
    print(f"Dividend candidates after PDF inspection: {dividend_candidates}")
    print(f"Pending dividends reconciled/promoted: {reconciled_events}")
    print(f"Cross-document reconciliations: {cross_document_reconciliations}")
    print(f"Uncorroborated AGM rows demoted from published: {agm_rows_demoted}")
    print(f"Sub-1-kobo NGN rows held/demoted: {tiny_amount_rows_held}")
    print(f"Rows held for implausible qualification-to-payment gap: {gap_suspect_rows_held}")
    print(
        "Pending resolver: "
        f"promoted={pending_resolution_stats['promoted']} "
        f"stale_published_removed="
        f"{pending_resolution_stats['stale_published_duplicates_removed']} "
        f"conflicts={pending_resolution_stats['blocked_conflict']} "
        f"incomplete={pending_resolution_stats['blocked_incomplete']} "
        f"single_source={pending_resolution_stats['blocked_single_source']} "
        f"safety_holds={pending_resolution_stats['blocked_safety']}"
    )
    print(f"Published new complete events: {len(accepted)}")
    print(f"Published duplicate events removed: {published_duplicates_removed}")
    print(f"New pending dividend events: {len(pending)}")
    print(f"Pending items omitted from manual review: {pending_omitted_from_review}")
    print(f"Pending feed total: {len(merged_pending)}")
    print(f"Manual review/error items: {len(review)}")
    print(f"Published feed total: {len(merged)}")

if __name__ == "__main__":
    main()
