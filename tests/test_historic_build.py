"""The draft historical table: what a held record still proves, and what it does not. All companies are invented."""
import json
import tempfile
import unittest
from collector.historic_build import period_end_not_register_day as wrong_day
from pathlib import Path

from collector import historic_build as b
from collector.assemble import settle_date

NO = "{}: no document states it without a warning"
def held(t, amount, why, q="", filed_as="u"): return dict(ticker=t, dividend_per_share=amount, currency="NGN", qualification_date=q, unverified=why, documents=[filed_as], source_url=filed_as)
ROW = dict(ticker="ZENDA", dividend_per_share=0.25, currency="NGN", qualification_date="2031-05-02", payment_date="2031-05-20", filed="")


class Held(unittest.TestCase):
    def sort(self, e, filed="2031-05-25"): return [len(x) for x in b.sort_held([e], [ROW], {"u": filed})]
    def test_only_the_payment_day_is_open(self): self.assertEqual(self.sort(held("ZENDA", 0.4, [NO.format("payment_date")], "2032-05-02")), [1, 0, 0, 0])
    def test_payment_days_that_disagree_leave_the_right_settled(self): self.assertEqual(self.sort(held("ZENDA", 0.4, ["payment_date: official documents disagree: a; b"], "2032-05-02")), [1, 0, 0, 0])
    def test_doubtful_qualification_day_is_disputed(self): self.assertEqual(self.sort(held("ZENDA", 0.4, ["qualification_date: official documents disagree: a; b"])), [0, 0, 0, 1])
    def test_doubtful_amount_is_never_listed(self): self.assertEqual(self.sort(held("ZENDA", 0.025, ["dividend_per_share: a fraction of a kobo (2.5 kobo)", NO.format("payment_date")], "2032-05-02")), [0, 0, 0, 1])
    def test_a_single_accounts_source_is_not_payment_only(self): self.assertEqual(self.sort(held("ZENDA", 0.4, [NO.format("payment_date"), "source: a single accounts or meeting notice; needs a second official document"], "2032-05-02"))[0], 0)
    def test_repeat_without_days(self): self.assertEqual(self.sort(held("ZENDA", 0.25, [NO.format("qualification_date"), NO.format("payment_date")])), [0, 0, 1, 0])
    def test_same_amount_a_year_later_is_its_own_dividend(self): self.assertEqual(self.sort(held("ZENDA", 0.25, [NO.format("qualification_date"), NO.format("payment_date")]), "2032-05-25"), [0, 1, 0, 0])
    def test_another_company_is_no_repeat(self): self.assertEqual(self.sort(held("OTHERCO", 0.25, [NO.format("qualification_date"), NO.format("payment_date")])), [0, 1, 0, 0])
    def test_several_papers_without_days_are_one_dividend(self):
        w = [NO.format("qualification_date"), NO.format("payment_date")]; es = [held("ZENDA", 0.4, w, filed_as=u) for u in "abc"]; got = b.sort_held(es, [ROW], {"a": "2032-03-01", "b": "2032-05-01", "c": "2033-03-01"}); self.assertEqual([len(x) for x in got], [0, 2, 1, 0])


class Later(unittest.TestCase):
    def paper(self, name, day, filed): return dict(source_url="https://x/" + name, source_title=name, payment_date=day, qualification_date="2031-05-02", announcement_date="", filed=filed, unverified="")
    def test_update_filed_later_wins(self): self.assertEqual(settle_date("payment_date", [self.paper("311_ZENDA_DIVIDEND.pdf", "2031-05-10", "2031-04-01"), self.paper("Updated_Dividend_Notice.pdf", "2031-05-20", "2031-05-09")])[0], "2031-05-20")
    def test_update_filed_earlier_does_not(self): self.assertEqual(settle_date("payment_date", [self.paper("311_ZENDA_DIVIDEND.pdf", "2031-05-10", "2031-05-12"), self.paper("Updated_Dividend_Notice.pdf", "2031-05-20", "2031-05-09")])[0], "")
    def test_later_without_saying_it_is_an_update(self): self.assertEqual(settle_date("payment_date", [self.paper("311_ZENDA_DIVIDEND.pdf", "2031-05-10", "2031-04-01"), self.paper("Dividend_Notice.pdf", "2031-05-20", "2031-05-09")])[0], "")


class Again(unittest.TestCase):
    def go(self, title="311_ZENDA_DIVIDEND_APRIL.pdf", second="329_ZENDA_DIVIDEND_APRIL.pdf", filed="2031-04-08", q="2031-05-02"):
        d = {"a": dict(source_title=title, payment_date="2031-05-20", qualification_date="2031-05-02", dividend_per_share=0.3, filed="2031-04-01"), "b": dict(source_title=second, payment_date="2031-05-27", qualification_date=q, dividend_per_share=0.3, filed=filed)}
        return b.reissued({"documents": ["a", "b"]}, d)
    def test_same_notice_sent_again(self): self.assertEqual(self.go(), "2031-05-27")
    def test_another_kind_of_paper(self): self.assertEqual(self.go(second="329_ZENDA_AGM_RESOLUTIONS.pdf"), "")
    def test_sent_after_the_first_day_had_passed(self): self.assertEqual(self.go(filed="2031-05-21"), "")
    def test_other_terms_changed_too(self): self.assertEqual(self.go(q="2031-05-03"), "")
    def test_a_third_paper_that_agrees_with_the_second_changes_nothing(self):
        x = lambda t, day, f: dict(source_title=t, payment_date=day, qualification_date="2031-05-02", dividend_per_share=0.3, filed=f)
        d = {"a": x("311_ZENDA_DIVIDEND.pdf", "2031-05-20", "2031-04-01"), "b": x("329_ZENDA_DIVIDEND.pdf", "2031-05-27", "2031-04-08"), "c": x("340_ZENDA_AGM.pdf", "2031-05-27", "2031-04-20")}; d["c"]["dividend_per_share"] = 0.0; self.assertEqual(b.reissued({"documents": list(d)}, d), "2031-05-27")
        d["c"]["payment_date"] = "2031-05-20"; self.assertEqual(b.reissued({"documents": list(d)}, d), "")
    def test_same_day_is_no_order(self): self.assertEqual(self.go(filed="2031-04-01"), "")


class Meeting(unittest.TestCase):
    """The later notice of the meeting gives the payment day. Invented companies."""
    def go(self, title="329_ZENDA_PLC-_NOTICES_OF_ANNUAL_GENERAL_MEETING_(AGM).pdf", filed="2031-06-03", day="2031-06-30", q="2031-04-13", amount=9.0, more=()):
        x = lambda t, d, f, q="2031-04-13", a=9.0: dict(source_title=t, payment_date=d, qualification_date=q, dividend_per_share=a, filed=f)
        d = {"a": x("311_ZENDA_DIVIDEND.pdf", "2031-04-30", "2031-01-20"), "b": x(title, day, filed, q, amount)} | {str(i): x(*m) for i, m in enumerate(more)}; return b.meeting_notice({"documents": list(d)}, d)
    def test_moved_meeting(self): self.assertEqual(self.go(), "2031-06-30")
    def test_resolutions_after_the_meeting_are_not_the_notice(self): self.assertEqual(self.go(title="329_ZENDA_PLC-OUTCOME_OF_ANNUAL_GENERAL_MEETING.pdf"), "")
    def test_notice_older_than_the_other_paper(self): self.assertEqual(self.go(filed="2031-01-02"), "")
    def test_notice_filed_after_its_own_day(self): self.assertEqual(self.go(filed="2031-07-05"), "")
    def test_other_register_day_or_amount(self): self.assertEqual((self.go(q="2031-05-13"), self.go(amount=8.0)), ("", ""))
    def test_third_day(self): self.assertEqual(self.go(more=[("340_ZENDA_PRESS.pdf", "2031-07-09", "2031-06-20")]), "")


class Folder(unittest.TestCase):
    def test_company_is_the_one_the_paper_names(self):
        with tempfile.TemporaryDirectory() as d:
            read = dict(ticker="WRONG", dividend_per_share=0.5, currency="NGN", qualification_date="", payment_date="", unverified="")
            Path(d, "a.log").write_text("noise\n" + "\n".join("READ " + json.dumps(dict(name="n", url=u, who=w, filed="2031-01-01", read={**read, "ticker": t})) for u, w, t in (("1", "ZENDA", "WRONG"), ("2", None, ""))))
            docs, nameless = b.readings(d); self.assertEqual((docs["1"]["ticker"], len(docs), len(nameless)), ("ZENDA", 1, 1))



class PeriodEnds(unittest.TestCase):
    """The last day of the accounts is not the day the register is read. Invented companies."""
    def test_day_far_older_than_its_paper(self): self.assertEqual([b.too_old(*x) for x in (("2031-04-26", "2034-08-26"), ("2033-04-26", "2034-06-26"), ("2012-04-26", b.BULK), ("", "2034-01-01"), ("2034-05-01", "2034-04-01"))], [True, False, False, False, False])
    def test_end_of_the_accounts(self):
        for q, w in (("2021-12-31", "total dividend for the financial year ended December 31, 2021 to N3"), ("2021-06-30", "from the retained earnings account as at 30 June 2021. Payment"), ("2022-06-30", "300 kobo per share for the period ended 30 June 2022. Withholding"), ("2020-12-31", ""), ("2020-05-31", "audited results for the year ended 31 May 2020"),
                     ("2019-12-31", "Register and Qualification Date Period Ended 31 December 2019 Proposed")): self.assertTrue(wrong_day(q, [w]), w)
    def test_real_register_day(self):
        for q, w in (("2021-03-31", "Register of Members as at the close of business on the 31st day of March 2021. Proposed"), ("2023-03-31", "Members as at the close of business on March 31, 2023. Prop"), ("2014-09-30", "Bonus NIL Qualification Date 30th September, 2014 Payment"), ("2020-09-30", "5 kobo per 50k share held as at 30 September 2020. This"), ("2017-06-30", "Register of Members on the close of business on June 30,"), ("2021-05-07", "anything")): self.assertFalse(wrong_day(q, [w]), w)


if __name__ == "__main__": unittest.main()
