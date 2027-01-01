"""Bonus and reconstruction reader. Every company here is invented."""
import random
import unittest
from collector import share_actions as S

W = "Weekly Market Report for the Week Ended {}.pdf"


def weekly(text, day="12-06-2020"):
    d, m, y = day.split("-")
    return S.read_document(W.format(day), "https://x/w" + day, f"{y}-{m}-{d}", True, text)


def filing(name, text, filed="2020-05-01"):
    return S.read_document(name, "https://x/" + name, filed, False, text)


def one(rows):
    acts, _ = S.build(rows)
    assert len(acts) == 1, [(a["issuer"], a["kind"], a["ratio"], a["qualificationDate"]) for a in acts]
    return acts[0]


NOTICE = filing("50001_BLUE_KITE_FOODS_PLC-CORPORATE_ACTION_ANNOUNCEMENT.pdf", "Proposed Bonus: 1 (one) new share for every 5 (five) shares held. Qualification Date: 10th June 2020. Register closed 11 June 2020")
AGM = filing("50002_BLUE_KITE_FOODS_PLC-RESOLUTIONS_PASSED_AT_ANNUAL_GENERAL_MEETING.pdf", "a bonus issue of one (1) new share for every five (5) existing shares held as at the close of business on 10th June 2020 be and is hereby approved", "2020-06-20")
PRICE = weekly("PRICE ADJUSTMENT S/N Security Closure Date Last Close Price Dividend Bonus Ex-div Price 1 Blue Kite Foods Plc 11/6/2020 N12.00 NIL 1 for 5 N10.00")


class Ratios(unittest.TestCase):
    def test_wordings(self):
        for t, want in {
            "1 for 5": (1, 5), "One (1) for Ten (10)": (1, 10), "one (1) new ordinary share of 50 kobo each for every five (5) ordinary shares": (1, 5),
            "One New Ordinary Share for every thirty-three existing Ordinary Shares": (1, 33), "One (1) ordinary share for everyone (1) ordinary share held": (1, 1),
            "on the of 17'* July, 2020, in the proportion of one (1) share for every four (4) shares": (1, 4), "to N9,000,000,000 i.e., Two bonus shares for every 1 share held": (2, 1),
            "3 new shares for every 2 shares": (3, 2), "A Bonus share of 1:8 to Members": (1, 8)}.items():
            self.assertEqual(S.ratio(t), want, t)

    def test_not_ratios(self):
        for t in ("N0.50 for every share", "dividend of 50 kobo for every ordinary share", "5% for every year", "10 June 2020 for the year", "bonus: null FOR null", "Bonus: Nil"):
            self.assertIsNone(S.ratio(t), t)

    def test_reconstruction_direction(self):
        self.assertEqual(S.ratio("cancellation of four (4) existing ordinary shares out of every five (5) ordinary shares", "SPLIT"), (1, 5))
        self.assertEqual(S.ratio("the consolidation of every 2 shares of N.50 each held into 1 share of N1.00 each", "SPLIT"), (1, 2))
        self.assertEqual(S.ratio("four (4) Ordinary shares will be consolidated into one (1) new ordinary share", "SPLIT"), (1, 4))

    def test_counts_never_use_the_cancelled_number(self):
        self.assertEqual(S.share_counts("from 4,000,000,000 shares, 3,000,000,000 cancelled, to 1,000,000,000")[2], 4)
        self.assertIsNone(S.share_counts("3,000,000,000 shares be cancelled leaving 1,000,000,000 shares"))
        self.assertIsNone(S.share_counts("reduced from 5,370,432,111 to 3,817,410,222 shares"))


class Lifecycle(unittest.TestCase):
    def test_announced_then_approved_and_never_credited(self):
        self.assertEqual(one(NOTICE)["status"], "ANNOUNCED")
        a = one(NOTICE + AGM + PRICE)
        self.assertEqual((a["status"], a["ratio"], a["qualificationDate"], a["exDate"], a["creditDate"], a["pendingCredit"]), ("APPROVED", [1, 5], "2020-06-10", "2020-06-11", "", True))
        self.assertTrue(a["exchangePriceMatches"]); self.assertEqual(a["hold"], [])

    def test_a_price_adjustment_is_not_an_approval(self):
        self.assertEqual(one(NOTICE + PRICE)["status"], "ANNOUNCED")

    def test_listing_is_not_credit(self):
        a = one(NOTICE + AGM + weekly("SUPPLEMENTARY LISTING Sequel to the bonus issue of 1 for 5, a total of 20,000,000 units were added to the shares of Blue Kite Foods Plc on 15th June 2020."))
        self.assertEqual((a["listingDate"], a["creditDate"], a["status"]), ("2020-06-15", "", "APPROVED"))

    def test_credit_with_a_date_completes_it(self):
        a = one(NOTICE + AGM + filing("50003_BLUE_KITE_FOODS_PLC-CREDITING_OF_BONUS_SHARES.pdf", "The bonus shares of 1 for 5 have been credited to the accounts of shareholders on 3rd August 2020", "2020-08-04"))
        self.assertEqual((a["status"], a["creditDate"]), ("COMPLETED", "2020-08-03"))

    def test_credit_without_a_date_is_not_given_one(self):
        a = one(NOTICE + AGM + filing("50003_BLUE_KITE_FOODS_PLC-CREDITING_OF_BONUS_SHARES.pdf", "NOTIFICATION ON CREDITING OF BONUS SHARES The shareholders have been credited with the shares allotted to them on the basis of one new share for every five shares held as at 10th June 2020", "2020-08-04"))
        self.assertEqual((a["status"], a["creditDate"], a["creditConfirmedBy"]), ("APPROVED", "", "2020-08-04"))

    def test_cancelled(self):
        c = filing("50004_BLUE_KITE_FOODS_PLC-AGM_RESOLUTIONS_PASSED.pdf", "the Company hereby cancels the previously approved bonus issue of 1 (one) share for every 5 (five) shares", "2021-06-01")
        self.assertEqual(one(NOTICE + AGM + PRICE + c)["status"], "CANCELLED")

    def test_a_notice_asking_to_cancel_is_only_a_warning(self):
        c = filing("50004_BLUE_KITE_FOODS_PLC-NOTICE_OF_ANNUAL_GENERAL_MEETING.pdf", "the Company hereby cancels the previously approved bonus issue of 1 (one) share for every 5 (five) shares", "2021-05-01")
        a = one(NOTICE + AGM + c); self.assertEqual(a["status"], "APPROVED"); self.assertIn("cancellation_proposed", a["hold"])

    def test_refused_by_the_regulator_after_approval(self):
        c = filing("50005_BLUE_KITE_FOODS_PLC-NOTICE_OF_ANNUAL_GENERAL_MEETING.pdf", "a bonus of three (3) shares for every two (2) shares held at 20 May 2021. At the last Annual General Meeting held on 20 June 2020 the shareholders approved a bonus of 1 new share for every 5 shares held. "
                   "Unfortunately, the SEC declined to approve the bonus shares.", "2021-04-20")
        acts, _ = S.build(NOTICE + AGM + PRICE + c)
        self.assertEqual({tuple(a["ratio"]): (a["status"], a["refusedByRegulator"]) for a in acts}, {(1, 5): ("CANCELLED", True), (3, 2): ("ANNOUNCED", False)})

    def test_proposed_again_after_cancellation_is_a_new_action(self):
        c = filing("Blue_Kite_Foods_Plc_-_Cancellation_of_the_proposed_bonus_of_1_new_share_for_every_5_shares.pdf", "We refer to our notice", "2020-05-20")
        n = filing("50006_BLUE_KITE_FOODS_PLC-CORPORATE_ACTION.pdf", "Proposed Bonus: 1 new share for every 5 shares", "2020-09-01")
        acts, _ = S.build(NOTICE + c + n); self.assertEqual(sorted(a["status"] for a in acts), ["ANNOUNCED", "CANCELLED"])

    def test_two_ratios_from_equal_sources_are_held(self):
        o = filing("50007_BLUE_KITE_FOODS_PLC-CORPORATE_ACTION.pdf", "Proposed Bonus: 1 new share for every 4 shares. Qualification Date: 10th June 2020", "2020-05-02")
        self.assertIn("ratio_conflict", one(NOTICE + o)["hold"])

    def test_a_moved_date_is_settled_by_the_price_adjustment_or_held(self):
        o = filing("50009_BLUE_KITE_FOODS_PLC-CORPORATE_ACTION.pdf", "Proposed Bonus: 1 new share for every 5 shares. Qualification Date: 12th May 2020", "2020-05-03")
        self.assertIn("qualification_date_conflict", one(NOTICE + o)["hold"])
        a = one(NOTICE + o + PRICE); self.assertEqual((a["qualificationDate"], a["hold"]), ("2020-06-10", []))

    def test_a_history_of_past_bonuses_is_not_an_announcement(self):
        self.assertEqual(filing("50010_BLUE_KITE_FOODS_PLC-SCHEME_DOCUMENT.pdf", "Share capital history 1990 bonus 1:4 1994 Bonus 1:3 1999 bonus 1:5 2004 Bonus 1:1"), [])

    def test_same_ratio_next_year_is_another_action(self):
        n = filing("50008_BLUE_KITE_FOODS_PLC-CORPORATE_ACTION.pdf", "Proposed Bonus: 1 new share for every 5 shares. Qualification Date: 9th June 2021", "2021-05-02")
        self.assertEqual(len(S.build(NOTICE + n)[0]), 2)

    def test_wrong_arithmetic_is_held(self):
        p = weekly("PRICE ADJUSTMENT 1 Blue Kite Foods Plc 11/6/2020 N12.00 NIL 1 for 5 N7.00")
        self.assertIn("exchange_price_does_not_match_ratio", one(NOTICE + p)["hold"])

    def test_order_does_not_matter(self):
        rows = NOTICE + AGM + PRICE; want = S.build(rows)
        for k in range(10):
            r = list(rows); random.Random(k).shuffle(r); self.assertEqual(S.build(r), want)


class Reconstructions(unittest.TestCase):
    DONE = ("Red Lantern Cement Plc: Completion of Share Capital Reconstruction We refer to our market bulletin wherein trading in the shares of Red Lantern Cement Plc was placed on suspension effective Monday, 1 June 2020. "
            "The suspension was lifted on Monday, 8 June 2020 following the completion of the share capital reconstruction. The entire issued share capital of 8,000,000,000 ordinary shares of 50 Kobo each was delisted while the 2,000,000,000 ordinary shares were listed on the same day. ")

    def test_completed_with_counts(self):
        a = one(weekly(self.DONE)); self.assertEqual((a["kind"], a["ratio"], a["status"], a["effectiveDate"], a["sharesBefore"], a["sharesAfter"]), ("SPLIT", [1, 4], "COMPLETED", "2020-06-08", 8000000000, 2000000000))

    def test_next_company_figures_are_not_borrowed(self):
        t = self.DONE.replace("The entire issued share capital of 8,000,000,000 ordinary shares of 50 Kobo each was delisted while the 2,000,000,000 ordinary shares were listed on the same day. ", "") + "Green Harbour Bank Plc: Proposed Share Capital Reconstruction The shares will be reduced from 9,000,000,000 ordinary shares to 3,000,000,000 ordinary shares."
        got = {a["issuer"]: (a["ratio"], a["hold"]) for a in S.build(weekly(t))[0]}
        self.assertEqual(got["RED LANTERN CEMENT"], (None, ["ratio_not_stated"])); self.assertEqual(got["GREEN HARBOUR BANK"][0], [1, 3])

    def test_nominal_value_change_only(self):
        self.assertEqual(weekly("Red Lantern Cement Plc: Share Capital Reconstruction The nominal value has been reduced from 50 Kobo to 2 Kobo. The transaction will have no impact on the number of outstanding shares."), [])

    def test_company_in_the_price_table_is_not_the_subject(self):
        r = weekly("GREEN HARBOUR BANK PLC 18.20 16.40 -1.80 -9.89 SHARES RECONSTRUCTION The delisting of 8,000,000,000 ordinary shares and listing of 2,000,000,000 ordinary shares")
        self.assertFalse([x for x in r if x["key"] == "GREEN HARBOUR BANK"])

    def test_price_fall_alone_says_nothing(self):
        self.assertEqual(weekly("RED LANTERN CEMENT PLC 8.00 2.00 -6.00 -75.00 PRICE ADJUSTMENT 1 Red Lantern Cement Plc 11/6/2020 N8.00 N0.50 NIL N7.50"), [])


class Names(unittest.TestCase):
    def test_shared_first_word_is_not_a_match(self):
        self.assertNotEqual(S.issuer("FORTIS MICROFINANCE BANK PLC")[0], S.issuer("FORTIS GLOBAL INSURANCE PLC")[0])

    def test_two_spellings_join_only_with_proof(self):
        a = filing("1_SILVER OAK MILLS PLC-X.pdf", "Proposed Bonus: 1 new share for every 7 shares. Qualification Date: 10th June 2020")
        b = weekly("PRICE ADJUSTMENT 1 Silver Oak Plc 11/6/2020 N8.00 NIL 1 for 7 N7.00")
        self.assertEqual(len(S.build(a + b)[0]), 1)
        c = weekly("PRICE ADJUSTMENT 1 Silver Oak Plc 11/6/2020 N9.00 NIL 1 for 8 N8.00")
        self.assertEqual(len(S.build(a + c)[0]), 2)

    def test_month_first_date(self):
        r = weekly("PRICE ADJUSTMENT 1 Silver Oak Plc 06/11/2020 N8.00 NIL 1 for 7 N7.00")
        self.assertEqual(r[0]["ex"], "2020-06-11")
        self.assertEqual(weekly("PRICE ADJUSTMENT 1 Silver Oak Plc 01/02/2020 N8.00 NIL 1 for 7 N7.00")[0]["ex"], "")


class Coverage(unittest.TestCase):
    def test_a_wrongly_named_report_is_not_cover_and_a_gap_is_shown(self):
        from collector.share_action_build import gaps, weeks
        w = weeks([[W.format("05-06-2020"), "2020-06-05", True, False], [W.format("12-06-2020"), "2020-06-12", True, False], [W.format("12-06-2019"), "2020-06-12", True, False], [W.format("03-07-2020"), "2020-07-03", True, False], ["A PLC-X.pdf", "2020-07-03", False, True]])
        self.assertEqual([str(x) for x in w], ["2020-06-05", "2020-06-12", "2020-07-03"]); self.assertEqual([(str(a), str(b)) for a, b in gaps(w)], [("2020-06-12", "2020-07-03")])


if __name__ == "__main__":
    unittest.main()
