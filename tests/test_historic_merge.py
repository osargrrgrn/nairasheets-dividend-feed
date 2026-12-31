"""Old results forms next to notices. Invented companies."""
import unittest

from collector.historic_merge import merge, one_form

def F(a=.5, q="2032-05-04", how="stated", p="2032-06-01", t="ZENDA"): return dict(ticker=t, dividend_per_share=str(a), qualification_date=q, qualification_from=how if q else "", payment_date=p, source_url="f")
def R(a=.5, q="2032-05-04", p="", filed="", note="", t="ZENDA"): return dict(ticker=t, dividend_per_share=str(a), currency="NGN", qualification_date=q, payment_date=p, filed=filed, note=note, proof="payment_open", documents="1", tax="", source_url="n")


class Merge(unittest.TestCase):
    def one(self, r, f): rows, n = merge([r], [f]); return rows, dict(n)
    def test_form_fills_the_payment_day(self): rows, n = self.one(R(), F()); self.assertEqual((len(rows), rows[0]["payment_date"], rows[0]["proof"], n), (1, "2032-06-01", "notice_and_form", {"days added": 1}))
    def test_form_never_overrules_a_notice(self): rows, n = self.one(R(p="2032-06-09"), F()); self.assertEqual((rows[0]["payment_date"], n), ("2032-06-09", {"another day than the notice": 1})); self.assertIn("2032-06-01", rows[0]["note"])
    def test_derived_day_is_no_disagreement(self): rows, n = self.one(R(p="2032-06-01"), F(q="2032-05-06", how="derived")); self.assertEqual((rows[0]["qualification_date"], n), ("2032-05-04", {"agrees": 1}))
    def test_notices_that_disagree_are_not_settled_by_a_proposal(self): self.assertEqual(self.one(R(note="payment_date: official documents disagree"), F())[0][0]["payment_date"], "")
    def test_filed_day_finds_the_dividend(self): self.assertEqual(self.one(R(q="", filed="2032-04-01"), F())[0][0]["qualification_date"], "2032-05-04")
    def test_other_amount_year_or_company_is_another_dividend(self):
        for f in (F(a=.6), F(q="2033-05-04", p="2033-06-01"), F(t="OTHER")): rows, n = self.one(R(), f); self.assertEqual((len(rows), n), (2, {"new": 1})); self.assertIn("proposed_form", [r["proof"] for r in rows])
    def test_only_proved_records_may_be_income(self):
        self.assertEqual(sorted(r["use"] for r in self.one(R(), F(a=.6))[0]), ["entitlement", "proposal"]); self.assertEqual(self.one(R(q="", filed="2032-04-01"), F(how="derived"))[0][0]["use"], "estimate"); self.assertEqual(self.one(R(q="", filed="2032-04-01"), F(t="OTHER", q="", p=""))[0][0]["use"], "amount_only")
    def test_two_forms_once(self): self.assertEqual(len(one_form([F(), F()])), 1); self.assertEqual(one_form([F(p=""), F()])[0]["payment_date"], "2032-06-01")
    def test_two_forms_that_differ(self): o, = one_form([F(how="derived"), F(q="2032-05-05", how="derived")]); self.assertEqual((o["qualification_date"], o["payment_date"]), ("", "2032-06-01"))
    def test_stated_beats_derived(self): o, = one_form([F(q="2032-05-03", how="derived"), F()]); self.assertEqual((o["qualification_date"], o["qualification_from"]), ("2032-05-04", "stated"))


if __name__ == "__main__": unittest.main()
