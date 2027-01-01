"""Amounts on the one-page NGX form and amounts proved by their words. Invented companies only."""
import unittest
from collector.parse import parse_dividend_pdf

F = "BLUE KITE FOODS PLC Closure of Register - Year Ended 31 December 2014 {} Proposed Bonus: Nil Qualification Date: 13th May, 2015 Closure Date: 14th May 2015 AGM Date: 11th June, 2015 Payment Date: 12th June 2015"
A = "BLUE KITE FOODS PLC hereby announce as follows: Proposed Dividend A Final Dividend of {} per ordinary share of 50 kobo each, subject to appropriate withholding tax and approval will be paid to shareholders whose names appear in the Register of Members as at the close of business on 12th July 2024. Proposed Bonus Nil Qualification Date 12th July 2024 Payment Date On 31st July 2024, dividends will be paid electronically"


def read(t): return parse_dividend_pdf(t, "https://x/1_BLUE_KITE.pdf", "BLUE KITE FOODS PLC CORPORATE ACTION", "BLUEKITE")


class Forms(unittest.TestCase):
    def test_read(self):
        for box, want in {"Proposed Dividend: 75k": .75, "PROPOSED DIVIDEND - 3.5KOBO": .035, "DIVIDEND (Final):- 660k": 6.6, "Proposed Dividend: N0.15k (Fifteen Kobo)": .15, "Proposed Distribution: ₦10/unit": 10, "2. Proposed Dividend: 35k 3.": .35}.items():
            e = read(F.format(box)); self.assertEqual((e.dividend_per_share, e.currency), (want, "NGN"), box)

    def test_left_alone(self):
        for box in ("Proposed Dividend: Nil", "Proposed Dividend: N190.31 MILLION", "Proposed Dividend: 0.075k", "Proposed Dividend: 75", "Proposed Dividend: to be advised", "Proposed Dividend: 2013", "Total dividend 75k paid last year"):
            e = read(F.format(box)); self.assertEqual(e.dividend_per_share, 0, box)

    def test_two_boxes_are_two_amounts(self):
        e = read(F.format("DIVIDEND (Interim):- 5k DIVIDEND (Final):- 20k")); self.assertTrue(e.dividend_per_share == 0 or e.unverified or e.confidence == "review")

    def test_words_prove_the_unit(self):
        for t, want in {"2.00 (Two Naira)": 2.0, "0.75 (Seventy-Five Kobo)": .75, "twenty-five (25) kobo": .25}.items():
            self.assertEqual(read(A.format(t)).dividend_per_share, want, t)

    def test_words_that_disagree_prove_nothing(self):
        for t in ("2.00 (Three Naira)", "0.75 (Seventy Kobo)", "2.00"):
            e = read(A.format(t)); self.assertTrue(e.dividend_per_share == 0 or e.unverified or e.confidence == "review", (t, e.dividend_per_share, e.confidence))

    def test_dates_behind_form_labels(self):
        e = read("NAME OF COMPANY: BLUE KITE FOODS PLC DIVIDEND (Final):- 660k BONUS: - Nil QUALIFICATION DATE: - April 28, 2015 CLOSURE OF REGISTER (Dividend):- April 29-30, 2015 PAYMENT DATE:- June 4, 2015 SUBMITTED BY: A Person")
        self.assertEqual((e.dividend_per_share, e.qualification_date, e.payment_date), (6.6, "2015-04-28", "2015-06-04"))
        e = read("BLUE KITE FOODS PLC 1. Proposed Dividend: 35k 2. Proposed Bonus: Nil 3. Qualification Date: 17 July, 2015 5. AGM Date: 13 August, 2015 6. Dividend payment: 18 August, 2015")
        self.assertEqual((e.dividend_per_share, e.qualification_date, e.payment_date), (.35, "2015-07-17", "2015-08-18"))

    def test_dividend_payment_without_a_date_is_not_a_payment_date(self):
        e = read("BLUE KITE FOODS PLC Proposed Dividend: 35k Proposed Bonus: Nil Qualification Date: 17 July, 2015 Dividend payment: to be advised AGM Date: 13 August, 2015"); self.assertEqual(e.payment_date, "")

    def test_a_yearly_total_is_not_the_dividend(self):
        for total in ("twenty-five (25) Kobo", "25 kobo", "N0.25"):
            e = read(f"NOTICE OF ANNUAL GENERAL MEETING BLUE KITE FOODS PLC The Board of Directors has recommended a dividend of N0.15 that is 15Kobo per ordinary share of 50Kobo, payable less withholding tax, to shareholders on the register at the close of business on 29th of April 2026. Payment Date: 21st May 2026. "
                     f"An interim dividend of ten (10) Kobo per ordinary share of 50Kobo had earlier been paid on 27th August 2025. This would bring the total of dividend paid against 2025 to {total} per ordinary share of 50kobo.")
            self.assertEqual((e.dividend_per_share, e.unverified), (.15, []), total)


if __name__ == "__main__": unittest.main()
