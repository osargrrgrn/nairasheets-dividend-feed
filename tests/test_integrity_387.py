"""Pass 3.8.7 regression tests: what each amount in a notice means, and the independent credit check."""
from collector.parse import parse_dividend_pdf
from collector import credit_check


def _one(text, title, ticker):
    return parse_dividend_pdf(text, "https://x/1_x.pdf", title, ticker)


def test_fidelity_previously_paid_interim_is_not_a_new_dividend():
    t = ("Dividend The Directors declared and paid an interim dividend of 85 Kobo per Ordinary Share of 50 Kobo each on 32,000,000,000 shares for the half-year period ended June 30, 2024. "
         "If the proposed final dividend of N1.25 only per Ordinary Share of 50 Kobo each on 50,200,000,000 shares (bringing the total dividend for the financial year ended December 31, 2024 to N89,950,000,000.00) is approved, "
         "the final dividend will be paid on April 29, 2025 to shareholders whose names appear in the Register of Members at the close of business on April 15, 2025.")
    e = _one(t, "FIDELITY BANK PLC- NOTICES OF ANNUAL GENERAL MEETING (AGM)", "FIDELITYBK")
    assert e.dividend_per_share == 1.25 and e.dividend_type == "final"
    assert e.qualification_date == "2025-04-15" and e.payment_date == "2025-04-29"


def test_total_for_the_year_is_not_the_dividend():
    t = ("Proposed Dividend A final Dividend of N 15 per 2 kobo ordinary share has been proposed (bringing the total dividend for the year ended 31 December 2025 to N20), subject to withholding tax. "
         "It will be paid to shareholders whose names appear in the Register of Members as at the close of business on 8 April 2026. Qualification Date 8 April 2026 Payment Date On or around 5 May 2026, dividends will be paid")
    e = _one(t, "MTN NIGERIA COMMUNICATIONS PLC-FINAL DIVIDEND", "MTNN")
    assert e.dividend_per_share == 15.0 and e.dividend_type == "final"


def test_ocr_eight_before_k_suffix_is_the_naira_sign_and_agrees_with_the_other_amount():
    t = ("GTCO has announced a final dividend at a rate of N11.76K per Ordinary Share of 50 Kobo to be paid to shareholders whose names appear in the Register of Members as at the close of business on April 13, 2026. "
         "Proposed Dividend A Final Dividend in the sum of 811.76K per Ordinary Share of 50 Kobo, subject to withholding tax, will be paid. Qualification Dates Close of business on: April 13, 2026. Payment Date On April 28, 2026, dividend will be paid electronically")
    e = _one(t, "GTCO - CORPORATE ANNOUNCEMENT", "GTCO")
    assert e.dividend_per_share == 11.76 and not e.unverified


def test_final_dividend_with_a_30_kobo_interim_mentioned_is_the_70_kobo_final():
    t = ("The following resolutions were proposed and approved by the shareholders: 2. A final dividend of N12.6 billion in respect of the year-ended December 31, 2025, i.e., 70 kobo per share to be paid to all shareholders registered as of the close of business on April 7, 2026. "
         "This is in addition to the interim dividend of 30 kobo paid at half-year of 2025, bringing the total dividend for the 2025 financial year to N1.00 per share.")
    e = _one(t, "UNITED CAPITAL PLC - 2026 AGM RESOLUTIONS", "UCAP")
    assert e.dividend_per_share == 0.70 and e.dividend_type == "final"


def test_interim_and_special_in_us_cents_in_one_notice_are_both_counted():
    t = ("Seplat Energy today announces an interim dividend at a rate of US5 cents (United States Five cents) and a special dividend of US2.5cents (United States Two point Five cents) per Ordinary Share to be paid "
         "to shareholders whose names appear in the Register of Members as at the close of business on November 13, 2025. Qualification Date Close of Business on November 13, 2025. Payment Date On November 28, 2025 the dividend will be paid.")
    e = _one(t, "SEPLAT ENERGY PLC-Q3 2025 INTERIM AND SPECIAL DIVIDEND PAYMENT", "SEPLAT")
    assert e.currency == "USD" and abs(e.dividend_per_share - 0.075) < 1e-9 and e.dividend_type == "interim+special" and not e.unverified


def test_credit_check_flags_extra_amount_and_keeps_two_genuine_interims():
    ref = [dict(ticker="FIDELITYBK", dividend_per_share="1.25", qualification_date="2025-04-15", payment_date="2025-04-29"),
           dict(ticker="PRESCO", dividend_per_share="20", qualification_date="2025-11-07", payment_date="2025-11-21"),
           dict(ticker="PRESCO", dividend_per_share="10", qualification_date="2025-11-07", payment_date="2025-11-21")]
    feed = [dict(ticker="FIDELITYBK", dividend_per_share="1.25", qualification_date="2025-04-15", payment_date="2025-04-29"),
            dict(ticker="FIDELITYBK", dividend_per_share="0.85", qualification_date="2025-04-15", payment_date="2025-04-29"),
            dict(ticker="PRESCO", dividend_per_share="20", qualification_date="2025-11-07", payment_date="2025-11-21"),
            dict(ticker="PRESCO", dividend_per_share="10", qualification_date="2025-11-07", payment_date="2025-11-21")]
    out = credit_check.check(ref, feed)
    sm = credit_check.summary(out)
    assert (sm["reference"], sm["exact"], sm["conflict_free"], sm["exact_with_extra_rows"]) == (3, 3, 2, 1)
    assert out[0]["extra"] and not out[1]["extra"] and not out[2]["extra"]


def test_final_dividend_is_not_summed_with_an_interim_that_was_already_paid():
    t = ("IV. Proposed Dividend/Payment Date The Board of Directors are recommending a final dividend of 100 kobo per every 50 kobo ordinary share, payable less Withholding Tax, "
         "(bringing the total dividend for the year to 120 kobo, with the interim dividend of 20 kobo per every 50 kobo ordinary share already paid). "
         "If approved the dividend will be paid electronically on 22 May 2025 to shareholders whose names appear on the Register of Members as of 24 April 2025.")
    e = _one(t, "BERGER PAINTS NIGERIA PLC- NOTICES OF ANNUAL GENERAL MEETING (AGM) APRIL 2025", "BERGER")
    assert e.dividend_per_share == 1.0 and e.dividend_type == "final"


def test_resolution_with_a_past_interim_is_not_typed_interim():
    t = ("The following resolutions were duly passed: 2. That a dividend payment of 65 Kobo per every 50Kobo ordinary share be and is hereby declared payable to members whose names appear in the Register of Members "
         "at the close of business on June 12, 2024, bringing total dividend paid for the 2023 financial year to 80 Kobo, having paid an interim dividend of 15Kobo.")
    e = _one(t, "CUSTODIAN INVESTMENT PLC ANNUAL GENERAL MEETING RESOLUTIONS", "CUSTODIAN")
    assert e.dividend_per_share == 0.65 and e.dividend_type != "interim"


def test_credit_check_catches_identical_duplicates_and_wrong_currency():
    ref = [dict(ticker="ZENITHBANK", amount="4", qual="2025-04-10", pay="2025-04-30"), dict(ticker="AIRTELAFRI", amount="0.05", qual="2025-06-01", pay="2025-07-01", currency="USD")]
    row = dict(ticker="ZENITHBANK", dividend_per_share="4", currency="NGN", qualification_date="2025-04-10", payment_date="2025-04-30")
    air = dict(ticker="AIRTELAFRI", dividend_per_share="0.05", currency="NGN", qualification_date="2025-06-01", payment_date="2025-07-01")
    out = credit_check.check(ref, [row, dict(row), air])
    sm = credit_check.summary(out)
    assert sm["exact"] == 1 and sm["conflict_free"] == 0 and sm["identical_duplicates"] == 1 and sm["wrong_currency_only"] == 1
    assert sm["reference_currency_unverified"] == 1


def test_undated_pending_row_from_another_year_cannot_lend_its_amount():
    from types import SimpleNamespace
    from collector.reconcile import period_compatible
    cand = SimpleNamespace(qualification_date="2026-05-08", payment_date="2026-05-21", closure_date="", announcement_date="", source_title="BUA CEMENT PLC- NOTICES OF ANNUAL GENERAL MEETING (AGM) APRIL 2026")
    old = {"ticker": "BUACEMENT", "dividend_per_share": "2.8", "qualification_date": "", "payment_date": "", "closure_date": "", "announcement_date": "",
           "source_title": "BUA CEMENT PLC RESOLUTIONS PASSED AT THE ANNUAL GENERAL MEETING CORPORATE ACTIONS AUGUST 2023"}
    assert not period_compatible(cand, old)
    undated_no_title = dict(old, source_title="")
    assert not period_compatible(cand, undated_no_title)
    near = dict(old, source_title="BUA CEMENT PLC DIVIDEND ANNOUNCEMENT CORPORATE ACTIONS APRIL 2026")
    assert period_compatible(cand, near)


def test_colon_for_decimal_point_with_kobo_suffix_is_naira():
    t = ("Proposed Dividend A Final Dividend of N1:10kobo for every share of 50k each, (bringing the total dividend for the financial year ended December 31, 2024, to N1:25kobo), subject to appropriate withholding tax and approval, "
         "will be paid to Shareholders whose names appear in the Register of Members as at the close of business on April 14, 2025. Qualification Date April 14, 2025 Payment Date May 2, 2025")
    e = _one(t, "CUSTODIAN INVESTMENT PLC CORPORATE ACTION ANNOUNCEMENT", "CUSTODIAN")
    assert e.dividend_per_share == 1.10 and e.dividend_type == "final"


def test_line_breaks_inside_a_sentence_do_not_hide_the_amount():
    t = ("AIRTEL AFRICA PLC Announcement of Interim Dividend Currency Exchange Rates London and Lagos, 1 November 2024: today confirms the default currency and options on currency election for the  interim dividend \n"
         "(declared by the Board to be 2.6 cents per ordinary share payable on  13 December 2024). The last date to trade shares in order to be entitled to the dividend is 6 November 2024. "
         "Qualification date 8 November 2024. Payment date 13 December 2024.")
    flat = _one(" ".join(t.split()), "AIRTEL AFRICA PLC-ANNOUNCEMENT OF INTERIM DIVIDEND CURRENCY EXCHANGE RATES", "AIRTELAFRI")
    broken = _one(t, "AIRTEL AFRICA PLC-ANNOUNCEMENT OF INTERIM DIVIDEND CURRENCY EXCHANGE RATES", "AIRTELAFRI")
    assert broken.dividend_per_share == flat.dividend_per_share == 0.026
    assert broken.currency == "USD" and broken.dividend_type == "interim"


def test_ikeja_three_kobo_across_line_breaks():
    t = ("Corporate Actions Announcement IKEJA HOTEL PLC hereby announce as follows:\nPeriod Ended 30th September 2025 \nProposed Dividend \nAn Interim Divide nd of 3 kobo for every ordinary share of 50 kobo each , \n"
         "subject to appropriate withholding tax and approval will be paid to shareholders whose names appear in the Register of Members as at the close of business on Friday, November 7, 2025.\n"
         "Qualification Date Friday, November 7, 2025 Payment Date Friday, November 28, 2025")
    e = _one(t, "IKEJA HOTEL PLC - DIVIDEND ANNOUNCEMENT", "IKEJAHOTEL")
    assert e.dividend_per_share == 0.03


def test_ucap_final_without_per_share_wording_and_past_interim_not_borrowed():
    final = ("CORPORATE ACTION ANNOUNCEMENT United Capital Plc hereby announces as follows: Period Ended December 31, 2024 Proposed Dividend A final dividend of N0.50kobo subject to appropriate withholding tax and approval, "
             "will be paid to shareholders whose names appear in the Register of Members as at the close of business on March 14, 2025. Qualification Date March 14, 2025 Payment Date On April 4, 2025")
    e = _one(final, "UNITED CAPITAL PLC - PROPOSED DIVIDEND", "UCAP")
    assert e.dividend_per_share == 0.5 and e.dividend_type == "final"
    both = ("Proposed Dividend An interim dividend of N0.30kobo (N5.4billion) per N0.50 kobo ordinary share was paid at half -year to shareholders . A final d ividend of N0.70kobo (N12.6billion), subject to appropriate "
            "withholding tax and approval, will be paid to shareholders whose names appear in the Register of Members as at the close of business on April 7, 2026, bringing the total dividend for the year to N1.00 per share (N18billion). "
            "Qualification Date April 7, 2026 Payment Date On April 24, 2026")
    e = _one(both, "UNITED CAPITAL PLC - CORPORATE ACTION 2026", "UCAP")
    assert e.dividend_per_share == 0.7 and e.dividend_type == "final"


def test_failed_reading_never_borrows_from_another_event():
    from collector.reconcile import reconcile_evidence
    class C:
        ticker = "AIRTELAFRI"; dividend_per_share = 0.0; currency = "USD"; dividend_type = "interim"; confidence = "review"; unverified = []
        qualification_date = "2024-11-08"; payment_date = "2024-12-13"; closure_date = announcement_date = registrar = status = ""; source_title = "AIRTEL INTERIM DIVIDEND NOVEMBER 2024"
    final_june = {"ticker": "AIRTELAFRI", "dividend_per_share": 0.0357, "currency": "USD", "dividend_type": "final", "qualification_date": "2024-06-21", "payment_date": "2024-07-26", "source_title": "AIRTEL FINAL DIVIDEND JUNE 2024", "event_id": "x"}
    c, matched, _ = reconcile_evidence(C(), [final_june], "AIRTEL INTERIM DIVIDEND NOVEMBER 2024")
    assert c.dividend_per_share == 0.0 and c.confidence == "review"


def test_differing_dates_are_not_resolved_by_picking_earliest_or_latest():
    from collector.pending_resolver import _merge_component
    base = {"ticker": "ZENITHBANK", "dividend_per_share": 3.5, "currency": "NGN", "dividend_type": "final", "payment_date": "2024-05-08"}
    agm_notice = dict(base, event_id="a", qualification_date="2024-04-26", source_title="ZENITH BANK PLC- NOTICES OF ANNUAL GENERAL MEETING APRIL 2024", source_url="u1")
    agm_resolutions = dict(base, event_id="b", qualification_date="2024-04-24", source_title="ZENITH BANK PLC AGM RESOLUTIONS APRIL 2024", source_url="u2")
    merged, conflicts = _merge_component([agm_notice, agm_resolutions])
    assert "qualification_date" in conflicts
    dedicated = dict(base, event_id="c", qualification_date="2024-04-25", source_title="ZENITH BANK PLC CORPORATE ACTION ANNOUNCEMENT APRIL 2024", source_url="u3")
    merged, conflicts = _merge_component([agm_notice, dedicated])
    assert "qualification_date" not in conflicts and merged["qualification_date"] == "2024-04-25"


class _Cand:
    ticker = "AAA"; dividend_per_share = 0.0; currency = "NGN"; dividend_type = ""; confidence = "review"; unverified = []
    qualification_date = payment_date = closure_date = announcement_date = registrar = status = ""; source_title = "AAA AGM RESOLUTIONS JULY 2025"


def test_borrowing_compares_equivalent_dates_only():
    from collector.reconcile import same_event_evidence
    c = _Cand(); c.qualification_date = "2025-06-20"          # candidate has only a qualification date
    other_payment_near = {"payment_date": "2025-06-22", "qualification_date": ""}   # a different event's PAYMENT date happens to sit nearby
    assert not same_event_evidence(c, other_payment_near)
    same_kind = {"qualification_date": "2025-06-22"}
    assert same_event_evidence(c, same_kind)
    far_payment = {"qualification_date": "2025-06-22", "payment_date": "2025-10-01"}
    c.payment_date = "2025-07-10"
    assert not same_event_evidence(c, far_payment)           # one pair agrees but another is months apart


def test_a_notice_with_no_amount_and_no_date_never_becomes_a_dividend():
    """Zenith's July 2026 "interim under consideration" notice took the amount and date of the final dividend already paid in May."""
    from collector.reconcile import same_event_evidence, reconcile_evidence
    c = _Cand()
    row = {"ticker": "AAA", "dividend_per_share": 0.2, "currency": "NGN", "dividend_type": "interim", "qualification_date": "2025-06-25", "payment_date": "2025-07-10", "source_title": "AAA CORPORATE ACTION JUNE 2025", "event_id": "p"}
    assert not same_event_evidence(c, row)
    out, matched, _ = reconcile_evidence(c, [row], "AAA AGM RESOLUTIONS JULY 2025")
    assert out.dividend_per_share == 0.0 and matched is None and out.qualification_date == ""


def test_only_the_borrowed_field_inherits_a_warning():
    from collector.reconcile import reconcile_evidence, flagged_fields
    class C(_Cand):
        dividend_per_share = 0.5; dividend_type = "final"; qualification_date = "2025-03-14"; source_title = "AAA CORPORATE ACTION MARCH 2025"; unverified = []
    donor = _ev(unverified="dividend_per_share: competing amounts [0.5, 0.6]; payment_date: filled from a table", source_title="AAA PLC NOTICE OF AGM MARCH 2025", event_id="d")
    out, matched, _ = reconcile_evidence(C(), [donor], "AAA CORPORATE ACTION MARCH 2025")
    assert matched and out.payment_date == "2025-04-04"
    assert flagged_fields({"unverified": out.unverified}) == {"payment_date"}


def test_an_amount_never_crosses_a_currency():
    from collector.reconcile import reconcile_evidence
    c = _Cand(); c.currency = "NGN"; c.qualification_date = "2024-11-08"
    usd = {"ticker": "AAA", "dividend_per_share": 0.0357, "currency": "USD", "dividend_type": "", "qualification_date": "2024-11-08", "source_title": "AAA NOTICE NOVEMBER 2024", "event_id": "u"}
    out, matched, _ = reconcile_evidence(c, [usd], "AAA NOTICE NOVEMBER 2024")
    assert out.dividend_per_share == 0.0 and matched is None


def test_a_qualification_date_a_year_before_payment_is_held():
    t = ("Corporate Action Announcement TOTALENERGIES MARKETING NIGERIA PLC : Period Ended 31st December, 2024 Proposed Dividend A final Dividend of ₦40.00 per 50 kobo ordinary share, subject to appropriate withholding tax and approval "
         "will be paid to shareholders whose names appear in the Register of Members as at the close of business on the 22nd of April, 2025. Qualification Date 22nd of April, 2024. Payment Date On the 16th of May 2025, dividends will be paid electronically")
    e = _one(t, "TOTALENERGIES MARKETING NIGERIA PLC-CORPORATE ACTION APRIL 2025", "TOTAL")
    assert e.dividend_per_share == 40.0 and e.confidence == "review" and any("qualification_date" in u for u in e.unverified)


def test_resolver_does_not_promote_a_value_only_a_flagged_row_supports():
    from collector.pending_resolver import resolve_pending_events
    base = {"ticker": "TOTAL", "company": "TotalEnergies", "dividend_per_share": 40.0, "currency": "NGN", "dividend_type": "final", "qualification_date": "2025-04-22", "payment_date": "2025-05-16",
            "status": "declared", "source_title": "TOTALENERGIES MARKETING NIGERIA PLC-CORPORATE ACTION APRIL 2025", "source_url": "https://x/43708.pdf", "event_id": "t"}
    clean, _, _ = [None] * 3
    promoted, remaining, _ = resolve_pending_events([dict(base)], [])
    assert any(r["ticker"] == "TOTAL" for r in promoted)          # unflagged: promoted as before
    flagged = dict(base, qualification_date="2024-04-22", unverified=["qualification_date: 2024-04-22 is 389 days from the payment date 2025-05-16; probably misprinted"])
    promoted, remaining, _ = resolve_pending_events([flagged], [])
    assert not any(r["ticker"] == "TOTAL" for r in promoted) and any(r["ticker"] == "TOTAL" for r in remaining)


def _kobo(sentence, title="FCMB GROUP PLC - CORPORATE ACTION ANNOUNCEMENT"):
    t = ("Corporate Action Announcement Period Ended December 31, 2025 Proposed Dividend " + sentence +
         " will be paid to shareholders whose names appear in the Register of Members as at the close of business on April 14, 2026. Qualification Date April 14, 2026 Payment Date April 28, 2026")
    return _one(t, title, "FCMB")


def test_naira_sign_with_two_decimals_and_kobo_label_is_accepted_as_naira():
    for wording, value in [("A final dividend of N0.35 Kobo per ordinary share of 50 kobo each, subject to withholding tax,", 0.35),
                           ("A final dividend of N 0.55 Kobo per ordinary share of 50 kobo each, subject to withholding tax,", 0.55),
                           ("A final dividend of N1.05kobo per ordinary share of 50 kobo each, subject to withholding tax,", 1.05),
                           ("A final dividend of ₦0.35 Kobo per ordinary share of 50 kobo each, subject to withholding tax,", 0.35)]:
        e = _kobo(wording)
        assert e.dividend_per_share == value and e.dividend_type == "final" and not e.unverified, wording


def test_plain_kobo_without_naira_sign_keeps_normal_conversion():
    assert _kobo("A final dividend of 35 kobo per ordinary share of 50 kobo each, subject to withholding tax,").dividend_per_share == 0.35
    assert _kobo("A final dividend of 105 kobo per ordinary share of 50 kobo each, subject to withholding tax,").dividend_per_share == 1.05


def test_one_decimal_and_integer_naira_plus_kobo_stay_under_review():
    one = _kobo("A final dividend of N0.5 kobo per ordinary share of 50 kobo each, subject to withholding tax,")
    assert one.confidence != "high" or one.unverified or one.dividend_per_share != 0.5
    integer = _kobo("A final dividend of N35 Kobo per ordinary share of 50 kobo each, subject to withholding tax,")
    assert integer.dividend_per_share != 0.35 or integer.confidence != "high" or integer.unverified


def test_nominal_share_value_with_kobo_label_is_not_the_dividend():
    e = _kobo("A final dividend of N0.35 Kobo per ordinary share of N0.50 Kobo each, subject to withholding tax,")
    assert e.dividend_per_share == 0.35


def test_kobo_amount_still_ignores_previously_paid_interim():
    e = _kobo("A final dividend of N0.35 Kobo per ordinary share, in addition to the interim dividend of N0.20 Kobo already paid, subject to withholding tax,")
    assert e.dividend_per_share == 0.35 and e.dividend_type == "final"


def test_naira_kobo_amount_contradicted_by_words_stays_under_review():
    e = _kobo("A final dividend of N1.05 Kobo (fifty kobo) per ordinary share of 50 kobo each, subject to withholding tax,")
    assert e.confidence != "high" and any("disagrees" in u for u in e.unverified)
    ok = _kobo("A final dividend of N0.50 Kobo (fifty kobo) per ordinary share of 50 kobo each, subject to withholding tax,")
    assert ok.dividend_per_share == 0.5 and not ok.unverified


def test_afriprud_agm_resolutions_representing_60_kobo_is_read():
    t = ("AFRICA PRUDENTIAL PLC Lagos, Nigeria April 9, 2025 RESOLUTIONS PASSED AT THE ANNUAL GENERAL MEETING At the Annual General Meeting of Africa Prudential Plc, held virtually on Monday, April 7, 2025, "
         "the following resolutions were proposed and duly passed: 2. A dividend payment of ₦1.2 billion, representing 60 kobo per ordinary share of 50 kobo each, was approved for all shareholders whose names appeared in the "
         "Company's Register of Members as of March 21, 2025.")
    e = _one(t, "AFRICA PRUDENTIAL PLC-RESOLUTIONS PASSED AT ANNUAL GENERAL MEETING", "AFRIPRUD")
    assert e.dividend_per_share == 0.6 and e.qualification_date == "2025-03-21"


def test_later_approval_is_not_hidden_by_an_earlier_proposal():
    from collector.run import merge_published_rows, dedupe_published_events
    base = {"ticker": "UCAP", "company": "United Capital", "dividend_per_share": 0.5, "currency": "NGN", "dividend_type": "final", "qualification_date": "2025-03-14", "payment_date": "2025-04-04",
            "confidence": "high", "source_url": "u"}
    proposal = dict(base, status="proposed", source_title="UNITED CAPITAL PLC-PROPOSED DIVIDEND CORPORATE ACTIONS MARCH 2025", event_id="a")
    approval = dict(base, status="declared", source_title="UNITED CAPITAL PLC AGM RESOLUTIONS CORPORATE ACTIONS APRIL 2025", event_id="b")
    for rows in ([proposal, approval], [approval, proposal]):
        out = dedupe_published_events(rows)
        assert len(out) == 1 and out[0]["status"] == "declared"
    approved = dict(approval, status="approved")
    assert merge_published_rows(proposal, approved)["status"] == "approved"


def test_afriprud_change_of_agm_notice_moves_the_payment_date_to_7_april():
    from collector.revisions import read_revision, apply_all, is_revision_notice
    text = ("Lagos, Nigeria, March 27, 2025 NOTICE OF CHANGE IN ANNUAL GENERAL MEETING DATE AND AGENDA The AGM originally scheduled for Monday, 31st March 2025, has been rescheduled. "
            "5. DIVIDEND If the dividend recommended by the Directors is approved by the shareholders at the AGM, dividend will be paid on April 7, 2025. to shareholders whose names appear in the Company's Register of Members "
            "at the close of business on March 21, 2025.")
    title = "AFRICA PRUDENTIAL PLC-CHANGE IN ANNUAL GENERAL MEETING DATE AND AGENDA CORPORATE ACTIONS MARCH 2025"
    assert is_revision_notice(title, 0.0)
    r = read_revision(text)
    assert r["new_payment"] == "2025-04-07" and not r["cancelled"]
    import json, tempfile, pathlib
    d = pathlib.Path(tempfile.mkdtemp())
    (d / "n.json").write_text(json.dumps({"https://x/43453.pdf": dict(title=title, ticker="AFRIPRUD", **r)}))
    row = {"ticker": "AFRIPRUD", "company": "Africa Prudential", "dividend_per_share": 0.6, "currency": "NGN", "dividend_type": "final", "qualification_date": "2025-03-21", "payment_date": "2025-03-31", "status": "declared"}
    out, log = apply_all([row], path=d / "n.json", log_path=d / "log.csv")
    assert out[0]["payment_date"] == "2025-04-07"


def _ev(**k):
    b = {"ticker": "AAA", "company": "AAA Plc", "dividend_per_share": 0.5, "currency": "NGN", "dividend_type": "final", "qualification_date": "2025-03-14", "payment_date": "2025-04-04",
         "status": "declared", "source_url": "https://x/9.pdf", "source_title": "AAA PLC-AGM RESOLUTIONS CORPORATE ACTIONS APRIL 2025", "confidence": "high", "event_id": "e"}
    b.update(k); return b


def test_default_declared_label_does_not_make_a_proposal_approved():
    from collector.run import dedupe_published_events
    from collector.pending_resolver import _merge_component
    prop = _ev(status="proposed", source_url="https://x/1.pdf", source_title="AAA PLC-CORPORATE ACTION ANNOUNCEMENT MARCH 2025")
    for title in ("AAA PLC-_NOTICES_OF_ANNUAL_GENERAL_MEETING_(AGM)_MARCH_2025", "AAA PLC-OUTCOME OF BOARD MEETING", "AAA PLC-_QUARTER_5_-_FINANCIAL_STATEMENT_FOR_2024"):
        other = _ev(source_url="https://x/2.pdf", source_title=title)
        assert dedupe_published_events([prop, other])[0]["status"] == "proposed", title
        assert _merge_component([prop, other])[0]["status"] == "proposed", title
    done = dedupe_published_events([prop, _ev()])[0]
    assert done["status"] == "declared" and done["source_url"] == "https://x/9.pdf"
    assert dedupe_published_events([done, prop])[0]["status"] == "declared"      # and it survives the next run


def test_a_cancellation_is_never_undone_by_a_merge():
    from collector.run import dedupe_published_events
    assert dedupe_published_events([_ev(status="cancelled", source_title="AAA PLC CANCELLATION OF DIVIDEND"), _ev()])[0]["status"] == "cancelled"


def test_approval_needs_the_same_terms_and_an_amount_the_document_states():
    from collector.reconcile import apply_shareholder_approvals
    prop = dict(status="proposed", source_url="https://x/1.pdf", source_title="AAA PLC-CORPORATE ACTION ANNOUNCEMENT")
    def run(**k):
        row = _ev(**prop); apply_shareholder_approvals([row], [_ev(payment_date="", **k)]); return row["status"]
    assert run() == "declared"
    assert run(dividend_per_share=0.6) == "proposed"
    assert run(currency="USD") == "proposed"
    assert run(qualification_date="2024-03-14") == "proposed"
    assert run(unverified=["dividend_per_share: borrowed from z"]) == "proposed"


def test_the_four_verified_status_regressions():
    from collector.reconcile import apply_shareholder_approvals
    for tk, amt, q, title in [("AFRIPRUD", 0.6, "2025-03-21", "43749_AFRICA_PRUDENTIAL_PLC-RESOLUTIONS_PASSED_AT_ANNUAL_GENERAL_MEETING_CORPORATE_ACTIONS_APRIL_2025"),
                              ("UCAP", 0.5, "2025-03-14", "43712_UNITED_CAPITAL_PLC-UNITED_CAPITAL_PLC_AGM_RESOLUTIONS_CORPORATE_ACTIONS_APRIL_2025"),
                              ("UCAP", 0.7, "2026-04-07", "46771_UNITED_CAPITAL_PLC-UNITED_CAPITAL_PLC_-_2026_AGM_RESOLUTIONS"),
                              ("ETERNA", 0.5, "2026-04-13", "46997_ETERNA_PLC.-ETERNA_PLC_33RD_AGM_RESOLUTIONS_CORPORATE_ACTIONS_MAY_2026")]:
        t = dict(ticker=tk, dividend_per_share=amt, qualification_date=q)
        row = _ev(status="proposed", source_title="PROPOSED DIVIDEND", **t)
        apply_shareholder_approvals([row], [_ev(source_title=title, payment_date="", dividend_type="dividend", **t)])
        assert row["status"] == "declared", tk


def test_change_of_agm_notice_is_a_candidate_document():
    from collector.sharepoint_index import _tier
    assert _tier("43453_AFRICA_PRUDENTIAL_PLC-CHANGE_IN_ANNUAL_GENERAL_MEETING_DATE_AND_AGENDA_CORPORATE_ACTIONS_MARCH_2025.pdf") == 1
    assert _tier("50001_AAA_PLC-POSTPONEMENT_OF_AGM_CORPORATE_ACTIONS_MAY_2025.pdf") == 1
    assert _tier("50002_AAA_PLC-CHANGE_OF_NAME_CORPORATE_ACTIONS_MAY_2025.pdf") is None


def test_documents_are_read_oldest_first_in_a_fixed_order():
    from collector.run import select_documents_for_run
    names = ["43749_A_PLC-RESOLUTIONS_PASSED_APRIL_2025.pdf", "43305_A_PLC-CORPORATE_ACTION_MARCH_2025.pdf", "43453_A_PLC-CHANGE_IN_AGM_MARCH_2025.pdf", "A_PLC_AGM_RESOLUTIONS.pdf"]
    items = [{"url": "https://x/" + n, "title": n} for n in names]
    for arr in (items, items[::-1]):
        got, _ = select_documents_for_run(arr, arr, {}, {})
        assert [g["url"][10:15] for g in got][:3] == ["43305", "43453", "43749"]


def test_face_value_with_split_digits_is_not_the_dividend():
    tail = " subject to appropriate withholding tax and approval, will be paid to Shareholders whose names appear in the Register of Members as at the close of business on {q}. Qualification Date {q} Payment Date On {p}, dividend will be paid electronically"
    c = _one("Custodian Investment Plc hereby announces as follows: Period Ended December 31, 2023 Proposed Dividend A Final Dividend of 65kobo for every share of 5 0k each, (bringing the total dividend for the financial year ended December 31, 2023, to 80kobo),"
             + tail.format(q="June 12, 2024", p="June 21, 2024"), "CUSTODIAN INVESTMENT PLC CORPORATE ACTION ANNOUNCEMENT", "CUSTODIAN")
    assert c.dividend_per_share == 0.65 and not c.unverified
    u = _one("UPDC Plc hereby announces as follows: Period Ended December 31, 2024 Proposed Dividend A Final Dividend of 1kobo for every share of 5 0k each" + tail.format(q="April 30, 2025", p="May 14, 2025"), "UPDC PLC CORPORATE ACTION", "UPDC")
    assert u.dividend_per_share == 0.01 and not u.unverified


def test_scanned_naira_sign_read_as_eight_before_a_kobo_label_is_flagged_not_published():
    e = _one("Corporate Actions Announcement VITAFOAM NIGERIA PLC hereby announce as follows: Period Ended 30 September, 2025 Proposed Dividend A Final Dividend of 83.00kobo per 50 kobo ordinary share, subject to appropriate withholding tax and approval "
             "will be paid to shareholders whose names appear in the Register of Members as at the close of business on Friday, 6 February, 2026. Qualification Date Friday 6 February, 2026. Payment Date On Thursday, 5 March 2026, dividends will be paid", "VITAFOAM NIG PLC. CORPORATE ACTIONS", "VITAFOAM")
    assert e.dividend_per_share == 3.0 and e.confidence == "review" and any("dividend_per_share" in u for u in e.unverified)


def test_warnings_survive_being_saved_to_the_pending_file():
    import pathlib, tempfile
    from collector.publish import write_csv, read_csv
    from collector.reconcile import flagged_fields
    from collector.pending_resolver import resolve_pending_events
    row = _ev(unverified=["dividend_per_share: competing amounts [0.5, 0.65]", "payment_date: filled from a table"], source_title="AAA PLC-CORPORATE ACTION ANNOUNCEMENT MARCH 2025")
    f = pathlib.Path(tempfile.mkdtemp()) / "p.csv"
    write_csv(f, [row], with_provenance=True)
    saved = read_csv(f)[0]
    assert flagged_fields(saved) == flagged_fields(row) == {"dividend_per_share", "payment_date"}
    promoted, remaining, _ = resolve_pending_events([saved], [])
    assert not promoted and len(remaining) == 1


def test_resolutions_proposed_and_duly_passed_count_as_approval():
    from collector.run import dedupe_published_events
    from collector.reconcile import apply_shareholder_approvals
    passed = _ev(status="proposed")        # the reader's label for "resolutions were proposed and duly passed"
    prop = _ev(status="proposed", source_url="https://x/1.pdf", source_title="AAA PLC-DIVIDEND ANNOUNCEMENT")
    assert dedupe_published_events([prop, passed])[0]["status"] == "declared"
    alone = dict(passed); apply_shareholder_approvals([alone], []); assert alone["status"] == "declared"


def test_a_fraction_of_a_kobo_is_held():
    e = _kobo("A final dividend of 3.50 kobo per ordinary share of 50 kobo each, subject to withholding tax,")
    assert any("dividend_per_share" in u for u in e.unverified) and e.confidence == "review"
    assert not _kobo("A final dividend of 41.25 kobo per ordinary share of 50 kobo each, subject to withholding tax,").unverified


def test_ampersand_for_the_naira_sign():
    e = _kobo("A Final Dividend of &3.50k for every share of 50 kobo subject to appropriate withholding tax and approval")
    assert e.dividend_per_share == 3.5 and not e.unverified


def test_disputed_dates_and_missed_approvals_are_listed_not_changed():
    from collector.feed_checks import disputed
    row = _ev(status="proposed", source_title="AAA PLC-CORPORATE ACTION")
    same = _ev(payment_date="", source_url="https://x/7.pdf")
    later = _ev(qualification_date="2025-03-18", source_url="https://x/8.pdf", source_title="AAA PLC-CORPORATE ACTION")
    before = dict(row); codes = {c for c, *_ in disputed([row], [same, later])}
    assert codes == {"approved_but_marked_proposed", "disputed_qualification_date"} and row == before


def test_meeting_date_and_register_closing_date_are_not_the_qualification_date():
    from collector.parse import extract_qualification_date as q
    assert q("Resolutions of Members of Transcorp Power Plc at the 13th Annual General Meeting held on Monday, April 27, 2026, at Abuja. 2. A final dividend of N4.00 per ordinary share was approved. Dated 27th day of April 2026") == ""
    zenith = ("3. Closure of Register of Members The Register of Members and Transfer Books of the Company will be closed on April 26, 2024, to enable the Registrar prepare for the payment of dividend. If approved, dividend will be paid "
              "via e-mandate on May 8th, 2024, to shareholders whose names are registered in the register of members at the close of business on April 25th, 2024.")
    assert q(zenith) == "2024-04-25"
    assert q("be declared payable to the shareholders registered in the Company's books as at the close of business on Tuesday, November 25, 2025 subject to tax") == "2025-11-25"
    assert q("paid to shareholders on the Register of Members at the close of business on Wednesday. 30th April 2025 be approved") == "2025-04-30"


def test_stored_approvals_do_not_depend_on_reading_order(tmp_path):
    from types import SimpleNamespace
    from collector.revisions import record_approval, stored_approvals
    from collector.reconcile import apply_shareholder_approvals
    f = tmp_path / "a.json"
    assert record_approval(SimpleNamespace(**_ev(payment_date="")), path=f)
    assert not record_approval(SimpleNamespace(**_ev(source_title="AAA PLC NOTICE OF ANNUAL GENERAL MEETING")), path=f)
    row = _ev(status="proposed", source_title="AAA PLC-CORPORATE ACTION", source_url="https://x/1.pdf")
    apply_shareholder_approvals([row], stored_approvals(f))
    assert row["status"] == "declared"


def test_minutes_without_dates_confirm_status_only_when_one_event_fits():
    from collector.reconcile import apply_shareholder_approvals
    minutes = _ev(ticker="TRANSPOWER", dividend_per_share=4.0, qualification_date="", payment_date="", source_title="TRANSCORP POWER PLC-RESOLUTIONS OF THE 13TH ANNUAL GENERAL MEETING CORPORATE ACTIONS APRIL 2026")
    mk = lambda **k: _ev(ticker="TRANSPOWER", dividend_per_share=4.0, qualification_date="2026-04-13", payment_date="2026-04-28", status="proposed", source_title="AMENDED CORPORATE ACTION", **k)
    row = mk(); apply_shareholder_approvals([row], [minutes])
    assert (row["status"], row["qualification_date"], row["payment_date"]) == ("declared", "2026-04-13", "2026-04-28")
    a, b = mk(), mk(dividend_type="special"); apply_shareholder_approvals([a, b], [minutes])
    assert a["status"] == b["status"] == "proposed"
    old = _ev(ticker="TRANSPOWER", dividend_per_share=4.0, qualification_date="2025-04-13", payment_date="2025-04-28", status="proposed", source_title="X"); apply_shareholder_approvals([old], [minutes])
    assert old["status"] == "proposed"
