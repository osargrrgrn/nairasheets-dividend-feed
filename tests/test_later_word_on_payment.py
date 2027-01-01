"""Payment days that move with the meeting, notices that are not about a dividend, and an exchange that confirms the amount on another day. Invented companies only."""
import unittest
from collector.assemble import assemble
from collector.official_check import settle
from collector.revisions import about_dividend


def paper(n, pay, title="CORPORATE ACTION", filed="2031-03-01", q="2031-05-02", amount=0.3, **more):
    name = f"{n}_ZENDA_PLC-{title.replace(' ', '_')}.pdf"
    return dict(ticker="ZENDA", company="Zenda Plc", dividend_per_share=amount, currency="NGN", dividend_type="final" if amount else "dividend", qualification_date=q, payment_date=pay, closure_date="", announcement_date="", registrar="", status="proposed",
                source_url="https://x.test/" + name, source_title=name[:-4].replace("_", " "), confidence="high", unverified=[], filed=filed, **more)


def pay(*papers):
    done, held = assemble(list(papers)); return done[0]["payment_date"] if done else "HELD"


class Payment(unittest.TestCase):
    first = paper(40001, "2031-05-20")
    def test_two_later_papers_agree(self): self.assertEqual(pay(self.first, paper(40100, "2031-05-27", "DIVIDEND", "2031-04-01"), paper(40200, "2031-05-27", "INFORMATION", "2031-04-09")), "2031-05-27")
    def test_order_does_not_matter(self): self.assertEqual(pay(paper(40200, "2031-05-27", "INFORMATION", "2031-04-09"), paper(40100, "2031-05-27", "DIVIDEND", "2031-04-01"), self.first), "2031-05-27")
    def test_one_later_paper_of_another_kind_is_not_enough(self): self.assertEqual(pay(self.first, paper(40100, "2031-05-27", "DIVIDEND", "2031-04-01")), "HELD")
    def test_the_notice_of_the_meeting(self):
        self.assertEqual(pay(self.first, paper(40100, "2031-05-27", "NOTICE OF ANNUAL GENERAL MEETING", "2031-04-20", amount=0.0)), "2031-05-27")
        self.assertEqual(pay(self.first, paper(40100, "2031-05-27", "NOTICE OF ANNUAL GENERAL MEETING", "2031-05-28", amount=0.0)), "HELD")      # filed after that day
    def test_a_first_paper_filed_later_stands_against_it(self): self.assertEqual(pay(paper(40300, "2031-05-20", filed="2031-04-25"), paper(40100, "2031-05-27", "NOTICE OF ANNUAL GENERAL MEETING", "2031-04-20", amount=0.0)), "HELD")
    def test_a_later_resolution_with_a_misprinted_year_stands_against_it(self):
        last = paper(40400, "2031-05-24", "CORPORATE ACTION JUNE", "2031-06-01", q="2030-05-02"); last["unverified"] = ["qualification_date: one of the two dates is probably misprinted"]
        done, held = assemble([self.first, paper(40100, "2031-05-27", "DIVIDEND", "2031-04-01"), paper(40200, "2031-05-27", "INFORMATION", "2031-04-09"), last]); self.assertFalse([e for e in done if e["qualification_date"] == "2031-05-02"])
    def test_another_register_day_is_another_matter(self): self.assertEqual(pay(self.first, paper(40100, "2031-05-27", "DIVIDEND", "2031-04-01", q="2031-05-12"), paper(40200, "2031-05-27", "INFORMATION", "2031-04-09", q="2031-05-12")), "HELD")
    def test_the_register_day_itself_is_not_settled_this_way(self): done, held = assemble([self.first, paper(40100, "2031-05-20", "DIVIDEND", "2031-04-01", q="2031-05-12"), paper(40200, "2031-05-20", "INFORMATION", "2031-04-09", q="2031-05-12")]); self.assertFalse(done)


class Notices(unittest.TestCase):
    def test_about_a_dividend(self):
        for t, x in (("ZENDA CHANGE IN DIVIDEND PAYMENT DATE", ""), ("ZENDA NOTICE OF AMENDMENT OF AGM", ""), ("ZENDA CORRECTION", "the qualification date is now 2 May"), ("ZENDA POSTPONEMENT", "The Annual General Meeting will now hold")): self.assertTrue(about_dividend(t, x), t)
    def test_about_something_else(self):
        for t, x in (("ZENDA ANNOUNCEMENT ON SPA EXTENSION", "the share purchase agreement is extended"), ("ZENDA AMENDED Q3 ACCOUNTS", "revenue rose"), ("ZENDA CHANGE OF REGISTERED ADDRESS", "our new office"),
                     ("ZENDA ANNOUNCEMENT ON SPA EXTENSION", "The long stop date of the agreement is extended to 30 June. " + "The transaction remains subject to consent. " * 8 + "Zenda paid a dividend of N0.30 per share in May and held its Annual General Meeting."),
                     ("ZENDA AMENDED Q3 ACCOUNTS", "A figure in note 4 was corrected. " + "Revenue rose in the quarter. " * 12 + "No dividend was declared for the period.")): self.assertFalse(about_dividend(t, x), t)


class AnotherDay(unittest.TestCase):
    """The exchange shows the amount some days off. The company's own papers know the register day."""
    def go(self, papers, ex="2031-04-29", amount="0.3"):
        done, held = assemble(papers); marks = {"ZENDA": [["2031-05-05", {"exDiv": ex, "final": amount}, "weekly"]], "OTHER": [["2031-06-30", {"exDiv": "2031-06-01", "final": "1"}, "daily"]]}
        complete, waiting, left = settle(papers, done, held, marks, {}, since="2031-01-01", accounts={}); return [(e["qualification_date"], e["payment_date"]) for e in waiting], len(left)
    two = [paper(40001, "2031-05-20"), paper(40100, "2031-05-27", "DIVIDEND", "2031-04-01")]
    def test_kept_without_a_payment_day(self): self.assertEqual(self.go(self.two), ([("2031-05-02", "")], 0))
    def test_another_amount_or_a_far_day_is_no_support(self): self.assertEqual(self.go(self.two, amount="0.4")[0], []); self.assertEqual(self.go(self.two, ex="2031-04-20")[0], [])


if __name__ == "__main__": unittest.main()
