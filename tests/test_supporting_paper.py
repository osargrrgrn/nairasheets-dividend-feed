"""The link beside a dividend opens the paper that bears out what is shown. Invented companies only."""
import unittest
from collector.entitlements import link_papers


def paper(n, pay="2031-05-27", q="2031-05-02", amount=0.3, filed="2031-04-01", **more): return dict(dict(ticker="ZENDA", currency="NGN", source_url=f"https://x.test/{n}.pdf", source_title=f"Paper {n}", dividend_per_share=amount, qualification_date=q, payment_date=pay, filed=filed, unverified=[]), **more)
def link(chosen, papers, documents=None, **row): return link_papers([dict(dict(ticker="ZENDA", currency="NGN", dividend_per_share=0.3, qualification_date="2031-05-02", payment_date="2031-05-27", source_url=f"https://x.test/{chosen}.pdf", source_title="old", documents=[p["source_url"] for p in papers] if documents is None else documents), **row)], papers)[0]


class Link(unittest.TestCase):
    def test_a_paper_with_the_first_payment_day_gives_way(self): r = link(1, [paper(1, pay="2031-05-20"), paper(2)]); self.assertEqual((r["source_url"], r["source_title"]), ("https://x.test/2.pdf", "Paper 2"))
    def test_a_resolution_without_dates_gives_way(self): self.assertEqual(link(1, [paper(1, pay="", q=""), paper(2)])["source_url"][-5:], "2.pdf")
    def test_a_full_paper_stays(self): self.assertEqual(link(1, [paper(1), paper(2, filed="2031-05-01")])["source_url"][-5:], "1.pdf")
    def test_between_equals_the_latest(self): self.assertEqual(link(1, [paper(1, pay=""), paper(2), paper(3, filed="2031-04-20")])["source_url"][-5:], "3.pdf")
    def test_a_contradiction_is_worse_than_silence(self): self.assertEqual(link(1, [paper(1, pay="2031-05-20"), paper(2, pay="")])["source_url"][-5:], "2.pdf")
    def test_nothing_better_leaves_it(self): self.assertEqual(link(1, [paper(1, pay="")])["source_title"], "old"); self.assertEqual(link(1, [])["source_title"], "old")
    def test_another_dividend_or_company_is_never_linked(self):
        for p in (paper(2, amount=0.4, q="2031-09-02", pay="2031-09-27"), paper(2, ticker="ORIBA"), paper(2, currency="USD", q=""), paper(2, amount=0.0, q="")): self.assertEqual(link(1, [paper(1, pay=""), p], documents=["https://x.test/1.pdf"])["source_url"][-5:], "1.pdf")
    def test_a_doubtful_day_proves_nothing(self): self.assertEqual(link(1, [paper(1, pay=""), paper(2, unverified=["payment_date: two dates in one sentence"])])["source_url"][-5:], "1.pdf")
    def test_without_a_payment_day_the_amount_and_day_decide(self): self.assertEqual(link(1, [paper(1, q=""), paper(2, pay="2031-06-09")], payment_date="")["source_url"][-5:], "2.pdf")
    def test_only_the_link_changes(self): a = link(9, []); b = link(1, [paper(1, pay=""), paper(2)]); self.assertEqual({k for k in a if a[k] != b[k]} - {"documents"}, {"source_url", "source_title"})


if __name__ == "__main__": unittest.main()
