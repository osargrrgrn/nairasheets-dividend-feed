"""Read-only trace of ONE document through the same stages the collector uses.
Nothing is written or published. Prints every stage so a wrong amount or missing date can be located exactly.
Usage: python -u -m collector.trace_document <pdf url> [title]
Stages: download, pypdf text, OCR if needed, compact, classification, normalised text, candidate amounts with scores,
selected amount, dates, provisional event, noise gate, pending enrichment, cross-document reconciliation, validation, final event."""
import io, re, sys, csv
from pathlib import Path
import requests
from pypdf import PdfReader
from . import pdf_extract
from .pdf_extract import compact, HEADERS
from .parse import (classify_document, normalize_ngx_dividend_text, infer_currency_and_dps, dividend_context_windows, window_has_current_dividend_evidence,
                    extract_qualification_date, extract_payment_date, extract_closure_date, parse_dividend_pdf)
from .tickers import resolve_ticker
from .validate import validate_event
from .reconcile import reconcile_evidence
from . import run as R

ROOT = Path(__file__).resolve().parents[1]

def hr(t): print(f"\n===== {t} =====", flush=True)

def around(text, pattern, width=220, limit=12):
    n = 0
    for m in re.finditer(pattern, text, re.I):
        s = max(0, m.start() - width); e = min(len(text), m.end() + width)
        print("  ...", re.sub(r"\s+", " ", text[s:e]), "...", flush=True); n += 1
        if n >= limit: break
    if n == 0: print("  (no match)")

def rows(path):
    p = ROOT / "docs" / path
    return list(csv.DictReader(open(p, encoding="utf-8-sig"))) if p.exists() else []

def trace(url, title=""):
    hr("1 download"); r = requests.get(url, timeout=60, headers=HEADERS); print("status", r.status_code, "bytes", len(r.content))
    reader = PdfReader(io.BytesIO(r.content)); print("pages", len(reader.pages))
    pages = []
    for i, pg in enumerate(reader.pages):
        try: pages.append(pg.extract_text() or "")
        except Exception as e: pages.append(""); print("page", i + 1, "extract error", e)
    raw = "\n".join(pages)
    hr("2 pypdf text"); print("chars", len(raw.strip()), "| pages with text:", [i + 1 for i, p in enumerate(pages) if p.strip()])
    hr("2a every line mentioning dividend, per share, kobo or an amount near them (pypdf)")
    around(raw, r"dividend|per\s+share|kobo|5\.30|1\.30|530|130", 160, 40)
    text = raw
    if len(raw.strip()) < pdf_extract.MIN_TEXT_CHARS:
        hr("3 OCR (text layer too short)"); text = pdf_extract._ocr_pdf_bytes(r.content); print("ocr chars", len(text)); print("--- OCR lines mentioning dividend, share, kobo or an amount ---"); around(text, r"dividend|per\s+share|kobo|\bN\s?\d|₦|qualif|payment", 140, 30)
    else:
        hr("3 OCR"); print("not used: text layer has", len(raw.strip()), "chars")
    text = compact(text); doc_type = classify_document(title, text)
    hr("4 classification"); print("doc_type:", doc_type)
    norm = normalize_ngx_dividend_text(text)
    hr("5 normalised text changes"); print("chars before", len(text), "after", len(norm), "| identical:", norm == text)
    ws = dividend_context_windows(norm); keep = [w for w in ws if window_has_current_dividend_evidence(w)] if doc_type in ("financial_statement", "agm") else ws
    hr("6 windows"); print("total", len(ws), "kept after current-evidence filter", len(keep))
    tr = []; cur, dps = infer_currency_and_dps(norm, doc_type, tr)
    hr("7 candidate amounts (score, currency, value, window start)")
    for c in sorted(tr, key=lambda x: -x["score"])[:25]: print(f"  {c['score']:>4} {c['currency']} {c['value']:<8} \n        matched text: {c.get('match','')}")
    hr("8 selected amount"); print(cur, dps)
    hr("9 dates"); print("qualification:", extract_qualification_date(norm), "| payment:", extract_payment_date(norm), "| closure:", extract_closure_date(norm))
    around(norm, r"payment|credited|register\s+(?:of\s+\w+\s+)?will|closure|qualif", 200, 10)
    prov = parse_dividend_pdf(text=text, source_url=url, source_title=title, ticker="")
    prov.ticker = resolve_ticker(prov.company, title) or ""
    hr("10 provisional event"); print(prov.__dict__)
    try: print("statement-noise gate rejects it:", R.is_obvious_statement_noise(title, prov, text))
    except Exception as e: print("noise gate error", e)
    pend = rows("pending_dividends.csv"); pub = rows("dividends.csv")
    m = R.find_pending_match(prov, pend)
    hr("11 pending enrichment"); print("matched pending row:", m and {k: m[k] for k in ("event_id", "dividend_per_share", "payment_date", "status")})
    before = prov.dividend_per_share
    if m: prov = R.enrich_from_pending(prov, m)
    print("amount before", before, "after enrichment", prov.dividend_per_share)
    before = prov.dividend_per_share
    prov, cross, corr = reconcile_evidence(prov, pend + pub, title, url)
    hr("12 cross-document reconciliation"); print("matched:", bool(cross), "corroborated:", corr, "| amount before", before, "after", prov.dividend_per_share)
    prov = R.refresh_confidence(prov)
    hr("13 validation and final event"); print("validate_event:", validate_event(prov)); print(prov.__dict__)
    print("\nPUBLISHABLE (confidence high):", (prov.confidence or "") == "high")

if __name__ == "__main__":
    trace(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "")
