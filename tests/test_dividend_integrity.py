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
    b, rev = r.record(ev("e2", "UNILEVER", "1.25", "final", "2025-05-12"), series_id=a)   # a reviewed correction names its series
    assert a == b and rev == 2
    c, _ = r.record(ev("e3", "UNILEVER", "3.0", "final", "2025-05-12"))                   # nearness alone is not enough
    assert c != a
    d_ev = ev("e4", "UNILEVER", "1.5", "final", "2025-05-12"); d_ev["source_title"] = "UNILEVER AMENDED NOTICE"
    d, _ = r.record(d_ev)                                                                  # the filing says it is an amendment
    assert d in (a, c)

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
    assert len(out) == len(rows) - 4   # 3.8.3 removals plus the AIICO FY2024 row removed in 3.8.4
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
    c0 = C(); c0.qualification_date = "2025-03-14"
    c = enrich_from_pending(c0, {"dividend_per_share": 2.0, "currency": "NGN", "qualification_date": "2025-03-14"})
    assert c.dividend_per_share == 2.0 and c.confidence == "review"
    # no evidence it is the same event (no shared date): the amount stays empty and the notice is held for review
    c1 = C(); c1.qualification_date = "2024-11-08"
    c = enrich_from_pending(c1, {"dividend_per_share": 2.0, "currency": "NGN", "qualification_date": "2024-06-21", "payment_date": "2024-07-26"})
    assert c.dividend_per_share == 0.0 and c.confidence == "review"
    c2 = C()
    c = enrich_from_pending(c2, {"dividend_per_share": 2.0, "currency": "NGN"})
    assert c.dividend_per_share == 0.0

def test_credited_payment_wording_and_closure_range():
    from collector.parse import extract_payment_date, extract_closure_date
    assert extract_payment_date("On Thursday, 4th March 2027, the dividend will be credited electronically to shareholders") == "2027-03-04"
    assert extract_payment_date("Payment date: the dividend shall be credited on 4 March 2027") == "2027-03-04"
    assert extract_closure_date("The Register of Members will be closed from 15 - 19 February 2027 (both dates inclusive)") == "2027-02-15"

def test_amount_in_naira_beats_a_comparative_kobo_figure():
    from collector.parse import infer_currency_and_dps
    t = "The Board recommends a final dividend of N5.30 per ordinary share. Qualification date 12 February 2027. Payment date 4 March 2027. Dividend per share (kobo) 130"
    assert infer_currency_and_dps(t, "financial_statement")[1] == 5.3


# ---- Pass 3.8.4: provenance and period guard through the whole chain ----
from collector.schema import DividendEvent

def cand(**k):
    base = dict(event_id="", ticker="GTCO", company="GTCO", dividend_per_share=0.0, currency="NGN", dividend_type="final", qualification_date="", payment_date="",
                closure_date="", announcement_date="", registrar="", status="declared", source_url="u", source_title="", last_verified="", confidence="high")
    base.update(k); return DividendEvent(**base)

def row(**k):
    base = {"event_id": "p1", "ticker": "GTCO", "dividend_per_share": "7.03", "dividend_type": "final", "qualification_date": "2025-04-15", "payment_date": "2025-04-24",
            "closure_date": "", "announcement_date": "", "status": "declared", "source_title": "GTCO CORPORATE ACTIONS ANNOUNCEMENT APRIL 2025", "source_url": "d"}
    base.update(k); return base

def decide(c, errors=()):
    from collector.run import refresh_confidence
    c = refresh_confidence(c)
    return c.confidence == "high" and not errors and not getattr(c, "unverified", None)

def test_borrowed_amount_cannot_reach_publication():
    from collector.run import find_pending_match, enrich_from_pending
    from collector.reconcile import reconcile_evidence
    c = cand(dividend_per_share=0.0, qualification_date="2025-04-15", payment_date="2025-04-24", source_title="GTCO NOTICE APRIL 2025")
    m = find_pending_match(c, [row()])
    assert m is not None
    c = enrich_from_pending(c, m)
    assert c.dividend_per_share == 7.03 and c.unverified
    c, _, corroborated = reconcile_evidence(c, [row(event_id="p2", source_title="GTCO CORPORATE ACTIONS ANNOUNCEMENT APRIL 2025", source_url="other")], c.source_title, "u")
    assert not decide(c)                      # complete, corroborated, still unverified: not publishable

def test_a_2026_notice_cannot_borrow_from_a_2025_row():
    from collector.run import find_pending_match
    from collector.reconcile import event_match_score
    c = cand(dividend_per_share=8.1176, source_title="GTCO - NOTIFICATION OF EXCHANGE RATE CORPORATE ACTIONS APRIL 2026")
    assert find_pending_match(c, [row(dividend_per_share="0")]) is None
    assert event_match_score(c, row(dividend_per_share="0")) == -1

def test_same_year_notice_may_still_borrow_dates():
    from collector.reconcile import event_match_score
    c = cand(dividend_per_share=7.03, source_title="GTCO AGM RESOLUTIONS CORPORATE ACTIONS MAY 2025")
    assert event_match_score(c, row()) >= 0

def test_undated_candidate_with_unknown_document_date_cannot_borrow_dates():
    from collector.reconcile import period_compatible
    assert not period_compatible(cand(dividend_per_share=7.03, source_title="NOTICE"), row())

def test_competing_amounts_stay_unverified():
    from collector.parse import parse_dividend_pdf
    t = ("A final dividend of N5.30 per ordinary share is recommended. Another dividend of N4.00 per share is recommended. "
         "Qualification date 12 February 2027. Payment date 4 March 2027.")
    e = parse_dividend_pdf(t, "u", "ACME PLC- QUARTER 5 - FINANCIAL STATEMENT FOR 2026", "VITAFOAM")
    assert e.confidence == "review" and e.unverified and not decide(e)

def test_subsidiary_dividend_is_ignored():
    from collector.parse import infer_currency_and_dps
    t = ("The Board has recommended a dividend payment of N5.30 per ordinary share. Qualification date 12 February 2027. Payment date 4 March 2027. approved recommended. "
         "A dividend of N1.30 per share amounting to N270 million is proposed by Vitavisco Nigeria Limited, a dividend of N1.35 per share is proposed by Vitablom Nigeria Limited.")
    info = {}
    assert infer_currency_and_dps(t, "financial_statement", None, info)[1] == 5.3 and not info

def test_archive_date_fill_respects_financial_year():
    from collector.reconcile import fill_missing_dates_from_archive
    pend = [{"ticker": "BUAFOODS", "dividend_per_share": "13", "source_title": "BUA FOODS PLC- CORPORATE ANNOUNCEMENT (DIVIDEND PAYMENT) UPDATE CORPORATE ACTIONS MAY 2025", "qualification_date": "", "payment_date": ""}]
    ev = [{"ticker": "BUAFOODS", "dividend_per_share": "13", "qualification_date": "2026-06-04", "payment_date": "2026-07-15", "source_title": "BUA FOODS PLC-DIVIDEND ANNOUNCEMENT CORPORATE ACTIONS MARCH 2026"}]
    rows, n = fill_missing_dates_from_archive(pend, ev)
    assert n == 0 and not rows[0]["payment_date"]
    ev[0].update(qualification_date="2025-08-21", payment_date="2025-09-11")
    rows, n = fill_missing_dates_from_archive(pend, ev)
    assert n == 1 and rows[0]["payment_date"] == "2025-09-11"

def test_pending_provenance_survives_csv_roundtrip(tmp_path):
    from collector.publish import write_csv, read_csv
    from collector.run import enrich_from_pending, refresh_confidence
    p = tmp_path / "p.csv"
    write_csv(p, [dict(row(), unverified="dividend_per_share: borrowed from x")], with_provenance=True)
    pend = read_csv(p)[0]
    c = cand(dividend_per_share=0.0, qualification_date="2025-04-15", payment_date="2025-04-24", source_title="GTCO NOTICE APRIL 2025")
    c = enrich_from_pending(c, pend)
    assert not decide(c)                     # the amount comes from a flagged record: held
    own = cand(dividend_per_share=7.03, qualification_date="2025-04-15", payment_date="2025-04-24", source_title="GTCO NOTICE APRIL 2025")
    assert decide(enrich_from_pending(own, pend))     # the notice states everything itself: another record's warning does not taint it
    # published file never gains the column
    q = tmp_path / "d.csv"; write_csv(q, [row()])
    assert "unverified" not in q.read_text(encoding="utf-8-sig").splitlines()[0]


def test_series_gate_keeps_one_active_revision_and_separate_years(tmp_path):
    from collector.series_gate import enforce
    def ev(eid, amt, q, pay, url, title="X"):
        return {"event_id": eid, "ticker": "AIICO", "dividend_per_share": amt, "dividend_type": "final", "status": "declared", "qualification_date": q,
                "payment_date": pay, "announcement_date": "", "source_url": url, "source_title": title}
    fy24 = ev("a" * 16, "0.07", "2025-05-21", "2025-06-05", "https://x/44170_a.pdf")
    fy25 = ev("b" * 16, "0.12", "2026-05-27", "2026-06-05", "https://x/47139_b.pdf")
    redate = ev("c" * 16, "0.12", "2026-05-27", "2026-06-12", "https://x/47200_c.pdf")
    reg = tmp_path / "s.csv"
    kept, dropped, _ = enforce([fy24, fy25], reg, "2026-12-27")
    assert len(kept) == 2                                   # two financial years stay separate
    kept, dropped, _ = enforce([fy24, fy25, redate], reg, "2026-12-28")
    assert {r["event_id"] for r in kept} == {fy24["event_id"], redate["event_id"]} and len(dropped) == 1   # revised date: newest only
    again, d2, _ = enforce(kept, reg, "2026-12-29")         # repeated run changes nothing
    assert len(again) == 2 and not d2

def test_different_amount_nearby_is_a_collision_not_a_revision(tmp_path):
    from collector.series_gate import enforce
    a = {"event_id": "a" * 16, "ticker": "BUAFOODS", "dividend_per_share": "13", "dividend_type": "final", "status": "declared", "qualification_date": "2026-06-04", "payment_date": "2026-07-15", "announcement_date": "", "source_url": "u/1_a.pdf", "source_title": ""}
    b = dict(a, event_id="b" * 16, dividend_per_share="28", source_url="u/2_b.pdf")
    kept, dropped, pairs = enforce([a, b], tmp_path / "s.csv", "2026-12-27", collisions_path=tmp_path / "c.csv")
    assert len(kept) == 2 and not dropped and len(pairs) == 1
    assert (tmp_path / "c.csv").exists()


def test_split_ordinals_and_old_year_notice():
    from collector.parse import parse_dividend_pdf
    t = ("Corporate Actions Announcement Update BUA FOODS PLC wishes to inform its shareholders of the change in the proposed dividend payment date from 25 th September 2025 to 11 th September 2025. "
         "Proposed Final Dividend N13.00 per share. Closure of Register The Register of Shareholders will be closed from 22 nd August 2025 to 29 th August 2025 "
         "Qualification Date 21 st August 2025 Payment Date On 11 th September 2025")
    e = parse_dividend_pdf(t, "u", "BUA FOODS PLC-CORPORATE ANNOUNCEMENT (DIVIDEND PAYMENT) UPDATE CORPORATE ACTIONS MAY 2025", "BUAFOODS")
    assert e.dividend_per_share == 13.0 and e.qualification_date == "2025-08-21" and e.payment_date == "2025-09-11"


def test_naira_with_kobo_suffix_is_read_as_naira_and_accepted():
    from collector.parse import parse_dividend_pdf
    t = ("NOTES: (a) Dividend Payment The Board of Directors has recommended a dividend payment of N1.56kobo per ordinary share of 50kobo each for approval by shareholders. "
         "If approved at the meeting, the dividend will be credited on Thursday, 7 March, 2024 to shareholders whose names appear in the Register of Members at the close of business on Monday, 12 February, 2024.")
    e = parse_dividend_pdf(t, "u", "VITAFOAM NIG PLC.- NOTICES OF ANNUAL GENERAL MEETING (AGM)", "VITAFOAM")
    assert e.dividend_per_share == 1.56 and not e.unverified
    assert e.payment_date == "2024-03-07"


def test_ocr_naira_sign_read_as_eight_gives_gtco_7_03_but_stays_unverified():
    from collector.parse import parse_dividend_pdf
    t = ("GTCO CORPORATE ACTIONS ANNOUNCEMENT Guaranty Trust Holding Company plc: Period Ended Proposed Dividend December 31, 2024 A Final Dividend in the sum of 87.03 per Ordinary Share of 50 Kobo, "
         "subject to appropriate withholding tax deduction and approval, will be paid to Shareholders whose names appear in the Register of Shareholders as at the close of business on April 15, 2025 "
         "(bringing total Dividend paid for the 2024 Financial Year to N8.03). Qualification Date April 15, 2025. Payment Date On April 24, 2025, dividend will be paid electronically to Shareholders")
    e = parse_dividend_pdf(t, "u", "GUARANTY TRUST HOLDING COMPANY PLC-GTCO- CORPORATE ACTIONS ANNOUNCEMENT  CORPORATE ACTIONS APRIL 2025", "GTCO")
    assert e.dividend_per_share == 7.03 and e.qualification_date == "2025-04-15" and e.payment_date == "2025-04-24"
    assert e.unverified and e.confidence != "high"


def test_feed_health_runs_without_network_and_ages_items(tmp_path):
    from datetime import datetime, timezone, timedelta
    from collector.feed_health import build, render
    t0 = datetime(2026, 12, 25, tzinfo=timezone.utc)
    state = {}
    items, counts = build(t0, state)
    assert counts["published_events"] > 0 and any(i["kind"] == "pending" for i in items)
    items2, _ = build(t0 + timedelta(hours=50), state)       # same state, 50 hours later
    assert any(i["age_hours"] >= 48 for i in items2)
    md = render(items2, counts, t0 + timedelta(hours=50), {"GTCO"})
    assert "Older Than 48 Hours" in md and "Pending Or Quarantined For Your Holdings" in md


# ---- Pass 3.8.5: payment-date wording and amount repairs found by the benchmark ----
import pytest
from collector.parse import normalize_ngx_dividend_text as _n, extract_payment_date as _ep, infer_currency_and_dps as _inf

@pytest.mark.parametrize("text,expected", [
    ("Qualification Date Monday, June 9, 2025 Payment Date By Monday, June 23, 2025, dividends will be paid electronically", "2025-06-23"),
    ("Payment Date On 20 th of May 2026, dividends will be paid electronically to shareholders", "2026-05-20"),
    ("Payment Date On 24 th May 2 02 4 , dividends will be paid electronically to unit holders as at 16 th May , 202 4", "2024-05-24"),
    ("be and is hereby declared payable on the 22 nd of May 2025, to all shareholders", "2025-05-22"),
    ("(bringing the total dividend for the financial year ended December 31, 2023 to N4.00K) will be paid via e-mandate on May 8th, 2024, to shareholders", "2024-05-08"),
    ("Payment Date February 6, 2025 The distribution will be paid electronically to Unitholders", "2025-02-06"),
])
def test_payment_date_wordings(text, expected):
    assert _ep(_n(text)) == expected

def test_ocr_naira_sign_with_kobo_suffix_gives_gtco_11_76():
    t = ("Proposed Dividend A Final Dividend in the sum of 811.76 kobo per Ordinary Share of 50 Kobo, announced a final dividend at a rate of N11.76 per Ordinary Share of 50 Kobo "
         "(bringing total Dividend paid for the 2025 Financial Year to N12.76). Qualification date April 13, 2026")
    assert _inf(_n(t), "corporate_action", None, {})[1] == 11.76
