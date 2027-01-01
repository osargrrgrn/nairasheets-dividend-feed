"""A paper that says it updates another replaces it; an annual report can settle a tax its company's notice left open. All companies are invented."""
import unittest
from collector.assemble import assemble, says_update
from collector.historic_build import of_year
from collector.tax_basis import final_free, year_free


def paper(n, pay, filed, update=False, amount=0.3, q="2026-07-03"):
    return dict(ticker="ORIBA", company="", dividend_per_share=amount, currency="NGN", dividend_type="final", qualification_date=q, payment_date=pay, closure_date="", announcement_date="", registrar="", status="proposed",
                confidence="high", unverified=[], source_url=f"https://x/{n}_ORIBA_PLC-DIVIDEND.pdf", source_title=f"ORIBA PLC DIVIDEND {n}", filed=filed, **({"says_update": True} if update else {}))
day = lambda e: (e.get("payment_date") if isinstance(e, dict) else e.payment_date)


class Updates(unittest.TestCase):
    def test_own_words(self):
        for t in ("Updated Corporate Actions Announcement ORIBA PLC - Updates on the AGM and Payment Dates", "ORIBA PLC Change in Payment Date", "ORIBA PLC: Revised Notice of Dividend", " AMENDMENT TO THE QUALIFICATION DATE AND PAYMENT DATE"): self.assertTrue(says_update(t), t)
        for t in ("Corporate Actions Announcement ORIBA PLC hereby announces as follows", "ORIBA PLC Dividend. Shareholders should send updated bank details", "Change of Registrar ORIBA PLC", "x " * 200 + "updated announcement"): self.assertFalse(says_update(t), t)
    def test_the_later_update_wins(self):
        good, held = assemble([paper(1, "2026-08-03", "2026-04-01"), paper(2, "2026-07-24", "2026-07-16", True)]); self.assertEqual([day(e) for e in good], ["2026-07-24"]); self.assertFalse(held)
    def test_without_those_words_nobody_guesses(self):
        good, held = assemble([paper(1, "2026-08-03", "2026-04-01"), paper(2, "2026-07-24", "2026-07-16")]); self.assertFalse(good); self.assertEqual(len(held), 1)
    def test_an_older_update_does_not_overrule_a_newer_notice(self):
        good, _ = assemble([paper(1, "2026-08-03", "2026-04-01", True), paper(2, "2026-07-24", "2026-07-16")]); self.assertFalse(good)


class YearTax(unittest.TestCase):
    def test_total_of_the_year(self):
        self.assertEqual(year_free(["The total proposed dividend for the year is N32.2 billion, payable out of reserves held for Pioneer Status activities of the company hence will attract no withholding tax.. The next"], 2022), [2021])
        self.assertEqual(year_free(["Total dividend for the year ended 31 December 2019 was paid from pioneer profits and is not subject to withholding tax."], 2021), [2019])
    def test_one_dividend_says_nothing_about_the_other(self):
        self.assertEqual(year_free(["The additional dividend proposed is payable from the pioneer profits and is not subject to deduction of withholding tax."], 2022), [])
    def test_the_final_one_is_settled_alone(self):
        s = ["The additional dividend proposed is payable from the pioneer profits and is not subject to deduction of withholding tax. The proposed dividend is subject to approval."]; self.assertEqual((final_free(s, 2022), year_free(s, 2022)), ([2021], []))
        self.assertEqual(final_free(["The final dividend is subject to withholding tax."], 2022), [])
    def test_taxed_or_not_pioneer(self):
        self.assertEqual(year_free(["The total dividend for the year is N2 per share, from pioneer profits, subject to withholding tax."], 2022), [])
        self.assertEqual(year_free(["The total dividend for the year is N2 per share. Our bonds are not subject to withholding tax."], 2022), [])
    def test_year_of_a_dividend(self):
        r = lambda k, d: dict(dividend_type=k, qualification_date=d, payment_date="", filed="")
        self.assertEqual((of_year(r("interim", "2021-11-10")), of_year(r("final", "2022-04-01")), of_year(r("dividend", "2022-04-01"))), ([2021], [2021], []))


if __name__ == "__main__": unittest.main()
