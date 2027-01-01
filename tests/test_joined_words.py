import unittest
from collector.joined_words import separate
from collector.parse import has_dividend_evidence, parse_dividend_pdf

FORM = ("ZENDAMILLSPLCHEREBYANNOUNCEASFOLLOWS PERIODENDED31STDECEMBER,2030 ProposedDividend AfinalDividendof{a}Per50koboordinaryshare,subject to appropriatewithholdingtaxandapprovalwillbepaidto "
        "shareholderswhosenamesappearintheRegisterofMembersas atthecloseofbusinesson{q}. ClosureofRegisterTheRegisterofShareholderswillbeclosedfrom9thMayto 12thMay,2031 QualificationDate {q} "
        "PaymentDate On{p},dividendwillbepaidelectronicallyto shareholderswhosenamesappearontheRegisterofMembers andwhohavecompletedthee-dividend registration")


class JoinedWords(unittest.TestCase):
    def read(self, **k): return parse_dividend_pdf(FORM.format(**k), "https://x/1.pdf", "ZENDA MILLS PLC-CORPORATE ACTION CORPORATE ACTIONS APRIL 2031")
    def test_scan_without_spaces_is_read(self):
        for a, v in (("12kobo", .12), ("N1.25k", 1.25), ("N0.50", .5), ("7.5kobo", .075)):
            r = self.read(a=a, q='7thMay2031', p='1"June2031'); self.assertTrue(has_dividend_evidence(FORM.format(a=a, q="7thMay2031", p="1stJune2031")))
            self.assertEqual((round(r.dividend_per_share, 6), r.currency, r.qualification_date, r.payment_date), (v, "NGN", "2031-05-07", "2031-06-01"), a)
    def test_unreadable_day_is_not_guessed(self):
        r = self.read(a="12kobo", q="qthMay2031", p="1stJune2031"); self.assertTrue(not r.qualification_date or any(u.startswith("qualification_date") for u in r.unverified), r)
    def test_no_letter_or_digit_changes(self):
        t = FORM.format(a="N1.25k", q="7thMay2031", p="1stJune2031"); self.assertEqual("".join(separate(t).split()), "".join(t.split()))
    def test_ordinary_text_is_untouched(self):
        for t in ("Zenda Mills Plc hereby announces a final dividend of N1.25 per ordinary share of 50 kobo. Notwithstanding representations by the Administration, shareholders whose names appear in the Register of Members on 7 May 2031 will be paid.",
                  "Complete the form at https://www.zendaregistrarsdividendmandateform.com/shareholdersdividendwarrants and send it to dividendregistrationofficer@zendaregistrars.com", "Moko Plc: QualificationDate 7 May 2031 PaymentDate 1 June 2031", "", None):
            self.assertEqual(separate(t), t or "")
    def test_a_few_joined_words_do_not_harm_the_rest(self):
        plain = "The financial statements of the subsidiaries are prepared for the same reporting period using consistent accounting policies, authorised transactions and shareholdings. " * 12
        t = plain + "theboardofdirectorshasapproved shareholdersoftheregister dividendwillbepaidtomembers registerofmembersclosed " + plain; s = separate(t)
        self.assertIn("the board of directors has approved", s); self.assertTrue(s.startswith(plain[:-60]) and s.endswith(plain[60:]))
        self.assertEqual(s.count("reporting"), 24); self.assertEqual(s.count("authorised"), 24)
    def test_joined_text_about_something_else_is_no_dividend(self):
        self.assertFalse(has_dividend_evidence("ZENDAMILLSPLCHEREBYANNOUNCESTHEAPPOINTMENTOFDIRECTORS TheBoardofDirectorshasapprovedtheappointmentof MrMokoasExecutiveDirectorwitheffectfrom 1stMay2031 TheBoardofDirectorswishesthemembersofthecompanywell"))


if __name__ == "__main__": unittest.main()
