"""One state per company and year; silence is never "no dividend". Invented companies."""
import unittest
from collector.coverage import listed, states

R = lambda t, proof, q="2011-05-02": dict(ticker=t, proof=proof, qualification_date=q, payment_date="", filed="")
class Coverage(unittest.TestCase):
    def test_states(self):
        co = {"ORIBA", "ZENDA", "KOLA", "TAMBI", "LUMO", "BAKO", "NEVA"}
        s = states(co, 2011, [R("ORIBA", "one_document"), R("ORIBA", "exchange_list"), R("ZENDA", "exchange_list"), R("KOLA", "proposed_form")], [dict(ticker="TAMBI", kind="no_amount", qualification_date="2011-06-01", payment_date="")],
                   [dict(ticker="LUMO", financial_year="2010", status="none"), dict(ticker="ZENDA", financial_year="2010", status="none"), dict(ticker="BAKO", financial_year="2011", status="none")])
        self.assertEqual(s, dict(ORIBA="verified", ZENDA="exchange", KOLA="proposed", TAMBI="unresolved", LUMO="no_dividend", BAKO="missing", NEVA="missing"))
    def test_silent_list_is_not_no_dividend(self): self.assertEqual((states({"ORIBA"}, 2011, [], [], [], {"ORIBA"}), states({"ORIBA"}, 2015, [], [], [], {"ORIBA"})), ({"ORIBA": "list_silent"}, {"ORIBA": "missing"}))
    def test_paid_in_the_report_and_nowhere_else_is_open(self): self.assertEqual(states({"ORIBA"}, 2011, [], [], [dict(ticker="ORIBA", financial_year="2010", status="paid")]), {"ORIBA": "unresolved"})
    def test_listed_years(self): m = {"ORIBA": [["2005-01-31", {}, "m"], ["2012-01-31", {}, "m"]]}; self.assertEqual([bool(listed(m, {}, y)) for y in (2004, 2005, 2010, 2012, 2013)], [False, True, True, True, False])
if __name__ == "__main__": unittest.main()
