"""Ways of writing the payment day that the plain reading misses, and papers that are the later word. Fictional companies."""
import unittest
from collector.historic_build import _LATER, labelled, meeting_notice, paid_on, reissued


class Words(unittest.TestCase):
    def day(self, *w, after="2031-04-09"): return paid_on(list(w), after)
    def test_payment_will_be_made(self):
        self.assertEqual(self.day("Payment Date Payment of Final Dividend will be made on Monday, 23rd day of April, 2031. E-Dividend"), "2031-04-23")
        self.assertEqual(self.day("Payment of the proposed interim dividend shall be effected on April 23, 2031"), "2031-04-23")
    def test_payment_of_something_else(self):
        self.assertEqual(self.day("Payment of the rights issue will be made on 23 April 2031"), ""); self.assertEqual(self.day("to enable the Registrars prepare for the payment of Final Dividend. Meeting 23 April 2031"), "")
    def test_the_label(self): self.assertEqual(self.day("Qualification Date 9% April, 2031 Payment Date [17 May, 2031 E-Dividend Registration"), "2031-05-17")
    def test_labels_in_a_row_are_not_read(self): self.assertEqual(self.day("Qualification Date Payment Date 12 April, 2031 17 May, 2031"), "")
    def test_the_register_day_under_the_label(self): self.assertEqual(self.day("Payment Date 9 April, 2031"), "")
    def test_two_labels_that_differ(self): self.assertEqual(self.day("Payment Date 17 May, 2031", "Payment Date 18 May, 2031"), "")
    def test_a_sentence_outranks_the_label(self): self.assertEqual(self.day("Payment Date 1 May, 2031 the dividend will be paid on 17 May, 2031"), "2031-05-17")
    def test_smudges(self):
        self.assertEqual(self.day("the dividend will be paid on 9t May, 2031, to members"), "2031-05-09"); self.assertEqual(self.day("lon April 13, 2031, dividends will be paid electronically"), "2031-04-13")
    def test_a_spoilt_day_stays_open(self): self.assertEqual(self.day("the dividend will be paid on Z9t May, 2031"), "")


class LaterWord(unittest.TestCase):
    def docs(self, later=True, filed="2031-04-05", amount=0.0, q="2031-03-12"):
        a = dict(source_title="1_ZENDA_PLC_CORPORATE_ACTIONS_MARCH_2031.pdf", filed="2031-03-01", payment_date="2031-03-26", qualification_date="2031-03-12", dividend_per_share=0.07, later_word=False)
        return {"a": a, "b": dict(a, source_title="2_ZENDA_PLC_CORPORATE_ACTIONS_APRIL_2031.pdf", filed=filed, payment_date="2031-04-29", qualification_date=q, dividend_per_share=amount, later_word=later)}
    def day(self, **k): return meeting_notice({"documents": ["a", "b"]}, self.docs(**k))
    def test_the_moved_meeting(self): self.assertEqual(self.day(), "2031-04-29")
    def test_without_such_words_it_stays_open(self): self.assertEqual(self.day(later=False), "")
    def test_another_dividend(self): self.assertEqual(self.day(amount=0.2), ""); self.assertEqual(self.day(q="2031-04-20"), "")
    def test_filed_after_the_day(self): self.assertEqual(self.day(filed="2031-05-02"), "")
    def test_the_words(self):
        for t in ("the 6th Annual General Meeting of Zenda Plc, earlier postponed due to the pandemic, will now hold", "Given the previous notice to shareholders on the closing period", "As previously notified to shareholders, the Register was closed"): self.assertTrue(_LATER.search(t), t)
        for t in ("Notice is hereby given that the Annual General Meeting will hold on 3 May", "the rights issue was postponed"): self.assertFalse(_LATER.search(t), t)


class BooksShut(unittest.TestCase):
    T = 'paid to shareholders whose names appear in the Register of Members at the close of business on 15 May, 2031. Closure of Register The Register of Shareholders will be closed from {} to Friday 18 May, 2031. Qualification Date | {} May, 2031 dividends'
    def test_nobody_registers_on_a_day_the_books_are_shut(self): self.assertEqual(labelled([self.T.format('Tuesday 15" May', '14"')], "2031-04-06"), "2031-05-14")
    def test_books_that_close_later_settle_nothing(self): self.assertEqual(labelled([self.T.format('Wednesday 16" May', '14"')], "2031-04-06"), "")
    def test_where_both_agree_nothing_changes(self): self.assertEqual(labelled([self.T.format('Wednesday 16" May', '15"')], "2031-04-06"), "2031-05-15")


class NewForm(unittest.TestCase):
    def day(self, title="2_ZENDA_PLC_CORPORATE_ACTIONS_MAY_2031.pdf", filed="2031-05-02", **k):
        a = dict(source_title="1_ZENDA_PLC_CORPORATE_ACTIONS_MARCH_2031.pdf", filed="2031-03-26", payment_date="2031-06-14", qualification_date="2031-05-25", dividend_per_share=2.05)
        return reissued({"documents": ["a", "b"]}, {"a": a, "b": {**a, "source_title": title, "filed": filed, "payment_date": "2031-06-19", **k}})
    def test_a_whole_new_form(self): self.assertEqual(self.day(), "2031-06-19")
    def test_half_a_form_is_not_enough(self): self.assertEqual(self.day(dividend_per_share=0.0), ""); self.assertEqual(self.day(qualification_date=""), "")
    def test_another_dividend(self): self.assertEqual(self.day(dividend_per_share=1.0), "")
    def test_another_title(self): self.assertEqual(self.day(title="2_ZENDA_PLC_RESOLUTIONS_MAY_2031.pdf"), "")
    def test_filed_after_the_first_day(self): self.assertEqual(self.day(filed="2031-06-16"), "")


if __name__ == "__main__": unittest.main()
