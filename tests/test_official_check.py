"""Fictional companies and amounts."""
import unittest
from collector.official_check import disagree
from collector.parse import normalize_number_words, parse_dividend_pdf, words_against_figure

MARKS = {"ZUMA": [["2025-06-12", {"exDiv": "2025-06-11", "final": "1.50"}, "daily"]], "KADE": [["2025-06-12", {"exDiv": "2025-06-11", "final": "0.17"}, "daily"]]}
ev = lambda t="ZUMA", a=1.5, q="2025-06-10", c="NGN": dict(ticker=t, dividend_per_share=a, qualification_date=q, currency=c)


class Official(unittest.TestCase):
    def check(self, *e): return disagree(list(e), MARKS, {"OLDZ": "ZUMA"})
    def test_agreement_and_disagreement(self): self.assertEqual(self.check(ev()), {}); self.assertIn("1.5", self.check(ev(a=0.5))[0])
    def test_not_covered_is_left_alone(self): self.assertEqual(self.check(ev(t="NOBODY", a=9), ev(a=9, q="2025-01-10"), ev(a=0.02, c="USD"), ev(a=9, q="")), {})
    def test_two_dividends_of_one_day_printed_as_one(self): self.assertEqual(self.check(ev(a=1.0), ev(a=0.5)), {}); self.assertEqual(len(self.check(ev(a=1.0), ev(a=0.7))), 2)
    def test_the_list_prints_one_of_two_dividends_of_a_day(self): self.assertEqual(self.check(ev(a=1.5), ev(a=0.5)), {})
    def test_two_decimals(self): self.assertEqual(self.check(ev(t="KADE", a=0.165)), {})
    def test_former_symbol(self): self.assertEqual(list(self.check(ev(t="OLDZ", a=0.5))), [0])


class Words(unittest.TestCase):
    def test_disagree(self):
        for t, d in (("A Dividend of 112K (one and half Kobo) per share", 1.12), ("a dividend of N0.50 (One Naira Fifty Kobo) per share", 0.5), ("25 kobo (Fifteen Kobo)", 0.25)): self.assertTrue(words_against_figure(t, d), t)
    def test_a_comma_between_naira_and_kobo(self):
        for t in ("One Naira, fifty kobo", "One Naira fifty kobo", "One Naira, and fifty kobo"): self.assertEqual(normalize_number_words(t), "N1.50", t)
        r = parse_dividend_pdf("Zuma Plc Corporate Action Announcement Proposed Dividend An Interim dividend of One Naira, fifty kobo (N1.50k) per 50 kobo ordinary share. Qualification Date 8 August 2025 Payment Date 18 August 2025", "https://x/1_ZUMA.pdf")
        self.assertEqual(r.dividend_per_share, 1.5)
    def test_agree_or_say_nothing(self):
        for t, d in (("N1.50 (One Naira Fifty Kobo)", 1.5), ("25k (Twenty-Five Kobo) per share", 0.25), ("N2.00 (Two Naira only)", 2.0), ("50 kobo (Fifty Kobo each)", 0.5), ("N1.50 (subject to approval)", 1.5), ("10 shares (twenty kobo)", 0.2), ("1.5 kobo (one and a half kobo)", 0.015)): self.assertIsNone(words_against_figure(t, d), t)


if __name__ == "__main__": unittest.main()
