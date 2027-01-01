"""One state per company and year; silence is never "no dividend". Invented companies."""
import unittest
from collector.coverage import blackouts, heard, listed, misfiled, silent, states, tidy

R = lambda t, proof, q="2011-05-02": dict(ticker=t, proof=proof, qualification_date=q, payment_date="", filed="")
L = lambda day, ex: [day, {"exDiv": ex, "paid": ex} if ex else {}, "daily"]
DARK = [("2013-10-31", "2014-06-30")]


class Coverage(unittest.TestCase):
    def test_states(self):
        co = {"ORIBA", "ZENDA", "KOLA", "TAMBI", "LUMO", "BAKO", "NEVA", "DUPA", "WEKI"}
        s = states(co, 2011, [R("ORIBA", "one_document"), R("ORIBA", "exchange_list"), R("ZENDA", "exchange_list"), R("KOLA", "proposed_form"), R("DUPA", "disputed"), R("WEKI", "weekly_report")], [dict(ticker="TAMBI", kind="no_amount", qualification_date="2011-06-01", payment_date="")],
                   [dict(ticker="LUMO", financial_year="2010", status="none"), dict(ticker="ZENDA", financial_year="2010", status="none"), dict(ticker="BAKO", financial_year="2011", status="none")])
        self.assertEqual(s, dict(ORIBA="verified", ZENDA="exchange", KOLA="proposed", TAMBI="unresolved", LUMO="no_dividend", BAKO="missing", NEVA="missing", DUPA="unresolved", WEKI="exchange"))
    def test_silence_is_its_own_state(self): self.assertEqual((states({"ORIBA"}, 2015, [], [], [], {"ORIBA"}), states({"ORIBA"}, 2015, [], [], [])), ({"ORIBA": "list_silent"}, {"ORIBA": "missing"}))
    def test_paid_in_the_report_and_nowhere_else_is_open(self): self.assertEqual(states({"ORIBA"}, 2011, [], [], [dict(ticker="ORIBA", financial_year="2010", status="paid")]), {"ORIBA": "unresolved"})

    def test_listed_years(self): n = {"ORIBA": dict(first="2005-01-31", last="2012-01-31")}; self.assertEqual([bool(listed(n, {}, y)) for y in (2004, 2005, 2010, 2012, 2013)], [False, True, True, True, False])
    def test_a_company_seen_last_on_a_misfiled_page_left_earlier(self):
        n = {"ORIBA": dict(first="2001-01-31", last="2013-11-29"), "ZENDA": dict(first="2013-11-29", last="2013-11-29")}; m = {"ORIBA": [L("2001-01-31", ""), L("2004-05-31", "2004-05-03")]}
        self.assertEqual([sorted(listed(n, m, y, {"2013-11-29"})) for y in (2004, 2013)], [["ORIBA"], []])
    def test_misfiled_page(self):
        good = {t: [L("2013-05-31", "2013-05-02"), L("2013-11-29", "1999-06-01"), L("2014-06-30", "2014-06-02")] for t in ("ORIBA", "ZENDA", "KOLA")}; good["TAMBI"] = [L("2013-05-31", "2013-05-02"), L("2013-11-29", "2013-11-04")]
        self.assertEqual(misfiled(good), {"2013-11-29"}); self.assertEqual([s[0] for s in tidy(good, {"2013-11-29"})["ORIBA"]], ["2013-05-31", "2014-06-30"])
    def test_one_company_corrected_is_not_a_misfiled_page(self): self.assertEqual(misfiled({"ORIBA": [L("2013-05-31", "2013-05-02"), L("2013-06-28", "2011-05-02")], "ZENDA": [L("2013-05-31", "2013-05-02"), L("2013-06-28", "2013-06-03")]}), set())

    def test_unchanged_line_after_the_year_is_silence(self): self.assertTrue(silent([L("2012-06-30", "2012-06-01")], "2015-08-10", 2013, DARK))
    def test_a_dividend_in_the_year_is_not(self): self.assertFalse(silent([L("2012-06-30", "2012-06-01"), L("2013-06-30", "2013-06-03")], "2015-08-10", 2013, DARK))
    def test_a_stretch_without_lists_can_hide_one(self): self.assertFalse(silent([L("2012-06-30", "2012-06-01"), L("2014-06-30", "2014-05-05")], "2015-08-10", 2013, DARK))
    def test_lists_all_the_while_hide_nothing(self): self.assertTrue(silent([L("2012-06-30", "2012-06-01"), L("2014-07-30", "2014-07-07")], "2015-08-10", 2013, []))
    def test_a_company_that_left_says_nothing_about_the_year(self): self.assertFalse(silent([L("2012-06-30", "2012-06-01")], "2013-08-10", 2013, DARK))
    def test_silence_counts_only_where_it_was_tested(self): t = {2013: [1, 24], 2019: [36, 52], 2020: [0, 3]}; self.assertEqual([heard(t, y) for y in (2005, 2013, 2019, 2020)], [True, True, False, False])
    def test_blackouts(self): self.assertEqual(blackouts({"ORIBA": [L("2013-09-30", ""), L("2013-10-31", ""), L("2014-06-30", "")]}), DARK)


if __name__ == "__main__": unittest.main()
