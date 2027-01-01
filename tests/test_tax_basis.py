"""Tax on a dividend as the company states it. All companies and amounts are invented."""
import unittest

from collector.tax_basis import basis, is_correction, settle


class Basis(unittest.TestCase):
    def test_one_paper(self):
        for want, t in (("taxed", "a dividend of N0.70 per share, subject to appropriate withholding tax and approval, will be paid"), ("taxed", "7 kobo per share, payable less withholding tax."), ("taxed", "Withholding tax will be deducted at the time of payment."),
            ("exempt", "declared from accumulated pioneer profit, will not be subject to withholding tax."), ("exempt", "payable from the pioneer reserve and not subject to deduction of withholding tax"), ("exempt", "will therefore not be subjected to withholding Tax deductions"),
            ("exempt", "The dividend is exempt from withholding tax."), ("pioneer", "60 kobo per share payable from the pioneer profits will be paid to shareholders"), ("unsaid", "60 kobo per share will be paid to shareholders on the register"),
            ("mixed", "60k per share (composed of 40k from retained pioneer profits and 20k from after tax profit) subject to appropriate withholding tax"),
            ("taxed", "made up of N1,000 from the profits of the year and N600 from the pioneer reserve; it will be subject to deduction of withholding tax at the appropriate rate"),
            ("taxed", "The notice stated that the dividend was from pioneer profit and therefore not subject to withholding tax; the correction is that it shall be paid from accumulated profit and is therefore subject to withholding tax."),
            ("exempt", "The notice said it was subject to withholding tax. The Company now wishes to advise the public that it is paid out of pioneer profit, hence not subject to withholding tax.")): self.assertEqual(basis(t), want, t)
    def test_other_taxes_say_nothing(self):
        for t in ("The parent company is tax exempt while the subsidiary paid the minimum tax", "higher withholding tax on dividend received raised the tax rate", "a pioneer in the sector declared 5 kobo"): self.assertEqual(basis(t), "unsaid", t)


class Settle(unittest.TestCase):
    def test_silence_decides_nothing(self): self.assertEqual(settle([("2031-01-01", "unsaid", False), ("2031-02-01", "exempt", False)])[0], "exempt")
    def test_pioneer_and_exempt_agree(self): self.assertEqual(settle([("2031-01-01", "pioneer", False), ("2031-02-01", "exempt", False)])[0], "exempt")
    def test_disagreement_stays_open(self): self.assertEqual(settle([("2031-01-01", "taxed", False), ("2031-02-01", "exempt", False)])[0], "open")
    def test_correction_replaces_earlier_only(self):
        a, b = ("2031-01-01", "exempt", False), ("2031-02-01", "taxed", True); self.assertEqual(settle([a, b])[0], "taxed"); self.assertEqual(settle([a, b, ("2031-03-01", "exempt", False)])[0], "open")
    def test_nothing_said(self): self.assertEqual(settle([])[0], "unsaid")
    def test_correction_is_recognised(self): self.assertTrue(is_correction("the correction is that")); self.assertFalse(is_correction("subject to correction of errors"))


if __name__ == "__main__": unittest.main()
