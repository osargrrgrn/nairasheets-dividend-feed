"""Fictional companies only. Each rule has a case where it must act and a case where it must not."""
import unittest
from collector import share_action_record as R
from collector import share_actions as S
from collector.official_record import successors
from collector.capital_history import history, shown

LAST = "2026-12-01"


def act(**k):
    a = dict(issuer="ZUMA", kind="BONUS", ratio=[1, 5], status="ANNOUNCED", qualificationDate="", exDate="", closureDate="", effectiveDate="", listingDate="", creditDate="", hold=[], approvalFrom="", exchangeAdjusted=False, exchangePriceMatches=None,
             sharesBefore=None, sharesAfter=None, evidence=[dict(filed="2025-03-01")]); a.update(k); return a


def run(a, seq, marks=(), last=LAST):
    acts, leads = R.apply([a] if isinstance(a, dict) else a, {"ZUMA": seq}, {"ZUMA": [["2025-01-01", {"exScrip": m}, "daily"] for m in marks]}, last)
    return acts, leads


BASE = ["2020-01-02", 1_000_000_005]


class Bonus(unittest.TestCase):
    def test_count_rises_by_the_ratio_after_the_register_day(self):
        (a,), leads = run(act(qualificationDate="2025-04-10"), [BASE, ["2025-04-11", 1_200_000_006]])
        self.assertEqual((a["status"], a["approvalFrom"], a["listingDate"], a["listingFrom"], R.stage(a, LAST)), ("APPROVED", "exchange_listing", "2025-04-11", "exchange_share_count", "ESTIMATED")); self.assertEqual(leads, [])

    def test_never_called_credited(self):
        (a,), _ = run(act(qualificationDate="2025-04-10"), [BASE, ["2025-04-11", 1_200_000_006]])
        self.assertEqual(a["creditDate"], ""); self.assertNotEqual(R.stage(a, LAST), "CONFIRMED")

    def test_a_recent_listing_without_a_resolution_is_not_estimated(self):
        (a,), _ = run(act(qualificationDate="2026-10-10", evidence=[dict(filed="2026-09-01")]), [BASE, ["2026-10-12", 1_200_000_006]])
        self.assertEqual((a["status"], R.stage(a, LAST)), ("ANNOUNCED", "LISTED_NOT_YET_APPROVED"))

    def test_cancellation_wins_over_the_count(self):
        (a,), _ = run(act(qualificationDate="2023-04-10", status="CANCELLED"), [BASE, ["2023-04-11", 1_200_000_006]])
        self.assertEqual(R.stage(a, LAST), "CANCELLED")

    def test_a_rise_of_another_size_proves_nothing(self):
        (a,), _ = run(act(qualificationDate="2025-04-10"), [BASE, ["2025-04-11", 1_300_000_000]])
        self.assertIsNone(a["record"])

    def test_missing_register_day_needs_two_records_that_agree(self):
        ok = act(exDate="2025-04-11", exchangeAdjusted=True, hold=["qualification_date_missing"])
        (a,), _ = run(ok, [BASE, ["2025-04-11", 1_200_000_006]], ["2025-04-11"])
        self.assertEqual((a["hold"], a["qualificationFrom"], a["qualificationDate"]), ([], "ex_date", ""))
        (b,), _ = run(act(exDate="2025-04-11", hold=["qualification_date_missing"]), [BASE])
        self.assertEqual(b["hold"], ["qualification_date_missing"])

    def test_never_listed_needs_a_year_of_unchanged_counts(self):
        (a,), _ = run(act(evidence=[dict(filed="2024-03-01")]), [BASE]); self.assertEqual(R.stage(a, LAST), "NEVER_LISTED")
        (b,), _ = run(act(evidence=[dict(filed="2026-09-01")]), [BASE]); self.assertEqual(R.stage(b, LAST), "PROPOSED")
        (c,), _ = run(act(issuer="KADE", evidence=[dict(filed="2024-03-01")]), [BASE]); self.assertEqual(R.stage(c, LAST), "NO_RECORD_OF_COMPLETION")

    def test_an_event_nobody_announced_is_a_lead_never_an_action(self):
        acts, leads = R.apply([], {"ZUMA": [BASE, ["2025-04-11", 1_200_000_006]]}, {"ZUMA": [["2025-04-11", {"exScrip": "2025-04-11"}, "daily"]]}, LAST)
        self.assertEqual((acts, [(l["kind"], l["day"]) for l in leads]), ([], [("BONUS", "2025-04-11")]))
        self.assertEqual(R.apply([], {"ZUMA": [BASE, ["2025-04-11", 1_200_000_006]]}, {}, LAST)[1], [])       # a rise alone may be a rights issue


class Reconstruction(unittest.TestCase):
    def test_the_count_completes_and_dates_it(self):
        (a,), _ = run(act(kind="SPLIT", ratio=[1, 4], hold=["effective_date_missing"]), [BASE, ["2025-06-02", 250_000_001]])
        self.assertEqual((a["status"], a["effectiveDate"], a["hold"], R.stage(a, LAST)), ("COMPLETED", "2025-06-02", [], "CONFIRMED"))

    def test_ratio_from_an_exact_whole_fall_only(self):
        (a,), _ = run(act(kind="SPLIT", ratio=None, hold=["ratio_not_stated"]), [["2020-01-02", 1_000_000_000], ["2025-06-02", 200_000_000]])
        self.assertEqual((a["ratio"], a["ratioFrom"], a["hold"]), ([1, 5], "exchange_share_count", []))
        (b,), _ = run(act(kind="SPLIT", ratio=None, hold=["ratio_not_stated"]), [["2020-01-02", 1_000_000_000], ["2025-06-02", 215_000_000]])
        self.assertEqual(b["hold"], ["ratio_not_stated"])

    def test_two_notices_of_one_reconstruction_are_one_event(self):
        first = act(kind="SPLIT", ratio=[1, 4], evidence=[dict(filed="2024-01-10")]); done = act(kind="SPLIT", ratio=[1, 4], status="COMPLETED", effectiveDate="2025-06-02", evidence=[dict(filed="2025-06-05")])
        acts, _ = run([first, done], [BASE, ["2025-06-02", 250_000_001]])
        self.assertEqual([R.stage(a, LAST) for a in acts], ["SAME_EVENT", "CONFIRMED"])


class Names(unittest.TestCase):
    def test_a_misread_name_is_settled_by_the_exact_share_count(self):
        rows = [dict(ticker="", key="XPLORE", before=1_234_567_891, after=None), dict(ticker="", key="OTHER", before=1_000_000_000, after=None)]
        R.name_by_count(rows, {"ZUMA": [["2020-01-02", 1_234_567_891]], "KADE": [["2020-01-02", 1_000_000_000]]}, {"ZUMA", "KADE"})
        self.assertEqual([r["key"] for r in rows], ["ZUMA", "OTHER"])         # a round number is shared by many and proves nothing

    def test_a_renamed_company_is_known_by_its_shares(self):
        days = ["2025-01-%02d" % d for d in range(1, 29)]; old = {"OLDSYM": [["2025-01-01", [987_654_321, "ZUMA FOODS PLC"]]]}
        last = {"OLDSYM": ("2025-01-10", [987_654_321, ""]), "NEWSYM": (days[-1], [0, ""])}
        self.assertEqual(successors({**old, "NEWSYM": [["2025-01-11", [987_654_321, "ZUMA HOLDINGS PLC"]]]}, last, days), {"OLDSYM": "NEWSYM"})
        self.assertEqual(successors({**old, "NEWSYM": [["2025-01-11", [987_000_000, "ZUMA HOLDINGS PLC"]]]}, last, days), {})


class Reading(unittest.TestCase):
    def test_one_companys_bonus_is_not_joined_to_the_next_companys_listing(self):
        t = "A total of 9,000,000 ordinary shares belonging to KADE AIR PLC were admitted to trade on Tuesday 31st January, 2017. The equity price of ZUMA PHARMA PLC was adjusted for a bonus issue of 1 for 10."
        self.assertEqual(S.weekly_listing(t, "2017-02-03"), [])
        u = "A total of 9,000,000 shares were added to the shares outstanding of ZUMA PHARMA PLC as a result of the bonus issue of 1 for 10 on 31st January, 2017."
        self.assertEqual([(r["company"], r["ratio"]) for r in S.weekly_listing(u, "2017-02-03")], [("ZUMA PHARMA PLC", (1, 10))])

    def test_share_capital_history_is_not_an_announcement(self):
        self.assertEqual(S.filing("Zuma Rights Circular.pdf", "2010 1,000,000,000.00 687,500,000.00 1 for 4 bonus issue 2013 1,000,000,000.00 859,375,000.00", "2020-05-29", "Zuma Plc"), [])

    def test_a_choice_of_cash_or_shares_is_marked(self):
        r = S.filing("Zuma Plc - Listing of Additional Shares.pdf", "The shares arose from the declaration of 1 for 85 bonus or 25 kobo dividend by the company.", "2015-06-19", "Zuma Plc")
        self.assertTrue(r and all(x["choice"] for x in r))
        r = S.filing("Zuma Plc - Corporate Action.pdf", "Proposed bonus 1 for 5 to all shareholders.", "2015-06-19", "Zuma Plc"); self.assertTrue(r and not any(x["choice"] for x in r))

    def test_accounts_and_history_tables(self):
        self.assertEqual([r[:3] for r in history(["2010   1,000,000,000   687,500,000   1 for 4 bonus issue", "2011 rights 1 for 2 bonus", "bonus 1 for 4"])], [[2010, 1, 4]])
        self.assertEqual(shown("Bonus issue 200,000,001  At 31 December 1,200,000,006", [BASE, ["2025-04-11", 1_200_000_006]]), [["2025-04-11", True, True]])
        self.assertEqual(shown("At 31 December 1,000,000,005", [BASE, ["2025-04-11", 1_200_000_006]]), [])


if __name__ == "__main__": unittest.main()
