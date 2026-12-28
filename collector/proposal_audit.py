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
PERIOD = r"(?:period|year|quarter|months) ended\s*:?\s*"
AMOUNT = (r"\b(?:dividend|distribution) (?:in the sum of |of )?"
          r"(N|₦|NGN)\s*(\d+(?:\.\d+)?)\s*(?:per|for every)\b")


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
    amounts = [Decimal(m[1]) for m in re.findall(AMOUNT, body, re.I)]
    if amount <= 0 or amounts != [amount]:
        issues.append("no single corroborating naira amount")
    periods = {d for d,_ in dates(PERIOD,body)}
    period = next(iter(periods)) if len(periods)==1 else ""
    if not period:
        issues.append("period missing or ambiguous")
    if event.dividend_type not in ("interim","final","special","distribution"):
        issues.append("unresolved dividend type")
    if not re.search(r"subject to.{0,80}approval|recommended (?:a |an )?(?:final |interim )?dividend",body,re.I):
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
    revisions = set()
    for row in records:
        if re.search(r"\b(change|amended|revised|rescheduled|postponed|cancelled|withdrawn|correction)\b",
                     row["title"].replace("_"," "),re.I):
            issuer = row.get("ticker") or resolve_ticker("",row["title"].replace("_"," "))
            if issuer:
                revisions.add(issuer)
    for row, item in zip(records, items):
        cutoff = as_of(item) if callable(as_of) else as_of
        if row.get("payment") and row["payment"] < cutoff.isoformat():
            row["issues"].append("past payment date requires lifecycle check")
        if row.get("ticker") in revisions:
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
