"""The exchange's old results form. Companies, amounts and days are invented."""
import unittest

from collector.historic_forms import company, first_day, kobo, order, read


class Cells(unittest.TestCase):
    def test_amounts(self):
        for want, t in ((.15, "15 kobo"), (9, "900 kobo per share"), (.75, "75kobo"), (1.4, "N1.40 per share"), (.85, "85 kobo (final) 25 kobo (Interim) N1.10 (Total)"), (0, "Nil"), (0, "-"), (2.0, "N2.00"), (2.4, "N2.40 Kobo"), (.12, "12.00 kobo")): self.assertEqual(kobo(t), want, t)
        for t in ("16", "0.7493k", "1.75k", "N22,688,113,296", "N5m", "25 kobo interim", "10 kobo or 20 kobo", "Not yet advised"): self.assertIsNone(kobo(t), t)
    def test_days(self):
        for want, t in (("2032-03-30", "30th March 2032"), ("2032-08-31", "Friday 31 August, 2032l"), ("2032-09-03", "Monday 3rd - 7th September, 2032"), ("2033-03-14", "14th March 2033 to 20th March 2033"), ("2035-04-28", "28-30/04/2035"), ("2035-05-18", "5/18/2035"), ("2034-05-20", "20 - 23 May 2034 (both dates inclusive)"), ("2034-05-09", "May 9, 2034")): self.assertEqual(first_day(t), want, t)
        for t in ("TBD", "To be advised", "08/04/33", "2nd half of 2034", "31st June 2034"): self.assertEqual(first_day(t), "", t)
    def test_numeric_order_comes_from_the_same_form(self):
        self.assertEqual(order("08/04/33 17/05/33"), "dmy"); self.assertEqual(order("08/04/33 05/17/33"), "mdy"); self.assertEqual(order("08/04/33"), ""); self.assertEqual(order("17/05/33 05/17/33"), "")


class Company(unittest.TestCase):
    def go(self, who, *head, name=""): return company({"who": who, "head": list(head), "name": name}, {"ZENDA": [{"ZENDA"}], "ZENPROP": [{"ZENDA", "PROPERTY", "DEVELOPMENT"}], "OTHER": [{"OTHER", "MILLS"}]}, {"ZENDACEMENTWORKSPLC": "ZENDA", "ZENDAAUDITED": "ZENDA"})
    def test_named_in_the_form(self): self.assertEqual(self.go("", "RESULTS ANNOUNCEMENT", "ZENDA NIGERIA PLC", "March 2032"), "ZENDA")
    def test_another_company_that_shares_the_first_word(self): self.assertEqual(self.go("ZENDA", "RESULTS", "ZENDA ASSURANCE PLC"), "")
    def test_shortened_words(self): self.assertEqual(self.go("", "ZENDA PROPERTY DEV. CO. PLC"), "ZENPROP")
    def test_reviewed_name(self): self.assertEqual(self.go("", "Zenda Cement Works Plc"), "ZENDA"); self.assertEqual(self.go("", "Statement of income", name="123_ZENDA_AUDITED_2033.pdf"), "ZENDA"); self.assertEqual(self.go("", "Statement of income", name="NEW_ZENDA_AUDITED.pdf"), "")
    def test_name_inside_the_heading(self): self.assertEqual(self.go("OTHER", "STATEMENT OF COMPREHENSIVE INCOME (OTHER MILLS NIGERIA PLC)"), "OTHER")
    def test_title_and_form_disagree(self): self.assertEqual(self.go("OTHER", "ZENDA PLC"), "")
    def test_form_without_a_name(self): self.assertEqual(self.go("OTHER", "Statement of income"), "OTHER")


class Form(unittest.TestCase):
    def test_this_year_only(self):
        e, = read(["Corporate Actions", "Proposed Dividend  15 kobo", "Proposed Bonus  Nil", "Qualification Date  Friday 31 August, 2032", "Closure Date  Monday 6th - 10th September, 2032", "AGM Date  28th September, 2032", "Payment Date  29th September, 2032"])
        self.assertEqual((e["amount"], e["qualification"], e["derived"], e["payment"]), (.15, "2032-08-31", False, "2032-09-29"))
    def test_last_year_beside_it(self):
        a, b = read(["Proposed Dividend  N1.40 per share  N1.20 per share", "Closure Date  08/04/33  10/04/32", "Date of Payment  17/05/33  11/05/32", "AGM Date  16/05/33  10/05/32"])
        self.assertEqual((a["amount"], a["closure"], a["qualification"], a["derived"], a["payment"]), (1.4, "2033-04-08", "2033-04-07", True, "2033-05-17")); self.assertEqual((b["amount"], b["closure"], b["payment"]), (1.2, "2032-04-10", "2032-05-11"))
    def test_two_columns_on_one_row_only_are_not_matched_up(self): self.assertEqual([x for x in read(["Proposed Dividend  15 kobo  10 kobo", "Closure Date  30th March 2032"]) if x["amount"]], [])
    def test_unit_in_the_label_and_a_change_column(self):
        a, b = read(["Proposed Dividend(kobo)  160  150  6.7%", "Closure Date  27th-31st May, 2033  25th May, 2032", "Date of Payment  27th June, 2033  21st June, 2032"]); self.assertEqual((a["amount"], a["payment"], b["amount"], b["closure"], b["payment"]), (1.6, "2033-06-27", 1.5, "2032-05-25", "2032-06-21"))
    def test_bare_number_without_a_unit_is_not_an_amount(self): self.assertEqual([x for x in read(["Proposed Dividend  160  150  6.7%", "Closure Date  27th May, 2033  25th May, 2032"]) if x["amount"]], [])
    def test_row_with_one_cell_belongs_to_the_only_year_it_fits(self):
        a, b = read(["Proposed Dividend  N1.40  N1.20", "Closure Date  8th April 2033  10th April 2032", "Date of Payment  17th May 2033"]); self.assertEqual((a["payment"], b["payment"], b["closure"]), ("2033-05-17", "", "2032-04-10"))
        a, b = read(["Proposed Dividend  N1.40  N1.20", "Closure Date  8th April 2033  10th April 2032", "Date of Payment  To be announced"]); self.assertEqual((a["payment"], b["payment"]), ("", ""))
    def test_group_and_company_columns_are_left(self): self.assertEqual(read(["Proposed Dividend  Nil  Nil  N4  Nil", "Closure Date  Nil  Nil  TBD  Nil"]), [])
    def test_impossible_order_of_days_drops_them(self):
        e, = read(["Proposed Dividend  15 kobo", "Closure Date  30th March 2032", "Payment Date  19th January 2032"]); self.assertEqual((e["qualification"], e["payment"]), ("", ""))
    def test_day_before_skips_fixed_holidays(self):
        for want, t in (("2012-04-05", "10th April 2012"), ("2012-09-28", "2nd October 2012"), ("2013-04-30", "2nd May 2013"), ("2018-05-28", "30th May 2018"), ("2019-05-28", "30th May 2019")): self.assertEqual(read(["Proposed Dividend  15 kobo", "Closure Date  " + t])[0]["qualification"], want, t)
    def test_day_before_a_monday_is_friday(self): self.assertEqual(read(["Proposed Dividend  15 kobo", "Closure Date  6th September 2032"])[0]["qualification"], "2032-09-03")


if __name__ == "__main__": unittest.main()
