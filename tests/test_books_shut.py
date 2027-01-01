"""Nobody can be registered on a day the books are shut. Fictional companies."""
import unittest
from collector.parse import extract_qualification_date as q

NOTICE = ("ZENDA PLC announces an interim dividend of N10 to be paid to shareholders whose names appear in the Register of Members as at the close of business on {held} November 2031. "
          "The Register of Shareholders will be closed on {shut} November 2031. Qualification Date Close of Business on {held} November 2031. Payment Date On 28 November 2031, the dividend will be paid. "
          "Summary of Key Dates 29 October 2031 Dividend announcement date {held} November 2031 Qualification date {shut} November 2031 Register close date 28 November 2031 Dividend payment date")


class BooksShut(unittest.TestCase):
    def test_a_table_with_the_day_in_front_of_its_label(self): self.assertEqual(q(NOTICE.format(held=20, shut=21)), "2031-11-20")
    def test_over_a_weekend(self): self.assertEqual(q(NOTICE.format(held=14, shut=17)), "2031-11-14")
    def test_a_plain_notice_is_untouched(self): self.assertEqual(q("Qualification Date: 20 November 2031. The Register of Members will be closed from 21 November 2031 to 25 November 2031."), "2031-11-20")
    def test_without_a_second_day_nothing_is_changed(self): self.assertEqual(q("Qualification Date: 21 November 2031. The Register of Members will be closed from 21 November 2031."), "2031-11-21")
    def test_two_other_days_settle_nothing(self):
        self.assertEqual(q("Qualification Date: 21 November 2031. The Register will be closed on 21 November 2031. names appear in the register at the close of business on 20 November 2031. names appear in the register at the close of business on 19 November 2031."), "2031-11-21")
    def test_a_day_far_off_is_another_matter(self): self.assertEqual(q("Qualification Date: 21 November 2031. The Register will be closed on 21 November 2031. names appear in the register at the close of business on 2 June 2031."), "2031-11-21")


if __name__ == "__main__": unittest.main()
