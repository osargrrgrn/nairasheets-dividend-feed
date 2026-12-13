from collector.parse import parse_dividend_pdf

def test_ngxgroup_style_notice():
    text = """
    NIGERIAN EXCHANGE GROUP PLC hereby announce as follows:
    Proposed Dividend
    A Dividend of ₦2 (Two Naira) per ordinary share of 0.50 kobo each,
    subject to shareholders' approval and deduction of appropriate withholding tax,
    will be paid to shareholders whose names appear in the Register of Members as at
    the close of business on 10 April 2026.
    Closure of Register
    13 April 2026
    Qualification Date
    10 April 2026
    Payment Date
    29 April 2026
    """
    event = parse_dividend_pdf(
        text,
        "https://doclib.ngxgroup.com/Financial_NewsDocs/example.pdf",
        "NIGERIAN EXCHANGE GROUP PLC - DIVIDEND ANNOUNCEMENT",
        "NGXGROUP",
    )
    assert event.dividend_per_share == 2.0
    assert event.currency == "NGN"
    assert event.qualification_date == "2026-04-10"
    assert event.payment_date == "2026-04-29"


def test_dprp_refinery_notice_resolves_ticker_and_dates():
    from collector.tickers import resolve_ticker
    title = "DPRP - Corporate Actions Announcement Q3 2026"
    assert resolve_ticker("DPRP", title) == "DANGREF"
    text = """
    DANGOTE PETROLEUM REFINERY & PETROCHEMICALS FZE
    CORPORATE ACTIONS ANNOUNCEMENT
    Proposed Dividend
    An Interim Dividend of ₦16.00 for every ordinary share, subject to
    deduction of appropriate withholding tax and formal approval.
    Proposed Bonus NIL
    Qualification Date
    Shareholders whose names appear in the Register of Members as at the
    close of business on 15 January 2027 will qualify for the dividend.
    Closure of Register
    The Register of Members will be closed from 18 January to 22 January 2027, both dates inclusive.
    Payment Date
    Dividends will be paid electronically on 29 January, 2027 to shareholders who have
    completed the e-dividend registration.
    """
    event = parse_dividend_pdf(text, "https://doclib.ngxgroup.com/Financial_NewsDocs/DPRP_-_Corporate_Actions_Announcement_Q3_2026.pdf", title, "DANGREF")
    assert event.ticker == "DANGREF"
    assert event.dividend_per_share == 16.0
    assert event.dividend_type == "interim"
    assert event.qualification_date == "2027-01-15"
    assert event.payment_date == "2027-01-29"
    assert event.closure_date == "2027-01-18"


def test_closure_range_across_year_end():
    from collector.parse import extract_closure_date
    assert extract_closure_date("The Register of Members will be closed from 29 December to 2 January 2027.") == "2026-12-29"
    assert extract_closure_date("The register of members shall be closed from 18th to 22nd January 2027.") == "2027-01-18"


def test_payment_pattern_does_not_take_qualification_date():
    from collector.parse import extract_payment_date
    text = ("The dividend will be paid to shareholders whose names appear in the "
            "Register of Members at the close of business on 15 January 2027.")
    assert extract_payment_date(text) == ""
