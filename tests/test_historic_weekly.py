"""The exchange's weekly market reports, and papers held against them. Invented companies and amounts."""
import unittest
from collector.historic_build import funds_paper, paid_before, paid_on
from collector.historic_merge import add_weekly, against_exchange, another_company, complete, confirm_amounts
from collector.weekly_list import add, announcements, company, entries, joined, marked_down, week_of
from collector.sharepoint_index import _tier

OLD = "CORPORATE ACTION COMPANY CLOSURE DATE DIVIDEND BONUS PAYMENT DATE AGM DATE EX-DIV PRICE ORIBA PLC 04/11/2014 N1.50 NIL 19/11/2014 N/A N40.4 ZENDA FOODS PLC 05/11/2014 7.5 kobo NIL 24/11/2014 20/11/2014 N5.29 KOLA PLC 07/11/2014 NIL 1 FOR 2 N/A 20/11/2014 N0.50 NEW LISTING A total of 5,000"
NEW = "S/N Security Closure Date Last Close Price Dividend Bonus Ex-div Price 1 Oriba Plc 10/04/2024 N22.60 N1.80 NIL N20.80 2 Zenda Foods Plc N3.27 N0.03 NIL N3.24 3 Kola Plc 12/04/2024 N5.00 N0.50 NIL N4.90 Company Open Close"
say = lambda es: [(e["name"], e["ex"], e["amount"], e["payment"]) for e in es]
def row(t, a, q="2023-05-31", pay="2023-06-20", proof="one_document", docs=1, cur="NGN", frm="stated", url="https://x/1.pdf"): return dict(ticker=t, dividend_per_share=a, currency=cur, dividend_type="final", qualification_date=q, qualification_from=frm if q else "", payment_date=pay, filed="", status="", proof=proof, documents=docs, tax="", note="", source_url=url, use="")
def week(t, a, q="2023-05-31", pay=""): return dict(ticker=t, dividend_per_share=a, dividend_type="dividend", qualification_date=q, payment_date=pay, first_seen="2023-06-02", source_url="https://x/w.pdf")


class Reports(unittest.TestCase):
    def test_old_table(self): self.assertEqual(say(entries(OLD, "2014-11-07")), [("ORIBA PLC", "2014-11-04", 1.5, "2014-11-19"), ("ZENDA FOODS PLC", "2014-11-05", 0.075, "2014-11-24")])
    def test_payment_before_the_meeting_is_a_swapped_column(self): self.assertEqual(entries(OLD.replace("24/11/2014 20/11/2014", "20/11/2014 24/11/2014"), "2014-11-07")[1]["payment"], "2014-11-24")
    def test_one_day_for_accounts_another_for_paper_warrants(self): self.assertEqual(say(entries(OLD.replace("NIL 19/11/2014 N/A", "NIL 19/11/2014- E-dividend 21/11/2014-Dividend warrants N/A"), "2014-11-07"))[0][3], "2014-11-19")
    def test_no_meeting_written_NA(self): self.assertEqual(say(entries(OLD.replace("N1.50 NIL 19/11/2014 N/A", "N1.50 (Interim) NIL 19/11/2014 NA"), "2014-11-07"))[0], ("ORIBA PLC", "2014-11-04", 1.5, "2014-11-19"))
    def test_new_table_shared_day_and_a_row_that_does_not_add_up(self): self.assertEqual(say(entries(NEW, "2024-04-12")), [("Oriba Plc", "2024-04-10", 1.8, ""), ("Zenda Foods Plc", "2024-04-10", 0.03, ""), ("Kola Plc", "2024-04-12", 0.5, "")]); self.assertEqual([e["name"] for e in entries(NEW, "2024-04-12") if e.get("doubtful")], ["Kola Plc"])
    def kept(self): store = dict(read={}, marks={}); add(store, "Week Ended 12-04-2024.pdf", NEW + " " * 10 + "x " * 300, lambda n: n.split()[0].upper()); self.assertTrue(store["marks"]); return store
    def test_a_doubtful_row_is_never_kept_as_evidence(self): self.assertNotIn("Kola", str(self.kept()))
    def test_month_first_is_settled_by_the_week(self): self.assertEqual(entries(NEW.replace("10/04/2024", "04/10/2024"), "2024-04-12")[0]["ex"], "2024-04-10")
    def test_a_day_outside_the_week_is_no_day(self): self.assertEqual(entries(NEW.replace("10/04/2024", "10/07/2024"), "2024-04-12")[:-1], [])
    def test_a_bad_row_costs_only_itself(self):
        t = "S/N Security Ex-Div Date Last Close Price Dividend Bonus Ex-Div Price 1 ORIBA PLC 03/06/2026 ₦5.00 ₦1.00 NIL ₦1.55.75 4 ZENDA PLC 04/06/2026 ₦570.00 ₦7.20 NIL ₦562.80 5 KOLA PLC 04/06/2026 N17.90 N1.10 NIL N16:80 6 11 Plc 05/06/2026 N195.10 N8.25 - N186.85 Company Open Close 1 TAMBI PLC 47.85 76.90 29.05"
        self.assertEqual([(e["name"], e["amount"]) for e in entries(t, "2026-06-05") if not e.get("doubtful")], [("ZENDA PLC", 7.2), ("KOLA PLC", 1.1), ("11 Plc", 8.25)])
    def test_last_year_left_in_the_form(self): self.assertEqual(entries("S/N Security Closure Date Last Close Price Dividend Bonus Ex-div Price 1 Oriba Plc 25/04/2024 N18.85 N1.00 NIL N17.85", "2025-04-25")[0]["ex"], "2025-04-25")
    def test_dividend_printed_before_the_close(self): self.assertEqual((marked_down("N0.50 N9.20 N8.70"), marked_down("N9.20 N0.50 N8.70"), marked_down("N9.20 N0.50 N8.90"), marked_down("N3.95 N0.07 1 for 3 N2.91")), (0.5, 0.5, 0, 0.07))
    def test_a_file_named_after_the_wrong_year(self):
        t = "1 Oriba Plc 08/06/2022 2 Zenda Plc 10/06/2022"; self.assertEqual((week_of("Week Ended 10-06-2021.pdf", t), week_of("Week Ended 10-06-2022.pdf", t), week_of("Week Ended 10-06-2021.pdf", "")), ("2022-06-10", "2022-06-10", "2021-06-10"))
    def test_misspelt_names(self):
        from collector.share_actions import issuer
        self.assertEqual([company(n, issuer) for n in ("Guiness Nigeria Plc", "GRIEF NIGERIA PLC", "Nestles Nigeria Plc", "Zzyzx Foods Plc")], ["GUINNESS", "VANLEER", "NESTLE", ""])
    def test_notice_passed_on(self):
        t = "ORIBA PLC: Closure of Register – Year Ended 31st March, 2014 - Proposed Dividend 60 kobo, Proposed Bonus 1 for 4, Closure Date 19th - 22nd September, 2014, AGM Date 25th September, 2014, Payment Date 6th October, 2014, AGM Venue: 12; ZENDA PLC Closure of Register Year Ended 31 December 2020 Proposed Dividend: ₦3.60 Proposed Bonus: NIL Qualification Date: 9/17/2014 AGM Date: 10/27/2014 Payment Date: 10/28/2014 Closure of Register Date: 9/18/2014"
        self.assertEqual([(a["name"], a["amount"], a["qualification"], a["closure"], a["payment"]) for a in announcements(t, "2014-08-29")], [("ORIBA PLC", 0.6, "", "2014-09-19", "2014-10-06"), ("ZENDA PLC", 3.6, "2014-09-17", "2014-09-18", "2014-10-28")])
    def test_notice_without_a_unit_is_not_read(self): self.assertEqual(announcements("ORIBA PLC: Closure of Register - Proposed Dividend 60, Closure Date 19th September, 2014", "2014-08-29"), [])
    def test_sentence(self): self.assertEqual(say(entries("The price of Oriba Plc was adjusted on the 10th of April, 2018 for a dividend of N0.65 as declared by the board of directors. The last close price was N11.85, hence the ex-div price N11.20.", "2018-04-13")), [("Oriba Plc", "2018-04-10", 0.65, "")])
    def test_no_table(self): self.assertEqual(entries("ORIBA PLC: Proposed Dividend N0.20, Closure Date 10/04/2024", "2024-04-12"), [])


class Joining(unittest.TestCase):
    def test_full_amount_replaces_a_rounded_one_of_the_list(self): r, _ = add_weekly([row("ORIBA", "0.08", proof="exchange_list", frm="derived")], [week("ORIBA", 0.075)]); self.assertEqual((r[0]["dividend_per_share"], r[0]["proof"], r[0]["use"]), (0.075, "weekly_report", "estimate"))
    def test_never_changes_a_company_paper(self): r, _ = add_weekly([row("ORIBA", "0.08")], [week("ORIBA", 0.075)]); self.assertEqual((len(r), r[0]["dividend_per_share"]), (1, "0.08")); self.assertIn("0.075", r[0]["note"])
    def test_new_one_is_an_estimate(self): r, _ = add_weekly([row("ZENDA", "1")], [week("ORIBA", 0.2)]); self.assertEqual([(x["ticker"], x["use"]) for x in r], [("ORIBA", "estimate"), ("ZENDA", "entitlement")])
    def test_dollar_dividend_in_naira_is_left_out(self): r, n = add_weekly([row("ORIBA", "0.03", cur="USD")], [week("ORIBA", 43.1)]); self.assertEqual((len(r), n["dollar dividend shown in naira"]), (1, 1))
    def test_same_amount_on_a_moved_day_is_not_a_second_dividend(self): r, _ = add_weekly([row("ORIBA", "0.2", q="2023-05-01")], [week("ORIBA", 0.2, q="2023-06-05")]); self.assertEqual(len(r), 1)


class AgainstTheExchange(unittest.TestCase):
    def judge(self, rows, *w): r, _ = against_exchange(rows, [], [week(*x) for x in w]); return {float(x["dividend_per_share"]): x["proof"] for x in r}
    def test_older_figure_for_the_same_day(self): self.assertEqual(self.judge([row("ORIBA", "0.15"), row("ORIBA", "0.2")], ("ORIBA", 0.2)), {0.15: "disputed", 0.2: "one_document"})
    def test_two_real_dividends_add_up(self): self.assertEqual(self.judge([row("ORIBA", "20"), row("ORIBA", "10")], ("ORIBA", 30)), {20.0: "one_document", 10.0: "one_document"})
    def test_one_paper_the_exchange_contradicts(self): self.assertEqual(self.judge([row("ORIBA", "9.8")], ("ORIBA", 0.05)), {9.8: "disputed"})
    def test_two_papers_outweigh_a_swapped_table(self): self.assertEqual(self.judge([row("ORIBA", "0.03", proof="two_documents", docs=2)], ("ORIBA", 0.01)), {0.03: "two_documents"})
    def test_several_amounts_and_nobody_to_ask(self): self.assertEqual(self.judge([row("ORIBA", "45"), row("ORIBA", "0.45")]), {45.0: "disputed", 0.45: "disputed"})
    def test_one_amount_and_nobody_to_ask_stays(self): self.assertEqual(self.judge([row("ORIBA", "45")]), {45.0: "one_document"})
    def test_accounts_alone_prove_no_day(self):
        u = "https://x/40001_ORIBA_PLC-_QUARTER_4_-_FINANCIAL_STATEMENT_FOR_2023.pdf"; self.assertEqual(self.judge([row("ORIBA", "0.5", url=u)]), {0.5: "disputed"}); self.assertEqual(self.judge([row("ORIBA", "0.5", url=u)], ("ORIBA", 0.5)), {0.5: "one_document"})
    def test_same_dividend_twice(self): r, _ = against_exchange([row("ORIBA", "0.15", pay=""), row("ORIBA", "0.15", docs=2)], [], []); self.assertEqual([(x["payment_date"]) for x in r], ["2023-06-20"])


class AnnualReports(unittest.TestCase):
    Y = [dict(ticker="ORIBA", financial_year="2010", status="paid", dividend_per_share="0.075"), dict(ticker="ORIBA", financial_year="2012", status="conflict", dividend_per_share="0.1 / 0.2")]
    def say(self, a, q="2011-08-01", **k): r, _ = confirm_amounts([row("ORIBA", a, q=q, pay="", proof="exchange_list", frm="derived") | k], self.Y); return float(r[0]["dividend_per_share"]), r[0]["proof"]
    def test_exact_amount_from_the_company(self): self.assertEqual(self.say("0.08"), (0.075, "report_and_list"))
    def test_another_amount(self): self.assertEqual(self.say("0.09"), (0.09, "exchange_list"))
    def test_another_year(self): self.assertEqual(self.say("0.08", "2013-08-01"), (0.08, "exchange_list"))
    def test_two_in_one_year_are_not_told_apart(self): r, _ = confirm_amounts([row("ORIBA", "0.08", q=q, pay="", proof="exchange_list") for q in ("2011-03-01", "2011-08-01")], self.Y); self.assertEqual({x["proof"] for x in r}, {"exchange_list"})


class WhosePaper(unittest.TestCase):
    def test_fund(self): self.assertEqual([funds_paper(t, "ORIBA") for t in ("ORIBA_ASSET_MANAGEMENT_LIMITED-ETF_30_FINAL_DIVIDEND", "ORIBA_HOLDINGS_PLC-FINAL_DIVIDEND", "ORIBA_PLC-REFUND_OF_DIVIDEND")], [True, False, False])
    def test_registrar_filed_it(self):
        who = lambda name: ("ZENDA", "") if "ZENDA" in name else ("", ""); r = [row("ORIBA", 3.7468, url="https://x/ZNF_Corporate_Action.pdf"), row("ZENDA", 3.7468, url="https://x/ZENDA_FUND-DIVIDEND.pdf")]
        self.assertEqual([x["ticker"] for x in another_company(r, who)[0]], ["ZENDA"])
    def test_a_round_amount_can_be_two_companies(self): r = [row("ORIBA", 0.5, url="https://x/a.pdf"), row("ZENDA", 0.5, url="https://x/ZENDA.pdf")]; self.assertEqual(len(another_company(r, lambda n: ("ZENDA", ""))[0]), 2)


class PaidBefore(unittest.TestCase):
    T = "An interim dividend of 100 kobo per ordinary share was approved and paid on 17 November 2023. Final Dividend: not applicable. Bonus of 1 for 50. Qualification Date 3 May 2024"
    def test_looking_back(self): self.assertTrue(paid_before([self.T], 1.0, "2024-05-03"))
    def test_a_new_one_of_the_same_amount(self): self.assertFalse(paid_before([self.T + " The Board proposes a final dividend of 100 kobo per share."], 1.0, "2024-05-03"))
    def test_another_amount(self): self.assertFalse(paid_before([self.T + " A final dividend of 50 kobo is proposed."], 0.5, "2024-05-03"))
    def test_still_to_come(self): self.assertFalse(paid_before(["A dividend of 100 kobo will be paid on 17 June 2024"], 1.0, "2024-05-03"))


class SecondOpinion(unittest.TestCase):
    D = {"ORIBA": [["2024-05-30", {"exDiv": "2024-05-27", "final": "0.3"}, "daily"]], "ZENDA": []}
    def w(self, t, ex, a="0.3"): return {"read": [], "marks": {t: [["2024-05-31", {"exDiv": ex, "final": a}, "weekly"]]}}
    def test_what_the_daily_list_leaves_out_is_added(self): self.assertEqual(joined(self.D, self.w("ZENDA", "2024-05-27"))["ZENDA"][0][2], "weekly")
    def test_what_it_has_is_not_counted_twice(self): self.assertEqual(joined(self.D, self.w("ORIBA", "2024-05-28")), self.D)
    def test_another_dividend_of_the_company(self): self.assertEqual(len(joined(self.D, self.w("ORIBA", "2024-11-04"))["ORIBA"]), 2)
    def test_an_unreadable_report_stays_to_be_read(self): st = {"read": [], "marks": {}}; self.assertEqual((add(st, "Week Ended 12-04-2024.pdf", "", str), st["read"]), (0, []))
    def test_read_once(self):
        st = {"read": [], "marks": {}}; who = lambda n: "ORIBA" if n.startswith("Oriba") else ""; text = NEW + " x" * 400
        self.assertEqual((add(st, "Week Ended 12-04-2024.pdf", text, who), add(st, "Week Ended 12-04-2024.pdf", text, who)), (1, 0)); self.assertEqual(st["marks"], {"ORIBA": [["2024-04-12", {"exDiv": "2024-04-10", "final": "1.8"}, "weekly"]]})


class Titles(unittest.TestCase):
    T = "50001_ORIBA_PLC-%s_CORPORATE_ACTIONS_MAY_2025.pdf"
    def test_opened(self):
        for t in ("CORPORATE_ACTIONS_OF_ORIBA_PLC", "ORIBA_PLC", "ORRIBA_PLC", "CORPERATE_ACTION", "COPORATE_ACTION_DEC_2024", "CORPORATE_AVTION", "CORPORATE_DISCLOSURE", "NOTICE_OF_AGM", "NOTICE_OF_55TH_ANNUAL_GENERAL_MEETING", "RESOLUTIONS_FROM_THE_3RD_ANNUAL_GENERAL_MEETING", "CLOSURE_OF_REGISTER"): self.assertIsNotNone(_tier(self.T % t), t)
    def test_not_opened(self):
        for t in ("CHANGE_OF_NAME", "APPOINTMENT_OF_DIRECTOR", "INSIDER_DEALING", "NOTICE_OF_BOARD_MEETING", "SUSTAINABILITY_REPORT", "CREDIT_RATING", "QUARTER_1_-_FINANCIAL_STATEMENT_FOR_2025", "2025_AFS", "CLOSED_PERIOD"): self.assertIsNone(_tier(self.T % t), t)
    def test_a_title_nobody_thought_of_is_opened_last(self):
        for t in ("EXPLANATORY_NOTE", "BOARD_RESOLUTION", "LETTER_TO_SHAREHOLDERS", "H1_2026_EARNINGS_RELEASE", "PRESS_RELEASE_(Q3_UFS)", "2025_AFS_EARNINGS_RELEASE", "POST_CBN_APPROVAL"): self.assertEqual(_tier(self.T % t), 2, t)
    def test_explicit_titles_still_come_first(self): self.assertEqual((_tier(self.T % "FINAL_DIVIDEND"), _tier(self.T % "ORIBA_PLC")), (0, 1))


class PaidOn(unittest.TestCase):
    Q = "2024-08-29"
    def test_sentences(self):
        for t in ("If the dividend is approved, dividend warrants will be posted on the 12th September, 2024 to all shareholders", "that the dividend be paid on September 12 2024 to all shareholders", "On Thursday 12th September 2024, dividends will be paid electronically"): self.assertEqual(paid_on([t], self.Q), "2024-09-12", t)
    def test_holders_of_certificates_abroad_have_their_own_day(self): self.assertEqual(paid_on(["Interim dividend. Note that GDR holders will be paid on 12 September 2024"], self.Q), "")
    def test_a_spoilt_day_beside_a_clear_one(self): self.assertEqual(paid_on(["Dividend warrants will be posted on the 5% day of September, 2024. Agents will be paid on 12th day of September, 2024"], self.Q), "")
    def test_two_days_are_no_day(self): self.assertEqual(paid_on(["dividend paid on 12 September 2024", "dividend paid on 19 September 2024"], self.Q), "")
    def test_other_days_are_not_payment(self):
        for t in ("dividend will be paid to shareholders on the register on 29 August 2024", "The dividend, if approved at the meeting on 12 September 2024", "salaries were paid on 12 September 2024", "dividend paid on 12 September 2022"): self.assertEqual(paid_on([t], self.Q), "", t)


class TwoPapers(unittest.TestCase):
    def paper(self, a=0.0, p="2023-06-20", title="NOTICE OF ANNUAL GENERAL MEETING", filed="2023-05-10", q="2023-05-31", t="ORIBA", warn=()): return dict(ticker=t, dividend_per_share=a, currency="NGN", qualification_date=q, payment_date=p, filed=filed, source_url="https://x/n.pdf", source_title=title, unverified=list(warn))
    def one(self, r, *ps): rows, _ = complete([r], list(ps)); return rows[0]["payment_date"], rows[0]["use"]
    def half(self, **k): return row("ORIBA", "0.1", pay="", proof="amount_only", frm="derived") | k
    def test_resolution_and_notice(self): self.assertEqual(self.one(self.half(), self.paper()), ("2023-06-20", "entitlement"))
    def test_another_day_is_another_dividend(self): self.assertEqual(self.one(self.half(), self.paper(q="2023-05-30")), ("", "estimate"))
    def test_another_amount_is_another_dividend(self): self.assertEqual(self.one(self.half(), self.paper(a=0.3)), ("", "estimate"))
    def test_another_company(self): self.assertEqual(self.one(self.half(), self.paper(t="ZENDA")), ("", "estimate"))
    def test_two_payment_days_settle_nothing(self): self.assertEqual(self.one(self.half(), self.paper(title="CORPORATE ACTION"), self.paper(title="CORPORATE ACTION", p="2023-07-01")), ("", "entitlement"))
    def test_an_amount_only_the_exchange_knows_stays_an_estimate(self): self.assertEqual(self.one(self.half(proof="exchange_list"), self.paper()), ("2023-06-20", "estimate"))
    def test_ordinary_and_special_add_up(self):
        two = self.paper(a=0.65, warn=["dividend_per_share: competing amounts [0.65, 0.55]"]); self.assertEqual(self.one(self.half(dividend_per_share=1.2, proof="weekly_report"), two)[0], "2023-06-20"); self.assertEqual(self.one(self.half(dividend_per_share=1.3, proof="weekly_report"), two)[0], "")
    def test_the_company_s_day_beats_the_one_worked_out(self):
        r, _ = complete([self.half()], [self.paper(a=0.1, q="2023-05-30")]); self.assertEqual((r[0]["qualification_date"], r[0]["payment_date"], r[0]["use"]), ("2023-05-30", "2023-06-20", "entitlement"))
    def test_a_stated_day_is_never_moved(self): r, _ = complete([self.half(qualification_from="stated", proof="one_document")], [self.paper(a=0.1, q="2023-05-30")]); self.assertEqual(r[0]["qualification_date"], "2023-05-31")
    def test_a_doubtful_day_completes_nothing(self): self.assertEqual(self.one(self.half(), self.paper(warn=["qualification_date: misprint"])), ("", "estimate"))



class Words(unittest.TestCase):
    Q = "2024-06-03"
    def test_raised_letters_of_a_scan(self):
        from collector.historic_build import unsmudged
        for t, want in (('Monday July 29" 2019', "Monday July 29 2019"), ("On 10* of June", "On 10 of June"), ("the 19° day of June", "the 19 day of June"), ("3'4 June 2019", "3 June 2019"), ("N0.50 * 2019", "N0.50 * 2019"), ("7% July 2017", "7 July 2017")): self.assertEqual(unsmudged(t), want)
    def test_the_year_left_out(self): self.assertEqual(paid_on(["Qualification Date 3 June 2024 Payment Date On 10* of June dividends will be paid electronically"], self.Q), "2024-06-10")
    def test_the_year_left_out_elsewhere_is_no_day(self): self.assertEqual(paid_on(["dividend warrants were discussed on 10 June and will be posted later"], self.Q), "")
    def test_letter_for_zero(self):
        from collector.historic_build import amount_in
        self.assertEqual(amount_in(["A Final Dividend of NO.65 for every ordinary share of 50 kobo (bringing the dividend to NO.85 per share)"]), (0.65, "NGN"))
        self.assertEqual(amount_in(["A Final Dividend of NO.25K per NO.50K ordinary share"]), (0.25, "NGN"))
        for t in ("the dividend of No. 65 Marina", "RC NO.65 per share", "Dividend of NO.20 per share. Dividend of NO.30 per share"): self.assertEqual(amount_in([t]), (0.0, ""))
    def test_cents(self):
        from collector.historic_build import amount_in
        self.assertEqual(amount_in(["Proposed Dividend US 0.2 cents Proposed Bonus Nil"]), (0.002, "USD")); self.assertEqual(amount_in(["earnings of US 0.2 cents"]), (0.0, "")); self.assertEqual(amount_in(["An Interim Dividend of US2.5 (United States Two Point Five Cents) per Ordinary Share"]), (0.025, "USD")); self.assertEqual(amount_in(["a dividend of US2.5 (two point five dollars)"]), (0.0, ""))
    def test_the_papers_own_label(self):
        from collector.historic_build import labelled
        self.assertEqual(labelled(["closed to Friday, the 17 day of May 2024. Qualification Date [Friday, 10° day of May 2024 On"], "2024-04-15"), "2024-05-10")
        self.assertEqual(labelled(["Qualification Date 10 May 2024. Qualification Date 13 May 2024"], "2024-04-15"), ""); self.assertEqual(labelled(["Qualification Date 10 May 2022"], "2024-04-15"), "")
        c = "the dividend will be paid on 21% August 2024 to members in the Register at the close of business on 7% July 2024"; self.assertEqual(labelled([c], "2024-06-28"), "2024-07-07"); self.assertEqual(labelled([c + ". Qualification Date 17% July 2024"], "2024-06-28"), ""); self.assertEqual(labelled(["Bonus: one new share to members at the close of business on 7 July 2024. Dividend: nil"], "2024-06-28"), "")


class Replaced(unittest.TestCase):
    def go(self, second="312_ZENDA_PLC.pdf", day="2031-05-02", filed="2031-04-01", amount=0.3, n="311"):
        from collector.historic_build import replaced
        x = lambda t, q, f, a: dict(ticker="ZENDA", source_title=t, filed=f, qualification_date=q, payment_date="2031-05-20", dividend_per_share=a, currency="NGN"); return replaced({"a": x(n + "_ZENDA_PLC.pdf", "2031-04-21", "2031-04-01", 0.3), "b": x(second, day, filed, amount)})
    def test_corrected_within_the_day(self): self.assertEqual(self.go(), {"a"}); self.assertEqual(self.go(n="315"), {"b"}); self.assertEqual(self.go(filed="2031-04-12"), {"a"})
    def test_nothing_else_replaces(self):
        for k in (dict(second="312_ZENDA_AGM.pdf"), dict(filed="2031-05-12"), dict(day="2032-04-21"), dict(amount=0.2), dict(day="2031-04-21"), dict(second="ZENDA_PLC.pdf")): self.assertEqual(self.go(**k), set())


class LastWord(unittest.TestCase):
    def go(self, *days, filed=("2031-04-01", "2031-04-20", "2031-04-28")):
        from collector.historic_build import last_word
        return last_word({"documents": ["0", "1", "2"]}, {str(i): dict(source_title=f"{i}_Z.pdf", filed=f, payment_date=d, qualification_date="2031-05-02", dividend_per_share=0.3) for i, (d, f) in enumerate(zip(days, filed))})
    def test_two_later_papers_agree(self): self.assertEqual(self.go("2031-05-20", "2031-05-27", "2031-05-27"), "2031-05-27")
    def test_one_later_paper_is_not_enough(self): self.assertEqual(self.go("2031-05-20", "2031-05-20", "2031-05-27"), ""); self.assertEqual(self.go("2031-05-27", "2031-05-20", "2031-05-27"), "")
    def test_written_after_the_payment(self): self.assertEqual(self.go("2031-05-20", "2031-05-27", "2031-05-27", filed=("2031-04-01", "2031-05-28", "2031-05-29")), "")


class Joining(unittest.TestCase):
    R = dict(ticker="ZENDA", dividend_per_share="0.3", currency="NGN", dividend_type="final", qualification_date="2018-05-04", qualification_from="stated", payment_date="", filed="2018-04-01", proof="one_document", documents=1, note="", source_url="http://x/1_Z.pdf", use="", status="", tax="")
    W = dict(ticker="ZENDA", dividend_per_share="0.3", dividend_type="final", qualification_date="2018-05-04", payment_date="", first_seen="2018-05-11", doubtful="", source_url="u")
    N = dict(ticker="ZENDA", dividend_per_share="0.3", dividend_type="final", qualification_date="2018-05-04", stated="yes", payment_date="2018-05-30", first_seen="2018-04-06", source_url="u")
    def weekly(self, r={}, w={}, held=()):
        from collector.historic_merge import add_weekly
        return add_weekly([{**self.R, **r}], [{**self.W, **w}], held)[0]
    def test_a_day_after_the_share_went_ex_cannot_qualify(self): r = self.weekly(dict(qualification_date="2018-05-10"))[0]; self.assertEqual((r["qualification_date"], r["use"]), ("2018-05-04", "estimate"))
    def test_two_papers_keep_their_day(self): self.assertEqual(self.weekly(dict(qualification_date="2018-05-10", proof="two_documents"))[0]["qualification_date"], "2018-05-10")
    def test_a_day_before_it_stays(self): self.assertEqual(self.weekly(dict(qualification_date="2018-04-27"))[0]["qualification_date"], "2018-04-27")
    def test_payment_day_comes_with_the_day(self): self.assertEqual(self.weekly(dict(qualification_date=""), dict(payment_date="2018-05-30"))[0]["payment_date"], "2018-05-30")
    def test_a_dollar_dividend_gets_the_day_only(self): r = self.weekly(dict(currency="USD", dividend_per_share="0.04", qualification_date=""), dict(dividend_per_share="14.4")); self.assertEqual([(x["dividend_per_share"], x["qualification_date"], x["use"]) for x in r], [("0.04", "2018-05-04", "estimate")])
    def test_the_year_only(self):
        y = dict(qualification_date="", filed="2018-12-31", proof="exchange_list"); r = self.weekly(y); self.assertEqual((len(r), r[0]["qualification_date"]), (1, "2018-05-04")); self.assertEqual(len(self.weekly({**y, "filed": "2016-12-31"})), 2)
    def test_listed_again_in_naira_is_not_a_second_dividend(self):
        from collector.historic_merge import add_weekly
        usd = {**self.R, "currency": "USD", "dividend_per_share": "0.04", "qualification_date": "", "payment_date": "2018-05-30"}; ngn = {**self.R, "proof": "exchange_list", "dividend_per_share": "14.4"}
        self.assertEqual([(r["currency"], r["qualification_date"]) for r in add_weekly([usd, ngn], [])[0]], [("USD", "2018-05-04")]); r = add_weekly([usd, {**ngn, "qualification_date": "2016-05-04"}], [])[0]; self.assertEqual(len(r), 2); self.assertIn("another currency", r[0]["note"])
    def test_doubtful_row_needs_a_paper(self):
        w = dict(doubtful="yes", ticker="ORIBA", dividend_per_share="0.075"); h = dict(ticker="ORIBA", dividend_per_share=0.075, currency="NGN", qualification_date="2018-05-04", payment_date="2018-05-30", unverified=["dividend_per_share: a fraction of a kobo (7.5 kobo)"], source_url="http://x/2_O.pdf")
        self.assertEqual(len(self.weekly(w=w)), 1); self.assertEqual(len(self.weekly(w=w, held=[{**h, "dividend_per_share": 0.08}])), 1); self.assertEqual([r["payment_date"] for r in self.weekly(w=w, held=[h]) if r["ticker"] == "ORIBA"], ["2018-05-30"])
    def notices(self, r={}, x={}):
        from collector.historic_merge import add_notices
        return add_notices([{**self.R, **r}], [{**self.N, **x}])[0]
    def test_an_early_notice_fills_a_gap_and_says_so(self): r = self.notices()[0]; self.assertEqual((r["payment_date"], r["note"]), ("2018-05-30", "payment day as first announced"))
    def test_it_never_overrules(self): self.assertEqual(self.notices(dict(payment_date="2018-06-08"))[0]["payment_date"], "2018-06-08"); self.assertEqual(self.notices(dict(note="official documents disagree"))[0]["payment_date"], "")
    def test_another_amount_adds_nothing(self): self.assertEqual(len(self.notices(x=dict(dividend_per_share="0.4"))), 1)
    def test_alone_it_is_a_proposal(self): self.assertEqual([r["use"] for r in self.notices(x=dict(ticker="ORIBA")) if r["ticker"] == "ORIBA"], ["proposal"])


class Once(unittest.TestCase):
    """The same dividend must never be counted twice, and two dividends must never become one."""
    def go(self, a={}, b={}, marked=("2018-05-04",)):
        from collector.historic_merge import once
        r = {**Joining.R, "use": "entitlement"}; return [(x["qualification_date"], x["payment_date"]) for x in once([{**r, **a}, {**r, **b}], [], [{**Joining.W, "qualification_date": q} for q in marked])[0]]
    def test_same_day(self): self.assertEqual(self.go(dict(payment_date="2018-05-30"), dict(proof="payment_open")), [("2018-05-04", "2018-05-30")])
    def test_same_payment_day(self): self.assertEqual(self.go(dict(payment_date="2018-06-30", proof="exchange_list"), dict(qualification_date="2018-06-20", payment_date="2018-06-30")), [("2018-05-04", "2018-06-30")])
    def test_payment_day_read_as_the_other(self): self.assertEqual(self.go(dict(payment_date="2018-06-30"), dict(qualification_date="2018-06-30", proof="payment_open")), [("2018-05-04", "2018-06-30")])
    def test_one_marking_down(self): self.assertEqual(self.go(dict(proof="exchange_list"), dict(qualification_date="2018-06-08", proof="payment_open")), [("2018-05-04", "")])
    def test_two_real_dividends(self):
        two = dict(qualification_date="2018-05-30", payment_date="2018-06-24"); self.assertEqual(len(self.go(dict(payment_date="2018-05-25"), two)), 2); self.assertEqual(len(self.go({}, two, marked=("2018-05-04", "2018-05-30"))), 2)
        self.assertEqual(len(self.go({}, dict(qualification_date="2018-08-10"))), 2); self.assertEqual(len(self.go({}, dict(dividend_per_share="0.2"))), 2); self.assertEqual(len(self.go({}, dict(ticker="ORIBA"))), 2); self.assertEqual(len(self.go({}, dict(use="proposal"))), 2)


class LaterWord(unittest.TestCase):
    def go(self, filed="2018-03-01", more=(), **w):
        from collector.historic_merge import later_word
        r = {**Joining.R, "payment_date": "2018-05-25"}; p = dict(ticker="ZENDA", payment_date="2018-05-25", dividend_per_share=0.3, filed=filed); return later_word([r], [{**Joining.W, "payment_date": "2018-06-08", **w}], [p, *more])[0][0]["payment_date"]
    def test_the_report_of_the_week_is_later(self): self.assertEqual(self.go(), "2018-06-08")
    def test_a_fresh_paper_or_two_papers_stand(self): self.assertEqual(self.go(filed="2018-05-08"), "2018-05-25"); self.assertEqual(self.go(more=[dict(ticker="ZENDA", payment_date="2018-05-25", dividend_per_share=0.3, filed="2018-03-09")]), "2018-05-25")
    def test_another_dividend(self): self.assertEqual(self.go(dividend_per_share="0.4"), "2018-05-25"); self.assertEqual(self.go(qualification_date="2018-06-01"), "2018-05-25")


class Holidays(unittest.TestCase):
    def test_a_holiday_at_the_weekend_is_given_on_monday(self):
        from collector.historic_forms import before
        self.assertEqual(before("2017-01-03"), "2016-12-30"); self.assertEqual(before("2016-05-31"), "2016-05-27"); self.assertEqual(before("2018-07-03"), "2018-07-02")


if __name__ == "__main__": unittest.main()