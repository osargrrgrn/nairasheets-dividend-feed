"""Read-only shadow collector. Never writes a dividend or changes processed state."""
import argparse
import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from .parse import DATE_TOKEN, date_from_match, parse_dividend_pdf
from .tickers import resolve_ticker

PAY = [
    r"payment date\s*[:–-]?\s*(?P<mode>by|on or around|on the|on|or before)\s+",
    r"declared payable on the\s+",
    r"dividend warrants [^.]{0,100}\d.{0,220}?will be paid via e.mandate on\s+",
    r"pay a dividend of \d+ kobo each on\s+",
]
REGISTER = r"register of (?:members|the bank) (?:as )?at the close of business on\s+"
PERIOD = r"(?:(?:period|year|quarter|months) ended|distribution period)\s*:?\s*"
AMOUNT = (r"\b(?:dividend|distribution) (?:in the sum of |of )?"
          r"(N|₦|NGN)\s*(\d+(?:\.\d+)?)\s*(?:per|for every)\b")

# Other wordings of the same per-share amount seen in real notices. Each must name a naira (or kobo) amount directly tied to "per share/unit"
# or "for every share/unit". An amount found this way only corroborates; it never replaces the parser's amount.
PER = r"(?:per|for every)\s*(?:one\s*)?(?:ordinary\s*)?(?:\d+\s*(?:k|kobo)\s*)?(?:ordinary\s*)?(?:share|unit)"
AMOUNT_NAIRA = r"(?:N|₦|NGN)\s*(\d+(?:\.\d+)?)\s*k?\s*(?:kobo)?\s*(?:\([^)]{0,40}\)\s*)?(?:gross\s*)?" + PER
AMOUNT_KOBO = r"(?<![\d.])(\d+)\s*kobo\s*(?:\([^)]{0,40}\)\s*)?(?:gross\s*)?" + PER


def corroborating_amounts(body):
    """Distinct per-share amounts stated in the text (naira, or kobo converted). OCR splits such as '0. 22' are rejoined first."""
    t = re.sub(r"(\d)\.\s+(\d)", r"\1.\2", body)
    found = {Decimal(m) for m in re.findall(AMOUNT_NAIRA, t, re.I)}
    found |= {Decimal(m) / 100 for m in re.findall(AMOUNT_KOBO, t, re.I)}
    found |= {Decimal(m[1]) for m in re.findall(AMOUNT, t, re.I)}
    return found


def dates(pattern, text):
    return [(date_from_match(m), m.groupdict().get("mode", "on").lower())
            for m in re.finditer(pattern + DATE_TOKEN, text, re.I)]


def extract(text, url, title, hint=""):
    """Preserve source-only evidence, including conflicting or absent fields."""
    body = re.sub(r"\s+", " ", text)
    body = re.sub(r"(\d) (st|nd|rd|th)\b", r"\1\2", body, flags=re.I)
    issuer = resolve_ticker("", title)
    event = parse_dividend_pdf(text, url, title, issuer or hint)
    issues = list(event.unverified)
    amount = Decimal(str(event.dividend_per_share))
    q, p = event.qualification_date, event.payment_date
    if not issuer or event.ticker != issuer or (hint and hint != issuer):
        issues.append("issuer or instrument unresolved")
    if resolve_ticker("", body[:180]) != issuer:
        issues.append("issuer not confirmed in document heading")
    if re.search(r"\b(?:ETF|LSE|GDR|USD|GBP|London Stock Exchange|subsidiar\w*|"
                 r"amended|revised|change|correction|rescheduled|postponed|cancelled|withdrawn|supersed\w*)\b|[$£]", title+" "+body,re.I):
        issues.append("check instrument, market, subsidiary or amendment")
    if event.currency != "NGN":
        issues.append("currency requires review")
    prior = re.findall(r"pay a dividend of (\d+) kobo each on", body, re.I)
    if not amount and len(prior) == 1:
        amount = Decimal(prior[0])/100
        issues.append("resolution amount requires verification")
    amounts = corroborating_amounts(body)
    if amount <= 0 or amounts != {amount}:
        issues.append("no single corroborating naira amount")
    periods = {d for d,_ in dates(PERIOD,body)}
    period = next(iter(periods)) if len(periods)==1 else ""
    if not period:
        issues.append("period missing or ambiguous")
    if event.dividend_type not in ("interim","final","special","distribution"):
        issues.append("unresolved dividend type")
    # The standard exchange notice carries a "Proposed Dividend/Distribution" heading and says the payment is subject to withholding tax and approval.
    if not re.search(r"subject to.{0,200}approval|\bproposed (?:interim |final )?(?:dividend|distribution)\b|recommended (?:a |an )?(?:final |interim )?dividend",body,re.I):
        issues.append("proposal status requires confirmation")
    if re.search(r"\b(?:approved|resolved|declared|ratified|was paid|not recommended|no dividend)\b",body,re.I):
        issues.append("check lifecycle")
    mode = "on" if p else "unknown"
    pay = [pair for pat in PAY for pair in dates(pat,body)]
    regs = dates(REGISTER,body)
    if len(set(pay)) == 1:
        value,mode = pay[0]
        if p and p != value:
            issues.append("payment conflict")
        else:
            p = value
    elif pay:
        issues.append("multiple payment dates")
    if len(set(regs)) == 1:
        value = regs[0][0]
        if q and value != q:
            issues.append("register conflicts with parser")
        q = value
    elif regs:
        issues.append("multiple register dates")
    for field,value in [('period',period),('qualification',q),('payment',p)]:
        if value:
            if re.search(field+r" date\s*:?\s*(?:to be (?:advised|announced)|TBA)\b",body,re.I):
                issues.append("conflicting unknown "+field)
            try:
                date.fromisoformat(value)
            except ValueError:
                issues.append("invalid "+field)
        elif field != "period" and not re.search(field+r" date\s*:?\s*(?:to be (?:advised|announced)|TBA)\b",body,re.I):
            issues.append("unread "+field)
    if q and re.search(r"\bqualification date\b",body,re.I):
        labeled = dates(r"qualification date\s*[:–-]?\s*(?:the )?",body)
        if {d for d,_ in labeled} != {q}:
            issues.append("check qualification label")
    if p and re.search(r"\bpayment date\b",body,re.I):
        labeled = dates(r"payment date\s*[:–-]?\s*(?:by |on or around |on the |on )?",body)
        if {d for d,_ in labeled} != {p}:
            issues.append("check payment label")
    if len(re.findall(r"\bpayment date\s*[:–-]?\s*(?:by|on|\d)",body,re.I)) > 1:
        issues.append("multiple payment instructions")
    if q and p and p < q:
        issues.append("payment precedes qualification")
    ctx = [body[max(0, m.start()-70):m.end()+30] for m in re.finditer(r"per (?:ordinary )?(?:share|unit)|kobo", body, re.I)][:3]
    sctx = [body[max(0, m.start()-60):m.end()+60] for m in re.finditer(r"recommend|propos|subject to|approval", body, re.I)][:2]
    return dict(ctx=ctx,sctx=sctx,ticker=event.ticker,period=period,kind=event.dividend_type,
                currency=event.currency,amount=str(amount),qualification=q or None,
                payment=p or None,timing=mode,issues=issues)


def official(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.netloc.lower()=="doclib.ngxgroup.com" and u.path.lower().endswith(".pdf")


def audit(items, read, as_of=None):
    items = list(items)
    as_of = as_of or date.today()
    records = []
    groups = defaultdict(list)
    for item in items:
        url = item.get("url","")
        row = dict(url=url,title=item.get("title",""),decision="review",income=False)
        records.append(row)
        try:
            if not official(url):
                row["issues"] = ["unsupported source"]
                continue
            payload = read(url)
            if isinstance(payload, tuple):
                text, stats = payload
                row["read_stats"] = stats
                if stats.get("complete") is not True:
                    row["issues"] = ["incomplete document"]
                    continue
            else:
                text = payload
            if text and "PARTLY_READ" in text:
                row["issues"] = ["incomplete document"]
                continue
            if not text or not text.strip():
                row["issues"] = ["no readable text"]
                continue
            row.update(extract(text,url,row["title"],item.get("ticker","")))
            if row["period"] and row["ticker"]:
                groups[row["ticker"],row["period"],row["kind"]].append(row)
        except Exception as exc:
            row["issues"] = ["processing error: "+type(exc).__name__]
    for rows in groups.values():
        if len(rows)>1:
            for row in rows:
                row["issues"].append("multiple notices for period and type")
    # A revision notice (change, postponement, cancellation...) blocks only the event it is about: same issuer, and either the same
    # period or dates within 60 days of the revision's own dates. A revision whose dates could not be read blocks the issuer's notices
    # filed in the 150 days before it. Other years of the same issuer are not blocked.
    revs = []
    for row in records:
        if re.search(r"\b(change|amended|revised|rescheduled|postponed|cancelled|withdrawn|correction)\b",
                     row["title"].replace("_"," "),re.I):
            issuer = row.get("ticker") or resolve_ticker("",row["title"].replace("_"," "))
            if issuer:
                revs.append((issuer,row))
    def day(v):
        try: return date.fromisoformat(v)
        except (TypeError, ValueError): return None
    def filed(row):
        from types import SimpleNamespace
        from .reconcile import document_date
        return document_date(SimpleNamespace(announcement_date="", source_title=row.get("title","")))
    def affected(row, issuer, rev):
        if row is rev or row.get("ticker") != issuer:
            return row is rev
        if rev.get("period") and rev.get("period") == row.get("period"):
            return True
        rd = [day(rev.get(k)) for k in ("qualification","payment") if day(rev.get(k))]
        wd = [day(row.get(k)) for k in ("qualification","payment") if day(row.get(k))]
        if rd and wd:
            return any(abs((a-b).days) <= 60 for a in rd for b in wd)
        f1, f2 = filed(row), filed(rev)
        if f1 and f2:
            return 0 <= (f2-f1).days <= 150
        return True   # nothing readable to scope the revision with: block the issuer, as before
    for row, item in zip(records, items):
        cutoff = as_of(item) if callable(as_of) else as_of
        if row.get("payment") and row["payment"] < cutoff.isoformat():
            row["issues"].append("past payment date requires lifecycle check")
        if any(affected(row, issuer, rev) for issuer, rev in revs):
            row["issues"].append("issuer has a revision in this batch")
        if not row["issues"]:
            row.update(decision="proposed_preview",status="Proposed")
    return records


def main():
    from .pdf_extract import download_pdf_text_ex
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest",type=Path)
    ap.add_argument("output",type=Path)
    args = ap.parse_args()
    items = json.loads(args.manifest.read_text(encoding="utf-8"))
    if not isinstance(items,list) or not items or not all(isinstance(i,dict) for i in items):
        ap.error("expected nonempty list of notice objects")
    if args.output.suffix != ".json":
        ap.error("choose a fresh .json report")
    rows = audit(items, download_pdf_text_ex)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(rows,out,indent=2,ensure_ascii=False)
    print(len(rows),"inputs,",sum(r["decision"]=="review" for r in rows),"for review")


if __name__ == "__main__":
    main()
