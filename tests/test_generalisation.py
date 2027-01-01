"""Company-independent tests. Every issuer here is invented. Each rule is shown where it must apply AND where it must leave the document alone."""
import itertools
import random

import pytest

from collector.assemble import assemble, make_reading
from collector.parse import parse_dividend_pdf

ISSUERS = [("Zubaru Mills Plc", "ZUBARU"), ("Okpella Salt Works Plc", "OKPSALT"), ("Tarkwa Bay Shipping Plc", "TARKWA"), ("Mambilla Tea Estates Plc", "MAMTEA")]


def announcement(clause, issuer=0, q="14 May, 2031", p="4 June, 2031", title="CORPORATE ACTION ANNOUNCEMENT", month="APRIL 2031"):
    name, tk = ISSUERS[issuer]
    text = (f"Corporate Action Announcement {name} hereby announces as follows: Period Ended 31 December, 2030 Proposed Dividend {clause} subject to appropriate withholding tax and approval, "
            f"will be paid to shareholders whose names appear in the Register of Members as at the close of business on {q}. Closure of Register The Register will be closed after that date. "
            f"Qualification Date {q}. Payment Date On {p}, dividends will be paid electronically")
    return parse_dividend_pdf(text, f"https://x/{name}-{title}-{month}.pdf".replace(" ", "_"), f"{name.upper()}-{title} CORPORATE ACTIONS {month}", tk)


def ok(e, amount):
    assert e.dividend_per_share == pytest.approx(amount), (e.dividend_per_share, e.unverified)
    assert not e.unverified, e.unverified


def held(e):
    assert any(u.startswith("dividend_per_share") for u in e.unverified) or e.dividend_per_share == 0, (e.dividend_per_share, e.confidence)


# ---- face value of the share is never the dividend ----
@pytest.mark.parametrize("face", ["50 kobo", "50k", "5 0k", "5 0 kobo", "25 kobo", "2 5k", "N0.50", "N1.00", "₦0.50 kobo"])
@pytest.mark.parametrize("amount,value", [("7 kobo", 0.07), ("N2.35", 2.35), ("₦14.60", 14.60), ("120 kobo", 1.20)])
def test_face_value(face, amount, value):
    ok(announcement(f"A Final Dividend of {amount} per ordinary share of {face} each,"), value)


@pytest.mark.parametrize("clause", ["A Final Dividend of 50 kobo per ordinary share of 50 kobo each,", "A Final Dividend of N0.50 for every share of 50k,"])
def test_a_dividend_equal_to_the_face_value_is_kept(clause):
    ok(announcement(clause), 0.50)


@pytest.mark.parametrize("unit", ["per N1.00 ordinary share", "per 50 kobo ordinary share", "for every 1 (One) share", "for each ordinary share", "per every ordinary share of 50 kobo each", "for every share", "per unit"])
def test_ways_of_naming_the_share(unit):
    ok(announcement(f"A Final Dividend of N1.70k {unit},", issuer=1), 1.70)
    ok(announcement(f"A Final Dividend of 25kobo {unit},", issuer=1), 0.25)


@pytest.mark.parametrize("wording,unit,value", [("₦0. 37", "per unit", 0.37), ("N0. 37", "for every unit held", 0.37), ("N4 .15k", "per ordinary share", 4.15), ("N12. 5", "per share", 12.5), ("US$0. 045", "per ordinary share", 0.045)])
def test_an_amount_split_at_the_decimal_point(wording, unit, value):
    """Funds, REITs and companies alike."""
    ok(announcement(f"A Final Dividend of {wording} {unit},", issuer=1), value)


@pytest.mark.parametrize("text", ["The minimum subscription is N5. 10 unitholders attended.", "Fees rose to N12. 30 June 2031 is the year end."])
def test_separate_sentences_are_not_joined_into_an_amount(text):
    from collector.parse import normalize_ngx_dividend_text
    assert "5.10" not in normalize_ngx_dividend_text(text) and "12.30" not in normalize_ngx_dividend_text(text)


def test_split_key_words():
    e = announcement("A Final Divi dend of N1.70 per ordi nary share,")
    ok(e, 1.70)
    from collector.parse import extract_payment_date, normalize_ngx_dividend_text
    assert extract_payment_date(normalize_ngx_dividend_text("dividend of 9 kobo per share pa yable on 12 June 2031 to shareholders")) == "2031-06-12"


@pytest.mark.parametrize("q", ["Ma y 14, 2031", "M ay 14, 2031", "14 Ma y 2031"])
def test_split_month_names(q):
    assert announcement("A Final Dividend of N1.70 per share,", q=q).qualification_date == "2031-05-14"


# ---- already paid interims and annual totals ----
@pytest.mark.parametrize("extra", [
    "in addition to the interim dividend of N0.40 already paid,", "bringing the total dividend for the year to N1.90 per share,", "having paid an interim dividend of 40 kobo per share,",
    "(together with the interim dividend of N0.40 per share previously paid, the total dividend for the year is N1.90 per share),",
    "which, when combined with the interim dividend of 40 kobo per share paid in September 2030, brings the total dividend to N1.90 per share,"])
def test_previous_interim_and_annual_total_are_ignored(extra):
    e = announcement(f"A Final Dividend of N1.50 per ordinary share, {extra}", issuer=1)
    ok(e, 1.50)
    assert e.dividend_type == "final"


def test_an_interim_paid_earlier_does_not_name_the_new_dividend():
    e = announcement("A dividend of 15 kobo per ordinary share of 50 kobo each. Please note that an interim dividend of ten (10) kobo per ordinary share had earlier been paid on 27 August 2030. The dividend is", issuer=3, title="NOTICE")
    assert e.dividend_per_share == 0.15 and "interim" not in e.dividend_type


def test_a_new_interim_is_not_mistaken_for_a_paid_one():
    e = announcement("An Interim Dividend of N0.40 per ordinary share,", issuer=1)
    ok(e, 0.40)
    assert e.dividend_type == "interim"


# ---- the digit 8 ----
@pytest.mark.parametrize("clause,value", [("A Final Dividend of ₦83.00 per ordinary share,", 83.0), ("A Final Dividend of N80.00 per ordinary share,", 80.0), ("A Final Dividend of N8.25 per ordinary share,", 8.25),
                                          ("A Final Dividend of 83 kobo per ordinary share,", 0.83), ("A Final Dividend of 8 kobo per ordinary share,", 0.08), ("A Final Dividend of 85 kobo per 50 kobo ordinary share,", 0.85),
                                          ("A Final Dividend of N0.83 per ordinary share,", 0.83), ("A Final Dividend of ₦88.88 per ordinary share,", 88.88)])
def test_genuine_amounts_starting_with_eight_are_left_alone(clause, value):
    ok(announcement(clause, issuer=2), value)


@pytest.mark.parametrize("clause", ["A Final Dividend of 84.25 per ordinary share,", "A Final Dividend of 86.00kobo per 50 kobo ordinary share,", "A Final Dividend of 812.75 per ordinary share,"])
def test_an_eight_without_any_currency_sign_is_never_accepted_alone(clause):
    held(announcement(clause, issuer=2))


@pytest.mark.parametrize("clause", ["Dividend of 80.05kobo for every ordinary share,", "A Final Dividend of 80.35 kobo per ordinary share,"])
def test_a_part_of_a_kobo_behind_a_leading_eight_is_held(clause):
    held(announcement(clause, issuer=1))


@pytest.mark.parametrize("clause,value", [("A Distribution of N3.7468 per unit,", 3.7468), ("A Final Dividend of N0.35 per ordinary share,", 0.35), ("A Final Dividend of 85 kobo per ordinary share,", 0.85), ("A Final Dividend of 12.5 kobo per ordinary share,", 0.125)])
def test_precise_naira_amounts_and_whole_kobo_are_not_held(clause, value):
    ok(announcement(clause, issuer=1), value)


# ---- naira and kobo wordings ----
@pytest.mark.parametrize("wording,value", [("N3.45", 3.45), ("₦3.45", 3.45), ("NGN3.45", 3.45), ("N 3.45", 3.45), ("N3.45k", 3.45), ("N3.45 Kobo", 3.45), ("N3.45kobo", 3.45), ("345 kobo", 3.45), ("N3:45kobo", 3.45),
                                           ("N3.45 (Three Naira, Forty-Five Kobo)", 3.45), ("&3.45k", 3.45), ("N12", 12.0), ("N0.09", 0.09), ("9 kobo", 0.09)])
def test_naira_and_kobo_wordings(wording, value):
    ok(announcement(f"A Final Dividend of {wording} per ordinary share,", issuer=3), value)


@pytest.mark.parametrize("wording", ["3.45 kobo", "0.35 kobo", "N45 Kobo", "N1.05 Kobo (fifty kobo)"])
def test_ambiguous_wordings_are_held(wording):
    held(announcement(f"A Final Dividend of {wording} per ordinary share,", issuer=3))


@pytest.mark.parametrize("brk", ["\n", " \n", "\n\n", "  "])
def test_line_breaks_anywhere(brk):
    words = "A Final Dividend of N6.15 per ordinary share of 50 kobo each,".split()
    for i in range(1, len(words)):
        ok(announcement(" ".join(words[:i]) + brk + " ".join(words[i:])), 6.15)


# ---- other currencies stay as declared ----
@pytest.mark.parametrize("wording,value", [("US$0.045", 0.045), ("4.5 US cents", 0.045), ("USD 0.045", 0.045)])
def test_dollar_dividends_stay_in_dollars(wording, value):
    e = announcement(f"A Final Dividend of {wording} per ordinary share,", issuer=2)
    assert (e.currency, e.dividend_per_share) == ("USD", pytest.approx(value))


def test_a_lone_dollar_sign_is_held():
    assert announcement("A Final Dividend of $2.80 per ordinary share of 50 Kobo each,", issuer=1).unverified
    assert not announcement("A Final Dividend of US$2.80 per ordinary share of 50 Kobo each,", issuer=1).unverified


@pytest.mark.parametrize("one,two,total", [("US$0.025 (2.5 Cents)", "US$0.05 (5 Cents)", 0.075), ("US2.5 cents", "US5 cents", 0.075), ("N1.20", "N0.35", 1.55), ("120 kobo", "35 kobo", 1.55)])
def test_a_special_dividend_beside_a_final_is_never_lost(one, two, total):
    e = announcement(f"A Final Dividend of {one} per Ordinary Share of N0.50k each, and a Special Dividend of {two} per Ordinary Share of N0.50k each,", issuer=2)
    assert e.dividend_per_share == pytest.approx(total) and "special" in e.dividend_type
    far = announcement(f"A Final Dividend of {one} per Ordinary Share. " + "The Board thanks all shareholders for their patience and support during a demanding year for the industry. " * 3 + f"The Company also declares a Special Dividend of {two} per Ordinary Share. The dividends are", issuer=2)
    assert far.unverified or far.dividend_per_share == pytest.approx(total)


def test_comma_between_day_and_month():
    e = announcement("A Final Dividend of 25 kobo per share,", q="Wednesday 14, May 2031", p="Friday 6 June, 2031")
    assert (e.qualification_date, e.payment_date) == ("2031-05-14", "2031-06-06")


# ---- missing amounts and dates ----
def test_no_amount_means_no_amount():
    held(announcement("A Final Dividend", issuer=1))


# ---- when the money is paid ----
@pytest.mark.parametrize("sentence", [
    "Payment Date On or around 12 June, 2031 the interim dividend will be paid electronically to shareholders on the register.",
    "If approved, dividend will be paid by 12 June, 2031.",
    "Shareholders whose names appear on the Register of Members as at the close of business on 14 May, 2031, will be credited on Thursday, 12th June 2031.",
    "Shareholders on the Register as at 14 May, 2031 will have their accounts credited immediately after the Annual General Meeting on 12th June 2031.",
    "The dividend is payable electronically on 12 June 2031 to shareholders on the register.",
    "The dividend shall be payable on Thursday , the 12th of June 2031.",
    "The dividend will become payable on 12th June 2031 to shareholders.",
    "The Dividend Payment date in respect of this Interim Dividend shall be on Thursday 12 June 2031.",
    "On 12% June 2031, dividends will be paid electronically to shareholders.",
    "the Directors are authorized to pay the same on Thursday, 12\u201d June 2031 to shareholders.",
])
def test_payment_date_wordings(sentence):
    from collector.parse import extract_payment_date, normalize_ngx_dividend_text
    assert extract_payment_date(normalize_ngx_dividend_text(sentence + " Dated this 3rd day of April 2031.")) == "2031-06-12"


@pytest.mark.parametrize("sentence", [
    "Dividend Payment Date Dated this 3rd day of April 2031 Signed: Company Secretary",
    "Payment date will be announced in due course. Dated this 3rd day of April 2031.",
    "Dividend Announcement Date April 3, 2031 Dividend An Interim Dividend of 9 kobo will be paid to shareholders whose names appear in the Register of Members as at the close of business on 14 May, 2031.",
    "Kindly be informed that the payment date for shareholders listed on the LSE is June 20, 2031.",
    "Payment Date To be communicated once AGM date has been fixed. The Register will be closed from 15 May, 2031.",
])
def test_no_payment_date_is_invented(sentence):
    from collector.parse import extract_payment_date, normalize_ngx_dividend_text
    assert extract_payment_date(normalize_ngx_dividend_text(sentence)) == ""


# ==== building dividends from several documents ====
class E:
    """One document as read by itself."""
    def __init__(self, no, title, amount=0.0, q="", p="", kind="final", cur="NGN", status="proposed", tk="ZUBARU", month="APRIL 2031", flags=()):
        self.ticker, self.company, self.dividend_per_share, self.currency, self.dividend_type = tk, tk.title(), amount, cur, kind
        self.qualification_date, self.payment_date, self.status, self.unverified, self.confidence = q, p, status, list(flags), "high"
        self.source_title, self.source_url = f"{tk} PLC-{title} CORPORATE ACTIONS {month}", f"https://x/{no}_{tk}.pdf"
        self.closure_date = self.announcement_date = self.registrar = ""


ANN, AGM, NOTICE = "CORPORATE ACTION ANNOUNCEMENT", "AGM RESOLUTIONS", "NOTICES OF ANNUAL GENERAL MEETING (AGM)"
Q, P = "2031-05-14", "2031-06-04"


def build(*docs, revisions=None):
    """Every order must give the same answer; returns that answer."""
    rows = [make_reading(d, (revisions or {}).get(i)) for i, d in enumerate(docs)]
    orders = itertools.permutations(rows) if len(rows) <= 5 else (random.Random(n).sample(rows, len(rows)) for n in range(60))
    answers = {repr(assemble(list(o))) for o in orders}
    assert len(answers) == 1, "the reading order changed the result"
    return assemble(rows)


def test_proposal_then_approval():
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70050, AGM, 1.5, Q, "", kind="dividend", status="declared", month="MAY 2031"))
    assert not hold and [(r["status"], r["dividend_type"], r["payment_date"]) for r in pub] == [("declared", "final", P)] and "70050" in pub[0]["source_url"]


def test_a_meeting_notice_is_not_an_approval():
    pub, _ = build(E(70001, ANN, 1.5, Q, P), E(70020, NOTICE, 1.5, Q, P, status="declared"))
    assert pub[0]["status"] == "proposed"


def test_a_final_dividend_without_minutes_stays_proposed_and_an_interim_is_declared():
    assert build(E(70001, ANN, 1.5, Q, P, status="declared"))[0][0]["status"] == "proposed"
    assert build(E(70001, ANN, 1.5, Q, P, kind="interim", status="declared"))[0][0]["status"] == "declared"


@pytest.mark.parametrize("field,other", [("payment_date", "2031-06-25"), ("payment_date", "2031-06-05"), ("qualification_date", "2031-05-15"), ("qualification_date", "2031-05-28")])
def test_unexplained_date_conflicts_are_held_in_every_order(field, other):
    a, b = E(70001, ANN, 1.5, Q, P), E(70050, NOTICE, 1.5, Q, P)
    setattr(b, field, other)
    pub, hold = build(a, b)
    assert not pub and hold[0][field] == "" and any(field in u and "disagree" in u for u in hold[0]["unverified"])


def test_an_approval_alone_does_not_override_a_different_date():
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70050, AGM, 1.5, "2031-05-13", "", status="declared", month="MAY 2031"))
    assert not pub and len(hold) == 1


@pytest.mark.parametrize("title", ["AMENDED CORPORATE ACTION ANNOUNCEMENT", "REVISED DIVIDEND PAYMENT DATE", "CHANGE IN DIVIDEND PAYMENT DATE", "POSTPONEMENT OF DIVIDEND PAYMENT", "RESCHEDULED DIVIDEND PAYMENT"])
def test_an_amendment_replaces_earlier_terms(title):
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70010, NOTICE, 1.5, Q, P), E(70030, title, 1.5, Q, "2031-07-02"))
    assert not hold and pub[0]["payment_date"] == "2031-07-02"


def test_a_document_after_the_amendment_that_disagrees_reopens_the_question():
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70030, "AMENDED CORPORATE ACTION", 1.5, Q, "2031-07-02"), E(70090, AGM, 1.5, Q, "2031-07-09", status="declared", month="MAY 2031"))
    assert not pub and hold


def test_an_amendment_that_names_no_amount():
    rev = {1: dict(old_payment=P, new_payment="2031-07-02", cancelled=False)}
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70030, "CHANGE IN ANNUAL GENERAL MEETING DATE", 0, "", "", kind=""), revisions=rev)
    assert not hold and (pub[0]["dividend_per_share"], pub[0]["payment_date"]) == (1.5, "2031-07-02")


def test_a_notice_without_an_amount_has_no_say_in_the_type():
    """The change notice mentions last year's interim. It still amends the final dividend whose qualification date it repeats."""
    rev = {1: dict(old_payment="", new_payment="2031-07-02", cancelled=False)}
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70030, "CHANGE IN ANNUAL GENERAL MEETING DATE", 0, Q, "2031-07-02", kind="interim"), revisions=rev)
    assert not hold and (pub[0]["dividend_type"], pub[0]["payment_date"]) == ("final", "2031-07-02")


def test_an_amendment_that_could_concern_two_dividends_holds_both():
    rev = {2: dict(old_payment=P, new_payment="2031-07-02", cancelled=False)}
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70002, ANN, 0.6, Q, P, kind="special"), E(70030, "CHANGE IN DIVIDEND PAYMENT DATE", 0, "", "", kind=""), revisions=rev)
    assert not pub and len(hold) == 2


def test_a_change_of_name_is_not_an_amendment():
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70030, "CHANGE OF NAME", 1.5, Q, "2031-07-02"))
    assert not pub and hold


def test_terms_approved_and_repeated_later_replace_the_first_notice():
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70020, ANN, 1.5, "2031-05-19", P), E(70080, AGM, 1.5, "2031-05-19", "", status="declared", month="MAY 2031"))
    assert not hold and pub[0]["qualification_date"] == "2031-05-19"


def test_a_cancellation_is_never_published():
    rev = {1: dict(old_payment=P, new_payment="", cancelled=True)}
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70030, "CANCELLATION OF DIVIDEND", 0, Q, "", kind=""), E(70080, AGM, 1.5, Q, "", status="declared"), revisions=rev)
    assert not pub and any("cancel" in u for u in hold[0]["unverified"])


def test_different_currencies_never_meet():
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70002, ANN, 1.5, Q, P, cur="USD"))
    assert sorted(r["currency"] for r in pub + hold) == ["NGN", "USD"]


def test_an_amount_is_never_supplied_by_another_document():
    pub, hold = build(E(70001, ANN, 0, Q, P), E(60001, ANN, 0.9, "2030-05-14", "2030-06-04", month="APRIL 2030"))
    assert [(r["dividend_per_share"], r["qualification_date"]) for r in pub + hold] == [(0.9, "2030-05-14")]


def test_a_flagged_amount_needs_a_clear_document_with_the_same_amount():
    flag = ("dividend_per_share: OCR",)
    assert not build(E(70001, ANN, 4.25, Q, P, flags=flag))[0]
    assert not build(E(70001, ANN, 4.25, Q, P, flags=flag), E(70002, ANN, 4.25, Q, P, flags=flag))[0]
    assert build(E(70001, ANN, 4.25, Q, P, flags=flag), E(70050, AGM, 4.25, Q, "", status="declared"))[0][0]["payment_date"] == P


def test_quarterly_dividends_of_the_same_amount_stay_apart():
    qs = [("2031-02-10", "2031-03-03"), ("2031-05-12", "2031-06-02"), ("2031-08-11", "2031-09-01"), ("2031-11-10", "2031-12-01")]
    pub, hold = build(*[E(70001 + i, ANN, 0.05, q, p, kind="interim") for i, (q, p) in enumerate(qs)])
    assert len(pub) == 4 and not hold


def test_same_amount_in_two_years_stays_apart():
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(60001, ANN, 1.5, "2030-05-14", "2030-06-04", month="APRIL 2030"), E(60050, AGM, 1.5, "", "", kind="dividend", status="declared", month="MAY 2030"))
    assert {(r["qualification_date"][:4], r["status"]) for r in pub} == {("2030", "declared"), ("2031", "proposed")} and not hold


def test_two_kinds_of_dividend_on_the_same_dates_both_stand():
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70002, ANN, 0.6, Q, P, kind="special"))
    assert sorted(r["dividend_per_share"] for r in pub) == [0.6, 1.5] and not hold


def test_a_single_accounts_document_is_not_enough():
    pub, hold = build(E(70001, "QUARTER 5 - FINANCIAL STATEMENT FOR 2030", 1.5, Q, P))
    assert not pub and "second official document" in hold[0]["unverified"][0]


def test_two_half_dated_documents_make_one_dividend_only_when_nothing_else_fits():
    a = E(70001, "OUTCOME OF BOARD MEETING", 1.5, "", P); b = E(70050, AGM, 1.5, Q, "", status="declared", kind="dividend")
    pub, hold = build(a, b)
    assert not hold and (pub[0]["qualification_date"], pub[0]["payment_date"], pub[0]["status"]) == (Q, P, "declared")
    pub, hold = build(a, b, E(70002, "OUTCOME OF BOARD MEETING", 1.5, "", "2031-07-20"))
    assert not pub and len(hold) == 3
    pub, hold = build(E(70001, "OUTCOME OF BOARD MEETING", 1.5, "", "2031-11-30"), b)
    assert not pub and len(hold) == 2


def test_an_impossible_date_does_not_compete_with_a_possible_one():
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70050, AGM, 1.5, Q, "2030-06-04", status="declared"))      # last year's payment date: a misprint
    assert not hold and pub[0]["payment_date"] == P
    pub, hold = build(E(70001, ANN, 1.5, Q, P), E(70002, NOTICE, 1.5, P, P))      # the payment date also given as the qualification date
    assert not hold and pub[0]["qualification_date"] == Q


def test_minutes_with_full_terms_are_enough_but_a_meeting_notice_is_not():
    d = E(70050, AGM, 1.5, Q, P, status="declared"); d.confidence = "source_review"
    assert build(d)[0][0]["status"] == "declared"
    d = E(70020, NOTICE, 1.5, Q, P); d.confidence = "source_review"
    assert not build(d)[0]


def test_nothing_carries_over_from_the_document_read_before():
    quiet = "CHANGE OF ANNUAL GENERAL MEETING DATE The meeting will now hold on 9 June, 2031. If approved, dividend will be paid on 12 June, 2031 to shareholders on the register at the close of business on 14 May, 2031."
    def kind_after(clause):
        announcement(clause)
        return parse_dividend_pdf(quiet, "u", "ZUBARU MILLS PLC-CHANGE OF MEETING DATE", "ZUBARU").to_dict()
    assert kind_after("An Interim Dividend of N0.40 per ordinary share,") == kind_after("A Final Dividend of N1.50 per ordinary share,") == kind_after("A Special Dividend of N9 per ordinary share,")


def test_random_piles_of_documents_never_depend_on_order():
    rnd = random.Random(2031)
    for _ in range(60):
        docs = []
        for n in range(rnd.randint(3, 9)):
            docs.append(E(rnd.choice([70001 + n, 71000 - n]), rnd.choice([ANN, AGM, NOTICE, "AMENDED CORPORATE ACTION", "QUARTER 5 FINANCIAL STATEMENT"]), rnd.choice([0, 1.5, 1.5, 0.6]),
                          rnd.choice(["", Q, "2031-05-13", "2031-05-28", "2031-08-14"]), rnd.choice(["", P, "2031-06-05", "2031-09-04"]), kind=rnd.choice(["final", "dividend", "interim"]),
                          status=rnd.choice(["proposed", "declared"]), flags=rnd.choice([(), (), ("dividend_per_share: x",)])))
        rows = [make_reading(d) for d in docs]
        assert len({repr(assemble(rnd.sample(rows, len(rows)))) for _ in range(12)}) == 1


def test_production_code_names_no_test_company_or_document():
    """The reader and the builder may not depend on a particular filing."""
    import pathlib, re
    root = pathlib.Path(__file__).resolve().parents[1] / "collector"
    for f in ("assemble.py", "reconcile.py", "revisions.py"):
        code = "\n".join(l for l in (root / f).read_text().splitlines())
        assert not re.search(r"[\"'](?:\d{5})[\"'_]", code), f
        assert not re.search(r"ticker[\"')\]]*\s*(?:==|in)\s*[(\[{]?\s*[\"'][A-Z]{3,}", code), f


# ---- found by the unseen sample of Pass 3.8.8 ----
@pytest.mark.parametrize("mark", ['"', "”", "*", "°", "'", "™", "th"])
@pytest.mark.parametrize("link", [" of ", " day of ", " "])
def test_a_scan_mark_after_the_day_does_not_hide_the_date(mark, link):
    from collector.parse import extract_qualification_date, normalize_ngx_dividend_text
    t = normalize_ngx_dividend_text(f'Qualification Date Friday, 14{mark}{link}March 2031. Payment Date On Monday, 14{mark} April 2031, dividends will be paid electronically')
    assert extract_qualification_date(t) == "2031-03-14"


def test_a_quoted_number_is_not_turned_into_a_date():
    from collector.parse import normalize_ngx_dividend_text
    assert "12th" not in normalize_ngx_dividend_text('Resolution "12" was passed. May 2031 is the next meeting.')


def test_qualifying_and_payment_on_one_day_is_held():
    from collector.parse import parse_dividend_pdf
    e = parse_dividend_pdf("KOLA PLC hereby announces as follows: A Final Dividend of N1.40 per 50 kobo ordinary share, subject to withholding tax, will be paid to shareholders on the Register. Qualification Date 14 April 2031 Payment Date 14 April 2031", "https://x/1.pdf", "KOLA PLC-CORPORATE ACTION ANNOUNCEMENT", "KOLA")
    assert any("also the payment date" in u for u in e.unverified) and e.confidence == "review"
