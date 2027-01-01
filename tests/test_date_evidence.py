"""The two dates of a dividend: one document, or joined from several. Invented company."""
import unittest
from collector.assemble import build


def r(url, q="", p="", amount=0.5, **x):
    return dict(ticker="KOLA", company="KOLA PLC", dividend_per_share=amount, currency="NGN", dividend_type="final", qualification_date=q, payment_date=p, closure_date="", announcement_date="", registrar="", status="proposed",
                source_url="https://x/" + url, source_title=url.replace("_", " "), confidence="high", unverified=[], **x)


class Evidence(unittest.TestCase):
    def test_a_delayed_payment_stated_in_one_document_is_published(self):
        e = build([r("50001_KOLA-CORPORATE_ACTION.pdf", "2024-05-06", "2024-08-23")])   # 109 days
        self.assertEqual((e["date_evidence"], e["unverified"]), ("one_document", []))

    def test_dates_from_two_documents_are_marked(self):
        e = build([r("50001_KOLA-CORPORATE_ACTION.pdf", "2024-05-06"), r("50002_KOLA-DIVIDEND.pdf", "", "2024-06-06")]); self.assertEqual(e["date_evidence"], "linked")

    def test_a_very_long_wait_needs_two_documents_that_each_say_so(self):
        a = r("50001_KOLA-CORPORATE_ACTION.pdf", "2024-01-08", "2024-08-23"); self.assertTrue(build([a])["unverified"]); self.assertEqual(build([a, r("50002_KOLA-DIVIDEND.pdf", "2024-01-08", "2024-08-23")])["unverified"], [])


if __name__ == "__main__": unittest.main()
