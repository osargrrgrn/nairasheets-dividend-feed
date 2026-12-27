import csv, os
from collector.parse import normalize_ngx_dividend_text, words_to_int, make_event_id
from collector.tickers import guard_ticker
from collector.identity import Registry
from collector.apply_corrections import apply
from collector.audit_dividends import audit

def test_words_to_int():
    assert words_to_int("three hundred") == 300
    assert words_to_int("two hundred and fifty") == 250

def test_amount_in_words_is_read():
    from collector.parse import infer_currency_and_dps
    assert infer_currency_and_dps("a Final dividend of three hundred kobo per Ordinary Share of 50 kobo")[1] == 3.0
    assert infer_currency_and_dps("a Final dividend of four hundred kobo per Ordinary Share of 50 kobo")[1] == 4.0

def test_fund_notice_is_not_given_to_operating_company():
    assert guard_ticker("STANBIC", "STANBIC IBTC ASSET MANAGEMENT LIMITED-ETF 30 2024 FINAL DIVIDEND DISTRIBUTION", "Stanbic IBTC Holdings Plc") == "STANBICETF30"
    assert guard_ticker("STANBIC", "STANBIC IBTC HOLDINGS PLC 14TH AGM RESOLUTIONS", "Stanbic IBTC Holdings Plc") == "STANBIC"

def ev(eid, t, dps, typ, pay, q="", status="declared"):
    return {"event_id": eid, "ticker": t, "dividend_per_share": dps, "dividend_type": typ, "payment_date": pay, "qualification_date": q or pay, "status": status, "source_url": ""}

def test_two_interims_in_one_year_are_two_series():
    r = Registry()
    a, _ = r.record(ev("e1", "GUINNESS", "2.0", "interim", "2026-04-24"))
    b, _ = r.record(ev("e2", "GUINNESS", "7.0", "interim", "2026-08-10"))
    assert a != b

def test_revised_date_is_a_new_revision_of_the_same_series():
    r = Registry()
    a, _ = r.record(ev("e1", "IKEJAHOTEL", "0.3", "final", "2026-08-03"))
    b, rev = r.record(ev("e2", "IKEJAHOTEL", "0.3", "final", "2026-07-24"))
    assert a == b and rev == 2
    assert r.history(a)[0]["superseded_by"] == "e2"

def test_amended_amount_keeps_the_series():
    r = Registry()
    a, _ = r.record(ev("e1", "UNILEVER", "0.0125", "final", "2025-05-12"))
    b, rev = r.record(ev("e2", "UNILEVER", "1.25", "final", "2025-05-12"))
    assert a == b and rev == 2

def test_ticker_change_keeps_the_series():
    r = Registry(renames={"WAPCO": "HBMNG"})
    a, _ = r.record(ev("e1", "WAPCO", "0.5", "final", "2025-05-01"))
    b, _ = r.record(ev("e2", "HBMNG", "0.5", "final", "2025-05-10"))
    assert a == b

def test_recording_the_same_event_twice_changes_nothing():
    r = Registry()
    a = r.record(ev("e1", "UBA", "1.0", "final", "2025-05-01"))
    assert r.record(ev("e1", "UBA", "1.0", "final", "2025-05-01")) == a and len(r.rows) == 1

def test_corrections_apply_and_keep_series_ids():
    root = os.path.join(os.path.dirname(__file__), "..")
    rows = list(csv.DictReader(open(os.path.join(root, "docs", "dividends.csv"), encoding="utf-8-sig").read().splitlines()))
    corr = list(csv.DictReader(open(os.path.join(root, "data", "dividend_corrections.csv"))))
    if not any(r["event_id"] == corr[0]["old_event_id"] for r in rows):
        return  # corrections already applied to the feed file
    out, reg, changes = apply(rows, corr)
    assert len(out) == len(rows) - 3
    assert len({r["event_id"] for r in out}) == len(out)
    stan = [r for r in out if r["ticker"] == "STANBIC" and r["payment_date"] in ("2025-05-16", "2026-05-26")]
    assert sorted(float(r["dividend_per_share"]) for r in stan) == [3.0, 4.0] and all(r["dividend_type"] == "final" for r in stan)
    assert not any(r["ticker"] == "STANBIC" and r["payment_date"] == "2025-02-28" for r in out)
    assert any(r["ticker"] == "STANBICETF30" and r["payment_date"] == "2025-02-28" for r in out)
    assert any(r["event_id"] == "4fe3c386a227a29d" for r in out)  # the unresolved Ikeja 15 kobo row is kept
    for c in corr:
        if c["action"] == "amend":
            assert reg.series_for_event(c["old_event_id"]) is not None

def test_audit_flags_known_defects():
    rows = [{"event_id": "a", "ticker": "STANBIC", "currency": "NGN", "dividend_per_share": "1.5", "dividend_type": "final", "source_title": "STANBIC IBTC ASSET MANAGEMENT LIMITED-ETF 30", "payment_date": "2025-05-16", "qualification_date": "2025-04-11", "status": "declared"},
            {"event_id": "b", "ticker": "STANBIC", "currency": "NGN", "dividend_per_share": "3.0", "dividend_type": "final", "source_title": "", "payment_date": "2025-05-16", "qualification_date": "2025-04-11", "status": "proposed"}]
    checks = {f["check"] for f in audit(rows)}
    assert "fund_notice_on_operating_company" in checks and "half_or_double_of_neighbour" in checks

def test_borrowed_amount_is_marked_for_review():
    from collector.run import enrich_from_pending
    class C:  # a candidate whose own amount could not be read
        dividend_per_share = 0.0; currency = ""; dividend_type = ""; confidence = "high"
        qualification_date = payment_date = closure_date = announcement_date = registrar = status = ticker = company = event_id = ""
    c = enrich_from_pending(C(), {"dividend_per_share": 2.0, "currency": "NGN"})
    assert c.dividend_per_share == 2.0 and c.confidence == "review"

def test_credited_payment_wording_and_closure_range():
    from collector.parse import extract_payment_date, extract_closure_date
    assert extract_payment_date("On Thursday, 4th March 2027, the dividend will be credited electronically to shareholders") == "2027-03-04"
    assert extract_payment_date("Payment date: the dividend shall be credited on 4 March 2027") == "2027-03-04"
    assert extract_closure_date("The Register of Members will be closed from 15 - 19 February 2027 (both dates inclusive)") == "2027-02-15"

def test_amount_in_naira_beats_a_comparative_kobo_figure():
    from collector.parse import infer_currency_and_dps
    t = "The Board recommends a final dividend of N5.30 per ordinary share. Qualification date 12 February 2027. Payment date 4 March 2027. Dividend per share (kobo) 130"
    assert infer_currency_and_dps(t, "financial_statement")[1] == 5.3
