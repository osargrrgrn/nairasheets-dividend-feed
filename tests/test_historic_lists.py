"""Dividends read from the exchange's lists. Every company here is invented."""
import unittest
from collector.historic_lists import before, dividends, everything, sane, with_news
from collector.historic_merge import add_lists

M = "month_end"
def s(day, ex="", paid="", final="", kind=M, **k): return (day, {a: b for a, b in dict(exDiv=ex, **({"paid": paid} if kind == "daily" else {"finalDate": paid}), final=final, **k).items() if b}, kind)
short = lambda es: [(e["dividend_per_share"], e["ex_date"], e["payment_date"], e["kind"]) for e in es]


class Lists(unittest.TestCase):
    def test_ex_day_then_payment(self):
        self.assertEqual(short(dividends("ORIBA", [s("2010-04-30", "2010-04-20"), s("2010-05-31", "2010-04-20", "2010-05-05", "0.75"), s("2011-05-31", "2011-04-07", "2011-04-21", "0.75")])),
                         [(0.75, "2010-04-20", "2010-05-05", "complete"), (0.75, "2011-04-07", "2011-04-21", "complete")])
    def test_last_day_that_counts(self): self.assertEqual((before("2010-04-20"), before("2012-05-28"), before("2023-04-11")), ("2010-04-19", "2012-05-25", "2023-04-06"))
    def test_no_new_ex_day_is_said(self): self.assertEqual(short(dividends("ORIBA", [s("2011-05-31", "2011-04-06", "2011-04-15", "0.85"), s("2012-05-31", "2011-04-06", "2012-04-05", "0.95")]))[1], (0.95, "", "2012-04-05", "no_ex_day"))
    def test_ex_day_without_amount(self): self.assertEqual(short(dividends("ORIBA", [s("2010-10-29", "2010-10-07")])), [("", "2010-10-07", "", "no_amount")])
    def test_one_ex_day_serves_one_payment(self): self.assertEqual([e[3] for e in short(dividends("ORIBA", [s("2010-05-31", "2010-04-20", "2010-05-05", "0.5"), s("2010-08-31", "2010-04-20", "2010-08-20", "0.2")]))], ["complete", "no_ex_day"])
    def test_corrected_payment_day_is_one_dividend(self): self.assertEqual(short(dividends("ORIBA", [s("2010-05-31", "2010-04-20", "2010-05-05", "0.5"), s("2010-06-30", "2010-04-20", "2010-05-12", "0.5")])), [(0.5, "2010-04-20", "2010-05-12", "complete")])
    def test_misfiled_page_is_left_out(self):
        st = [s("2013-05-31", "2013-04-02", "2013-04-20", "1"), s("2013-11-29", "1999-09-30", "1999-10-26", "0.58"), s("2014-06-30", "2014-04-02", "2014-04-03", "1.5", "daily")]
        self.assertEqual(len(sane(st)), 2); self.assertNotIn(0.58, [e["dividend_per_share"] for e in dividends("ORIBA", st)])
    def test_new_years_eve_is_the_year_and_not_the_day(self):
        self.assertEqual(short(everything({"ORIBA": [s("2011-05-31", "", "2011-12-31", "0.5")]})), [(0.5, "", "", "year_only")])
        self.assertEqual(short(everything({"ORIBA": [s("2011-05-31", "2011-07-07", "2011-12-31", "0.5")]})), [(0.5, "2011-07-07", "", "complete")])
    def test_the_real_day_replaces_it_and_is_not_a_second_dividend(self): self.assertEqual(short(everything({"ORIBA": [s("2011-05-31", "", "2011-12-31", "0.5"), s("2011-09-30", "", "2011-08-05", "0.5")]})), [(0.5, "", "2011-08-05", "no_ex_day")])
    def test_day_from_the_future_is_a_misprint(self): self.assertEqual(dividends("ORIBA", [s("2010-05-31", "2019-04-20", "2019-05-05", "0.5")]), [])
    def test_paid_column_of_the_daily_list_is_not_a_payment_day(self): self.assertEqual(short(everything({"ORIBA": [s("2015-05-05", "2015-05-04", "2015-05-05", "0.5", "daily")]})), [(0.5, "2015-05-04", "", "complete")])


class News(unittest.TestCase):
    lead = lambda self, **k: dict(ticker="ORIBA", dividend_kobo="75", closure_from="2010-04-20", payment_date="2010-05-05") | k
    def rows(self): return dividends("ORIBA", [s("2010-04-30", "2010-04-20")])
    def test_adds_a_missing_amount(self): r = self.rows(); self.assertEqual(with_news(r, [self.lead()]), [("ORIBA", "amount added")]); self.assertEqual(short(r), [(0.75, "2010-04-20", "2010-05-05", "complete")])
    def test_another_day_or_company_adds_nothing(self):
        for l in (self.lead(closure_from="2010-05-20"), self.lead(ticker="ZENDA")): r = self.rows(); self.assertEqual(with_news(r, [l]), []); self.assertEqual(r[0]["kind"], "no_amount")


class Merge(unittest.TestCase):
    def paper(self, **k): return dict(ticker="ORIBA", dividend_per_share="0.5", currency="NGN", dividend_type="final", qualification_date="2013-05-03", payment_date="2013-05-20", filed="2013-03-01", qualification_from="stated", status="declared", proof="one_document", documents="1", tax="taxed", note="", source_url="u", use="entitlement") | k
    def listed(self, **k): return dict(ticker="ORIBA", dividend_per_share="0.5", dividend_type="final", qualification_date="2013-05-02", payment_date="2013-05-21", first_seen="2013-05-31", year=(k.get("qualification_date") or k.get("payment_date") or "2013")[:4]) | k
    def go(self, p, l): return add_lists([p], [l], "2024-01-01")
    def test_paper_stands(self): r, _ = self.go(self.paper(), self.listed()); self.assertEqual((len(r), r[0]["qualification_date"], r[0]["payment_date"], r[0]["use"]), (1, "2013-05-03", "2013-05-20", "entitlement"))
    def test_other_amount_on_the_same_day_adds_nothing(self): r, n = self.go(self.paper(), self.listed(dividend_per_share="0.7")); self.assertEqual((len(r), n["a paper says otherwise"]), (1, 1))
    def test_day_added_as_an_estimate(self): r, _ = self.go(self.paper(qualification_date="", payment_date="", qualification_from="", proof="amount_only"), self.listed()); self.assertEqual((r[0]["qualification_date"], r[0]["use"]), ("2013-05-02", "estimate"))
    def test_new_one_is_an_estimate(self): r, _ = self.go(self.paper(), self.listed(qualification_date="2011-05-02", payment_date="2011-05-21")); self.assertEqual([(x["proof"], x["use"]) for x in r], [("exchange_list", "estimate"), ("one_document", "entitlement")])
    def test_register_day_and_payment_day_of_one_dividend(self):
        r, n = self.go(self.paper(proof="proposed_form", qualification_date="2012-06-01", payment_date="2012-06-22"), self.listed(qualification_date="", payment_date="2012-06-22")); self.assertEqual((len(r), r[0]["proof"], r[0]["use"], r[0]["qualification_date"]), (1, "form_and_list", "entitlement", "2012-06-01"))
    def test_payment_before_the_register_closes_is_another_dividend(self): r, _ = self.go(self.paper(qualification_date="2012-06-01", payment_date=""), self.listed(qualification_date="", payment_date="2012-05-10")); self.assertEqual(len(r), 2)
    def test_same_amount_half_a_year_apart_is_two_dividends(self): r, _ = self.go(self.paper(qualification_date="2012-04-01", payment_date="2012-04-20"), self.listed(qualification_date="", payment_date="2012-10-20")); self.assertEqual(len(r), 2)
    def test_year_only_joins_the_one_of_that_year(self): r, _ = self.go(self.paper(qualification_date="2012-09-03", payment_date=""), self.listed(qualification_date="", payment_date="", year="2012")); self.assertEqual(len(r), 1)
    def test_rounded_list_amount_takes_the_papers_exact_one(self):
        e = dict(ticker="ORIBA", currency="NGN", dividend_per_share=0.015, qualification_date="2013-05-26", payment_date="", unverified=["dividend_per_share: a fraction of a kobo"], source_url="u")
        r, _ = add_lists([self.paper(qualification_date="2010-01-05", payment_date="2010-02-05")], [self.listed(dividend_per_share="0.02", qualification_date="2013-05-26", payment_date="")], "2024-01-01", [e]); self.assertEqual([(x["dividend_per_share"], x["proof"]) for x in r if x["qualification_date"] == "2013-05-26"], [(0.015, "paper_and_list")])
    def settled(self, **k):
        e = dict(ticker="ORIBA", currency="NGN", dividend_per_share=0.5, qualification_date="", payment_date="2013-06-15", unverified=["qualification_date: official documents disagree: 2013-05-30 (a); 2013-05-31 (b)"], source_url="u") | k
        r, _ = add_lists([self.paper(qualification_date="2010-01-05", payment_date="2010-02-05")], [self.listed(dividend_per_share="0.5", qualification_date="2013-05-30", payment_date="")], "2024-01-01", [e]); return next((x["dividend_per_share"], x["payment_date"]) for x in r if x["qualification_date"] == "2013-05-30")
    def test_list_settles_which_day_and_the_paper_gives_payment(self): self.assertEqual(self.settled(), (0.5, "2013-06-15"))
    def test_paper_with_another_day_settles_nothing(self): self.assertEqual(self.settled(unverified=["qualification_date: official documents disagree: 2013-07-01 (a); 2013-07-02 (b)"]), (0.5, ""))
    def test_paper_with_two_amounts_settles_nothing(self): self.assertEqual(self.settled(unverified=["dividend_per_share: competing amounts [0.5, 0.3]", "qualification_date: official documents disagree: 2013-05-30 (a)"]), (0.5, ""))
    def test_doubtful_payment_day_is_not_taken(self): self.assertEqual(self.settled(unverified=["qualification_date: official documents disagree: 2013-05-30 (a)", "payment_date: official documents disagree"]), (0.5, ""))
    def test_live_years_are_left_to_the_feed(self): r, _ = self.go(self.paper(), self.listed(qualification_date="2025-05-02")); self.assertEqual(len(r), 1)


if __name__ == "__main__": unittest.main()
