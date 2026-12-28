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
