from decimal import Decimal
from collector.proposal_audit import corroborating_amounts, PERIOD, dates

def amts(t): return corroborating_amounts(" ".join(t.split()))

def test_real_wordings_found():
    assert amts("An Interim Dividend of N5 per 2 kobo ordinary share has been approved") == {Decimal(5)}
    assert amts("A final dividend of ₦0. 30 per unit, subject to") == {Decimal("0.30")}
    assert amts("An Interim Dividend of 45 kobo for every ordinary share of 50 kobo") == {Decimal("0.45")}
    assert amts("Dividend of N 0.60 (60 kobo) per Ordinary Share of N0.50 each") == {Decimal("0.60")}
    assert amts("Distribution N4.23 per unit (paid to unitholders") == {Decimal("4.23")}
    assert amts("a dividend of N13,354,740,000 that is N14 per share, subject") == {Decimal(14)}
    assert amts("An interim Dividend of N8.00 per 50kobo ordinary share") == {Decimal(8)}

def test_nominal_value_and_conflicts_are_not_amounts():
    assert amts("Ordinary shares of N0.50 Kobo each ranking pari-passu") == set()
    assert amts("dividend of N1.00 per share and a bonus dividend of N2.00 per share") == {Decimal(1), Decimal(2)}

def test_distribution_period_is_a_period():
    assert dates(PERIOD, "Distribution Period March 31, 2024 Distribution N4.23")


def test_revision_blocks_only_its_own_event():
    from collector import proposal_audit as pa
    from datetime import date
    good = ("DANGOTE CEMENT PLC Corporate Action Announcement Period Ended December 31, 2025 Proposed Dividend A Final Dividend of N45.00 "
            "per ordinary share, subject to appropriate withholding tax and approval. Qualification Date June 17, 2026 Payment Date July 2, 2026 "
            "Register of members at the close of business on June 17, 2026")
    items = [dict(url="https://doclib.ngxgroup.com/Financial_NewsDocs/1_DANGOTE_CEMENT_PLC-A_2026.pdf", title="1_DANGOTE_CEMENT_PLC-DIVIDEND ANNOUNCEMENT CORPORATE ACTIONS JUNE 2026"),
             dict(url="https://doclib.ngxgroup.com/Financial_NewsDocs/2_DANGOTE_CEMENT_PLC-B_2024.pdf", title="2_DANGOTE_CEMENT_PLC-CHANGE TO DIVIDEND PAYMENT DATE CORPORATE ACTIONS MAY 2024")]
    texts = {items[0]["url"]: good, items[1]["url"]: "DANGOTE CEMENT PLC change of payment date Period Ended December 31, 2023 payment date June 5, 2024 qualification date April 15, 2024"}
    rows = pa.audit(items, texts.__getitem__, as_of=date(2026, 6, 1))
    assert "issuer has a revision in this batch" not in rows[0]["issues"]
    assert "issuer has a revision in this batch" in rows[1]["issues"]


def test_revision_notice_is_read_and_never_borrows():
    from collector.revisions import read_revision, is_revision_notice
    t = ("THE OKOMU OIL PALM COMPANY PLC: - CHANGE IN THE PROPOSED INTERIM DIVIDEND PAYMENT DATE ... The initial payment date was set for the "
         "18th of November 2024. The payment date has now been rescheduled to the 21st of November 2024.")
    r = read_revision(t)
    assert (r["old_payment"], r["new_payment"]) == ("2024-11-18", "2024-11-21")
    assert is_revision_notice("OKOMU CHANGE IN THE PROPOSED INTERIM DIVIDEND PAYMENT DATE", 0)
    assert not is_revision_notice("OKOMU INTERIM DIVIDEND", 8)

def test_enrich_skips_revision_notice():
    from collector.run import enrich_from_pending
    class C: source_title = "X-CHANGE IN DIVIDEND PAYMENT DATE"; dividend_per_share = 0; confidence = "high"
    c = C(); out = enrich_from_pending(c, {"dividend_per_share": 8, "event_id": "a"})
    assert out.dividend_per_share == 0 and out.confidence == "review"


def test_revision_applied_once_and_logged(tmp_path):
    from collector import revisions as rv
    rows = [dict(ticker="OKOMUOIL", company="Okomu", dividend_per_share="2", dividend_type="interim", qualification_date="2024-11-14",
                 payment_date="2024-11-18", event_id="x")]
    p = tmp_path / "n.json"
    rv.record_notice("https://x/42512_OKOMU_CHANGE.pdf", "42512 OKOMU CHANGE IN THE PROPOSED INTERIM DIVIDEND PAYMENT DATE OCTOBER 2024", "OKOMUOIL",
                     "The initial payment date was set for the 18th of November 2024. It is now rescheduled to the 21st of November 2024.", p)
    rows, log = rv.apply_all(rows, p, tmp_path / "log.csv")
    assert rows[0]["payment_date"] == "2024-11-21" and log[0]["result"] == "applied"
    rows, log = rv.apply_all(rows, p, tmp_path / "log.csv")
    assert log[0]["result"] == "already applied"


def test_cancellation_is_never_applied(tmp_path):
    from collector import revisions as rv
    rows = [dict(ticker="X", company="X", dividend_per_share="1", dividend_type="final", qualification_date="2024-05-01", payment_date="2024-05-20", event_id="y")]
    p = tmp_path / "n.json"
    rv.record_notice("u", "X CANCELLATION OF DIVIDEND", "X", "The payment date of 20th of May 2024 is cancelled and will be rescheduled to 5th of June 2024", p)
    rows, log = rv.apply_all(rows, p, tmp_path / "l.csv")
    assert rows[0]["payment_date"] == "2024-05-20" and "cancellation" in log[0]["result"]


def test_gtco_agm_rate_wording_is_read():
    from collector.parse import parse_dividend_pdf
    t = ("Guaranty Trust Holding Company Plc NOTICE OF ANNUAL GENERAL MEETING 2. To declare a dividend; 1. Dividend If approved, dividend will be payable on "
         "Thursday, May 9, 2024, at the rate of ₦2.70 Kobo per every 50 Kobo ordinary share, to Shareholders whose names appear in the Register of Members at the "
         "close of business on Friday, April 26, 2024. ordinary shares of ₦0.50 (fifty Kobo) each ranking pari-passu with the existing ordinary shares")
    e = parse_dividend_pdf(t, "https://x/40890_GTCO_AGM.pdf", "GTCO NOTICES OF ANNUAL GENERAL MEETING", "GTCO")
    assert e.dividend_per_share == 2.7 and not e.unverified     # "N2.70 Kobo": the naira sign wins over the trailing label (decision 3.8.7)


def test_more_real_wordings():
    from collector.parse import parse_dividend_pdf as P
    e = P("Wema Bank Plc RESOLUTIONS PASSED AT AGM it was resolved to pay a dividend of 50 kobo each on all ordinary shares on May 28, 2024 to shareholders on the register of the bank at the close of business on May 9, 2024", "https://x/1.pdf", "A", "WEMABANK")
    assert (e.dividend_per_share, e.qualification_date, e.payment_date) == (0.5, "2024-05-09", "2024-05-28")
    e = P("Nigeria Infrastructure Debt Fund quarterly distribution announcement. The Board approved a quarterly distribution for the period ended March 31, 2025 of 5.43 Naira per Unit. The qualification date of April 22, 2025. The distribution will be paid to eligible unitholders on April 30, 2025", "https://x/2.pdf", "A", "NIDF")
    assert (e.dividend_per_share, e.qualification_date, e.payment_date) == (5.43, "2025-04-22", "2025-04-30")
    e = P("Zenith Corporate Action Announcement. Period Ended December 31, 2024 Proposed Dividend A final dividend of NO0.30 (thirty kobo) per ordinary share Qualification Date October 3, 2024 Payment Date October 17, 2024", "https://x/3.pdf", "A", "ZENITHBANK")
    assert e.dividend_per_share == 0.3


def test_nidf_quarterly_investor_report_is_a_source():
    """The fund's own quarterly report (filed with the NGX as a financial statement) states each distribution."""
    from collector.parse import parse_dividend_pdf as P
    t = ("Quarterly Investor Report For the Quarter ended 31st March 2024 PERFORMANCE For the Reporting Period, the Fund announced a quarterly "
         "distribution of 4.23 Naira per Unit on 5 April 2024 with a qualification date of 12 April 2024. This distribution was paid on 19 April 2024 to unitholders.")
    e = P(t, "https://x/40853_NIGERIA_INFRASTRUCTURE_DEBT_FUND-_QUARTER_1_-_FINANCIAL_STATEMENT_FOR_2024.pdf", "40853 NIGERIA INFRASTRUCTURE DEBT FUND QUARTER 1 FINANCIAL STATEMENT FOR 2024", "NIDF")
    assert (e.dividend_per_share, e.qualification_date, e.payment_date) == (4.23, "2024-04-12", "2024-04-19")
