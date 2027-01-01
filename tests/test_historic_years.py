"""Dividends by financial year from annual reports. Companies and figures are invented."""
import unittest

from collector.historic_years import header, settle, stated_none, table, by_the_list, unitless


class Table(unittest.TestCase):
    Y = "2034  2033  2032  2031  2030"
    def test_kobo_row_with_a_dash(self): self.assertEqual(table([self.Y, "Dividend per share (kobo)  25  20  15  -  10"]), {2034: .25, 2033: .2, 2032: .15, 2031: 0, 2030: .1})
    def test_unit_from_the_heading(self): self.assertEqual(table([self.Y, "Per share data (kobo):", "Declared dividend per share  50  40  -  50  30"])[2034], .5)
    def test_unit_from_the_cells(self): self.assertEqual(table([self.Y, "Dividend per share  70k  40k  30k  20k  10k"])[2034], .7)
    def test_naira(self): self.assertEqual(table([self.Y, "Dividend per share (N)  2.50  2.00  1.75  1  0.5"])[2034], 2.5)
    def test_group_and_company_that_agree(self): self.assertEqual(table([self.Y + "  " + self.Y, "Dividend per share (kobo)  5 4 3 2 1  5 4 3 2 1"])[2030], .01)
    def test_refused(self):
        for l in ("Dividend per share (kobo)  0.12  0.12  0.10  0.10  0.08", "Dividend per share  25  20  15  12  10", "Dividend per share (kobo)  25  20  15  10", "Dividend cover (times)  2 2 2 2 2", "Interim dividend per share (kobo)  2 2 2 2 2", "Dividend per share (kobo) adjusted  2 2 2 2 2", "Dividend declared  36,146  72,293  96,610  5  4", "Earnings per share (kobo)  2 2 2 2 2"): self.assertEqual(table([self.Y, l]), {}, l)
    def test_two_rows_that_differ(self): self.assertEqual(table([self.Y, "Dividend per share paid (kobo)  5 4 3 2 1", "Dividend per share proposed (kobo)  6 5 4 3 2"]), {})
    def test_group_and_company_that_differ(self): self.assertEqual(table([self.Y + " " + self.Y, "Dividend per share (kobo)  5 4 3 2 1  5 4 3 2 9"]), {})
    def test_years_must_run_one_at_a_time(self): self.assertEqual(header(["Notes 2034 2031 2020", "1 Jan 2034 2034 2033"]), []); self.assertEqual(header(["2030 2031 2032"]), [2030, 2031, 2032])


class Said(unittest.TestCase):
    def test_none_and_the_year_before(self):
        self.assertEqual(stated_none("The directors do not recommend the payment of dividend for the year ended 31st December, 2035 (2034: Nil)"), {2035: 0, 2034: 0})
        self.assertEqual(stated_none("The Board did not recommend payment of dividends for the financial year ended 31st December, 2036 (2035:10 kobo per share)"), {2036: 0, 2035: .1})
        self.assertEqual(stated_none("No dividend was proposed by the Board of Directors for the 2031 financial year"), {2031: 0})
    def test_refused(self):
        for s in ("The directors do not recommend the payment of a final dividend for the year ended 31 December 2035", "The directors do not recommend a dividend", "year ended 31 December 2035 profit fell. The Directors do not recommend any dividend"): self.assertEqual(stated_none(s), {}, s)


class Settle(unittest.TestCase):
    def test_all(self): self.assertEqual([settle([(.25, "a"), (.25, "b")]), settle([(0, "a")]), settle([(.25, "a"), (.2, "b")]), settle([(0, "a"), (.2, "b")])[0]], [("paid", "0.25"), ("none", ""), ("conflict", "0.2 / 0.25"), "conflict"])


class UnitByTheExchange(unittest.TestCase):
    P = ["Year ended 31st March  2014  2013  2012  2011", "Declared dividend  (40,320)  (37,800)  (30,240)  (21,168)", "Declared dividend per share - basic  8  7.5  7  6", "Dividend per share - adjusted  8  7  5  4"]
    def test_rows_without_a_unit(self): self.assertIn(([2014, 2013, 2012, 2011], [8.0, 7.5, 7.0, 6.0]), unitless(self.P)); self.assertFalse(any(v[0] == 8 and v[1] == 7 for _, v in unitless(self.P)))
    def test_two_years_settle_it_and_give_the_half_kobo(self): self.assertEqual(by_the_list(unitless(self.P), {2014: {0.08}, 2012: {0.07}}), {2014: 0.08, 2013: 0.075, 2012: 0.07, 2011: 0.06})
    def test_one_year_is_not_enough(self): self.assertEqual(by_the_list(unitless(self.P), {2014: {0.08}}), {})
    def test_a_contradiction_settles_nothing(self): self.assertEqual(by_the_list(unitless(self.P), {2014: {0.08}, 2012: {0.07}, 2013: {0.5}, 2011: {0.9}}), {})
    def test_naira(self): self.assertEqual(by_the_list([([2014, 2013], [8.0, 7.5])], {2014: {8.0}, 2013: {7.5}}), {2014: 8.0, 2013: 7.5})


if __name__ == "__main__": unittest.main()
