"""Build every dividend from what each official document says on its own.

The collector used to build a dividend one document at a time, copying details from whatever it had already stored, so the order in which documents were
read could change a date or a status. Here each document is first recorded exactly as it reads by itself (a "reading"). The dividends are then built from
the whole set in one step. The set is sorted before anything happens and no rule looks at arrival order, so the same documents always give the same
dividends. When official documents disagree and nothing in them settles it, the dividend is held, every time, with the reason.

No rule here knows any company, document number or amount.
"""
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from .reconcile import document_date, flagged_fields, is_shareholder_approval

READINGS = Path(__file__).resolve().parents[1] / "data" / "document_readings.json"
KEEP = ("ticker", "company", "dividend_per_share", "currency", "dividend_type", "qualification_date", "payment_date", "closure_date", "announcement_date",
        "registrar", "status", "source_url", "source_title", "confidence")
GENERIC = {"", "dividend", "distribution"}
# How far an amended date may move while two documents still describe the same dividend. Quarterly payers repeat the same amount about 90 days apart.
SAME_EVENT_DAYS = 45
AMENDS = re.compile(r"(?i)\b(?:amend\w*|revis\w*|re-?schedul\w*|postpone\w*|chang\w*|correct\w*|corrigend\w*|updat\w*|adjourn\w*)\b")
NOT_AMENDS = re.compile(r"(?i)change of (?:name|address|registrar|auditor)|change in (?:shareholding|directorate)")

# The paper itself says it replaces an earlier one: "Updated Corporate Actions Announcement", "Updates on the AGM and Payment Dates". Only its opening counts; further down such words are about something else.
SAYS_UPDATE = re.compile(r"(?i)\b(?:updated|amended|revised|corrected)\s+(?:\w+\s+){0,3}(?:announcement|notice|disclosure|corporate\s+actions?)\b|\b(?:updates?|changes?|amendments?|revisions?|corrections?)\s+(?:on|to|of|in)\s+(?:\w+\W+){0,6}?(?:payment|qualification|closure|record)\s+dates?\b")


MEETING_NOTICE = re.compile(r"(?i)\bnotices?\s+of\s+(?:\d{4}\s+|the\s+)?(?:annual\s+general|a\.?g\.?m|extra)")
def says_update(text): return bool(SAYS_UPDATE.search(re.sub(r"\s+", " ", text or "").strip()[:300]))


# ---- readings -----------------------------------------------------------------------------------------------------------------------------------
def make_reading(event, revision=None):
    """What one document states by itself. Must be called before anything is borrowed from another record."""
    r = {k: getattr(event, k, "") or "" for k in KEEP}
    r["dividend_per_share"] = float(getattr(event, "dividend_per_share", 0) or 0)
    r["unverified"] = sorted(set(str(u) for u in (getattr(event, "unverified", None) or [])))
    if revision:
        r["revision"] = dict(revision)
        if revision.get("new_payment"): r["payment_date"] = revision["new_payment"]
    return r


def is_useful(r):
    return bool(r["ticker"]) and (r["dividend_per_share"] > 0 or r["qualification_date"] or r["payment_date"] or r.get("revision"))


def load(path=None):
    p = path or READINGS
    return json.loads(p.read_text()) if p.exists() else {}


def save(readings, path=None):
    p = path or READINGS
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(readings, indent=0, sort_keys=True))


# ---- helpers ------------------------------------------------------------------------------------------------------------------------------------
def _d(v):
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        return None


def _title(r):
    return re.sub(r"[_\-]+", " ", r.get("source_title") or "")


def doc_day(r):
    """When the document was filed, as far as its own title or text shows (month precision). Never when we read it."""
    return document_date(SimpleNamespace(announcement_date=r.get("announcement_date") or "", source_title=_title(r).strip()))


def _doc_no(r):
    m = re.match(r"(\d{3,6})_", (r.get("source_url") or "").rsplit("/", 1)[-1])
    return int(m.group(1)) if m else None


def later(a, b):
    """True/False when it is known which document was filed later, None when it is not."""
    na, nb = _doc_no(a), _doc_no(b)
    if na is not None and nb is not None and na != nb: return na > nb
    da, db = doc_day(a), doc_day(b)
    if da and db and da != db: return da > db
    fa, fb = _d(a.get("filed")), _d(b.get("filed"))      # the day the exchange's library received it; only the historical readings carry it
    if fa and fb and fa != fb: return fa > fb
    return None


def is_amendment(r):
    t = _title(r)
    return bool(r.get("revision") or r.get("says_update") or (AMENDS.search(t) and not NOT_AMENDS.search(t)))


def _specific(r):
    t = (r.get("dividend_type") or "").lower().strip()
    return "" if t in GENERIC else t


def _types_ok(a, b):
    x, y = _specific(a), _specific(b)
    return not x or not y or x == y


def _gap(a, b, f):
    x, y = _d(a.get(f)), _d(b.get(f))
    return abs((x - y).days) if x and y else None


def _same_event(a, b):
    """Two documents that both state an amount describe one dividend: same amount and currency, compatible type, and dates that belong together."""
    if abs(a["dividend_per_share"] - b["dividend_per_share"]) > 1e-6 or a["currency"] != b["currency"] or not _types_ok(a, b): return False
    q, p = _gap(a, b, "qualification_date"), _gap(a, b, "payment_date")
    if q is None and p is None: return False     # one gives only a qualification date and the other only a payment date: see _join_halves
    if q == 0 or p == 0: return True     # same amount and one identical date; a far-off other date is a misprint or a conflict, and settle_date weighs it
    return all(g is None or g <= SAME_EVENT_DAYS for g in (q, p))


def _fits_undated(r, cluster):
    """Minutes that approve an amount without repeating a date belong to the one dividend whose dates surround their month."""
    day = doc_day(r)
    if not day: return False
    qs = [_d(x["qualification_date"]) for x in cluster if _d(x["qualification_date"])]
    ps = [_d(x["payment_date"]) for x in cluster if _d(x["payment_date"])]
    lo, hi = min(qs + ps, default=None), max(ps + qs, default=None)
    return bool(lo) and (day - lo).days >= -60 and (day - hi).days <= 45


def _groups(rows):
    left, out = list(rows), []
    while left:
        group, queue = [], [left.pop(0)]
        while queue:
            x = queue.pop()
            group.append(x)
            near = [y for y in left if _same_event(x, y)]
            left = [y for y in left if not any(y is n for n in near)]
            queue += near
        out.append(group)
    return out


def _join_halves(clusters):
    """One document states only the qualification date and another only the payment date. They are one dividend when each fits the other and nothing else."""
    def dates(c, f): return [_d(r[f]) for r in c if _d(r[f])]
    heads = [i for i, c in enumerate(clusters) if dates(c, "qualification_date") and not dates(c, "payment_date")]
    tails = [i for i, c in enumerate(clusters) if dates(c, "payment_date") and not dates(c, "qualification_date")]
    def fits(i, j):
        a, b = clusters[i], clusters[j]
        return (abs(a[0]["dividend_per_share"] - b[0]["dividend_per_share"]) <= 1e-6 and a[0]["currency"] == b[0]["currency"] and all(_types_ok(x, y) for x in a for y in b)
                and all(1 <= (p - q).days <= 75 for q in dates(a, "qualification_date") for p in dates(b, "payment_date")))
    gone = set()
    for i in heads:
        mine = [j for j in tails if fits(i, j)]
        if len(mine) == 1 and [k for k in heads if fits(k, mine[0])] == [i]:
            clusters[i] = clusters[i] + clusters[mine[0]]; gone.add(mine[0])
    return [c for i, c in enumerate(clusters) if i not in gone]


def _possible(field, value, cluster):
    """Can this date stand next to any date of the other kind that the documents state? A payment on or before the qualification date cannot."""
    other = "payment_date" if field == "qualification_date" else "qualification_date"
    v, partners = _d(value), [_d(r[other]) for r in cluster if _d(r.get(other)) and other not in flagged_fields(r)]
    if not v or not partners: return True
    return any(1 <= ((w - v) if field == "qualification_date" else (v - w)).days <= 150 for w in partners)


# ---- one dividend -------------------------------------------------------------------------------------------------------------------------------
def settle_date(field, cluster, others=()):
    """(value, reason-held). A date stands when every document that states it agrees, or when an amendment replaced the earlier one and nothing filed
    later says otherwise. Otherwise the documents are in conflict and nobody guesses."""
    said = [r for r in cluster if r.get(field) and field not in flagged_fields(r)]
    values = sorted({r[field] for r in said})
    if not values:
        flagged = sorted({r[field] for r in cluster if r.get(field)})
        return (flagged[0] if len(flagged) == 1 else ""), f"{field}: no document states it without a warning"
    if len(values) == 1: return values[0], ""
    # A misprint such as last year's date, or a payment date read as the qualification date, does not compete with a date that is possible.
    can = [v for v in values if _possible(field, v, cluster)]
    if can and len(can) < len(values):
        values, said = can, [r for r in said if r[field] in can]
        if len(values) == 1: return values[0], ""
    amendments = [r for r in said if is_amendment(r)]
    for v in values:
        backing = [r for r in amendments if r[field] == v]
        if any(all(later(b, o) is True for o in said if o[field] != v) for b in backing): return v, ""
        # Terms the shareholders approved and a second document repeats, both filed after every document that says otherwise, replace the earlier terms.
        # An approval on its own does not: minutes contain slips too.
        backing = [r for r in said if r[field] == v]
        newer = [b for b in backing if all(later(b, o) is True for o in said if o[field] != v)]
        if len({b["source_url"] for b in newer}) >= 2 and any(is_shareholder_approval(b) for b in newer): return v, ""
        # A payment day moves with the meeting. The day on which two later papers agree replaces the first one; so does the day in the notice of the very meeting that approves the dividend, filed before that day.
        # Only when the papers speak of one register day, give or take a holiday; one later paper of another kind could be the slip.
        if field == "payment_date" and newer:
            about = sorted(x for x in (_d(r.get("qualification_date")) for r in said) if x)
            if about and (about[-1] - about[0]).days > 4: continue
            # A later paper about the same money that gives another day stands against it, even when one of its other dates is misprinted and it was therefore not counted with these.
            if any(r.get("payment_date") and r["payment_date"] != v and r["dividend_per_share"] == c and abs((_d(r["payment_date"]) - _d(v)).days) <= 45 and all(later(r, b) is True for b in newer) for r in others for c in {x["dividend_per_share"] for x in cluster if x["dividend_per_share"] > 0}): continue
            if len({b["source_url"] for b in newer}) >= 2 or any(MEETING_NOTICE.search(_title(b)) and _d(b.get("filed")) and _d(b["filed"]) <= _d(v) for b in newer): return v, ""
    names = "; ".join(f"{v} ({', '.join(sorted((r['source_url'] or '').rsplit('/', 1)[-1][:24] for r in said if r[field] == v))})" for v in values)
    return "", f"{field}: official documents disagree: {names}"


def settle_status(cluster):
    if any((r.get("status") or "").lower() == "cancelled" or (r.get("revision") or {}).get("cancelled") for r in cluster): return "cancelled"
    if any(is_shareholder_approval(r) for r in cluster): return "declared"
    labels = {(r.get("status") or "").lower() for r in cluster if r["dividend_per_share"] > 0}
    if "proposed" in labels: return "proposed"
    # Without "proposed" wording the reader says "declared". That is right for an interim, which the board declares; a final dividend waits for the shareholders.
    kinds = {_specific(r) for r in cluster if r["dividend_per_share"] > 0} - {""}
    if any(k.startswith("final") for k in kinds): return "proposed"
    return "declared"


def _tier(r):
    from .pending_resolver import _get_tier
    return _get_tier(r)


def build(cluster, others=()):
    """One dividend and the reasons, if any, to hold it."""
    cluster = sorted(cluster, key=lambda r: r["source_url"])
    stating = [r for r in cluster if r["dividend_per_share"] > 0]
    clear = [r for r in stating if "dividend_per_share" not in flagged_fields(r)]
    why = []
    if not clear:
        why += sorted({u for r in stating for u in r["unverified"] if u.startswith("dividend_per_share")}) or ["dividend_per_share: no document states it clearly"]
    lead = sorted(clear or stating, key=lambda r: (is_shareholder_approval(r) is False, _tier(r), _doc_no(r) or 10 ** 9, r["source_url"]))[0]
    out = {k: lead.get(k, "") for k in KEEP}
    for f in ("qualification_date", "payment_date"):
        out[f], reason = settle_date(f, cluster, others)
        if reason: why.append(reason)
    kinds = sorted({_specific(r) for r in stating} - {""})     # a notice without an amount often mentions an earlier dividend, so its type proves nothing
    out["dividend_type"] = kinds[0] if kinds else ("distribution" if all((r.get("dividend_type") or "") == "distribution" for r in stating) else "dividend")
    for f in ("closure_date", "announcement_date", "registrar"):
        vals = sorted({r[f] for r in cluster if r.get(f)}); out[f] = vals[0] if len(vals) == 1 else ""
    out["status"] = settle_status(cluster)
    if out["status"] == "cancelled": why.append("status: a document cancels this dividend")
    q, p = _d(out["qualification_date"]), _d(out["payment_date"])
    together = {r["source_url"] for r in cluster if r.get("qualification_date") == out["qualification_date"] and r.get("payment_date") == out["payment_date"]
                and not {"qualification_date", "payment_date"} & set(flagged_fields(r))} if q and p else set()
    out["date_evidence"] = "one_document" if together else "linked" if q and p else ""
    # A payment can be delayed for months. A very long wait is accepted when two documents each state both dates; one could be a slip.
    if q and p and not (1 <= (p - q).days <= 150 or (p > q and len(together) >= 2)): why.append(f"qualification_date: {q} is {(p - q).days} days from the payment date {p}")
    best = min(_tier(r) for r in clear) if clear else 9
    # Accounts and meeting notices need a second official document stating the same amount. Minutes in which the shareholders passed it do not.
    weak = bool(clear) and not any(is_shareholder_approval(r) for r in clear) and (best >= 3 or all((r.get("confidence") or "") == "source_review" for r in clear))
    if weak and len({r["source_url"] for r in stating}) < 2: why.append("source: a single accounts or meeting notice; needs a second official document")
    out["confidence"] = "review" if why else ("high" if any(is_shareholder_approval(r) or (r.get("confidence") or "") != "source_review" and _tier(r) < 3 for r in clear) else "medium")
    out["unverified"] = why
    out["documents"] = [r["source_url"] for r in cluster]
    return out


def assemble(readings):
    """(published, held). `readings` may come in any order."""
    from .parse import make_event_id
    from .reconcile import suspicious_tiny_ngn
    rows = sorted((r for r in readings if is_useful(r)), key=lambda r: (r["source_url"], json.dumps(r, sort_keys=True)))
    by = defaultdict(list)
    for r in rows: by[r["ticker"].upper()].append(r)
    published, held = [], []
    for ticker in sorted(by):
        mine = by[ticker]
        dated = [r for r in mine if r["dividend_per_share"] > 0 and (r["qualification_date"] or r["payment_date"])]
        undated = [r for r in mine if r["dividend_per_share"] > 0 and not (r["qualification_date"] or r["payment_date"])]
        silent = [r for r in mine if not r["dividend_per_share"] > 0]
        clusters = _join_halves(_groups(dated))
        extra, doubts = [[] for _ in clusters], [[] for _ in clusters]
        alone = []
        for r in undated:
            fits = [i for i, c in enumerate(clusters) if abs(c[0]["dividend_per_share"] - r["dividend_per_share"]) <= 1e-6 and c[0]["currency"] == r["currency"]
                    and all(_types_ok(r, x) for x in c) and _fits_undated(r, c)]
            (extra[fits[0]] if len(fits) == 1 else alone).append(r)
        for r in silent:      # a notice without an amount adds dates, an amendment or a cancellation, and only to the one dividend it can be about
            fits = []
            for i, c in enumerate(clusters):
                old = (r.get("revision") or {}).get("old_payment")
                exact = any((r["qualification_date"] and r["qualification_date"] == x["qualification_date"]) or (r["payment_date"] and r["payment_date"] == x["payment_date"])
                            or (old and old == x["payment_date"]) for x in c)
                if exact or (r.get("revision") and not old and not r["qualification_date"] and _fits_undated(r, c)): fits.append(i)
            if not fits and (r["qualification_date"] or r["payment_date"]):
                # Dates close to one dividend but equal to none of its dates: this may be the same dividend with other terms, so it must be weighed, not dropped.
                for i, c in enumerate(clusters):
                    gaps = [g for x in c for g in (_gap(r, x, "qualification_date"), _gap(r, x, "payment_date")) if g is not None]
                    if gaps and max(gaps) <= 30 and all(_types_ok(r, x) for x in c): fits.append(i)
            if len(fits) == 1: extra[fits[0]].append(r)
            elif is_amendment(r):      # an amendment or cancellation is never dropped quietly
                for i in fits: doubts[i].append(f"amendment: {r['source_url'].rsplit('/', 1)[-1][:60]} may change this dividend or another one")
        for c, more, doubt in zip(clusters, extra, doubts):
            e = build(c + more, mine)
            e["unverified"] += doubt
            if suspicious_tiny_ngn(e["dividend_per_share"], e["currency"]): e["unverified"].append("dividend_per_share: below one kobo")
            (held if e["unverified"] else published).append(e)
        for r in alone:
            e = build([r]); (held if e["unverified"] else published).append(e)
    from .official_check import disagree
    wrong = disagree(published)
    for i, why in wrong.items(): published[i]["unverified"].append(why)
    held += [published[i] for i in sorted(wrong)]; published = [e for i, e in enumerate(published) if i not in wrong]
    for e in published + held:
        if e["unverified"]: e["confidence"] = "review"
        e["event_id"] = make_event_id(e["ticker"], e["company"], e["qualification_date"], e["payment_date"], e["dividend_per_share"], e["dividend_type"])
    return published, held


# ---- what is listed for checking ----------------------------------------------------------------------------------------------------------------
def held_list(older, rejected, held):
    """Everything waiting for a person, one line per dividend. `older` rows come from before readings were kept; the other two were built from the
    readings. Nothing is left out because another document or another year has the same amount: only an exact repeat, dates included, is dropped."""
    out, seen = [], set()
    for row in list(held) + list(rejected) + list(older):
        k = tuple(str(row.get(f) or "") for f in ("ticker", "currency", "dividend_per_share", "dividend_type", "qualification_date", "payment_date"))
        if not (row.get("qualification_date") or row.get("payment_date")): k += (row.get("source_url") or "",)     # without a date nothing shows they are the same dividend
        if k in seen: continue
        seen.add(k); out.append(row)
    return sorted(out, key=lambda r: (r.get("ticker") or "", str(r.get("payment_date") or r.get("qualification_date") or ""), str(r.get("dividend_per_share")), r.get("dividend_type") or "", r.get("source_url") or ""))


def document_labels(readings, published, waiting, is_noise):
    """What became of each document, told from the finished result: used in a published dividend, in one that waits, or in neither. The label a document
    got while it was being read depended on which documents came before it."""
    used = {u for r in published for u in (r.get("documents") or [r.get("source_url")])}
    held = {u for r in waiting for u in (r.get("documents") or [r.get("source_url")])}
    return {u: "accepted" if u in used else "pending" if u in held else "non_actionable_noise" if is_noise(r) else "review" for u, r in readings.items() if not r.get("revision")}
