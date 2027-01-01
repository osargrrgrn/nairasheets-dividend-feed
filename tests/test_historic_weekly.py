"""The exchange's weekly market reports, and papers held against them. Invented companies and amounts."""
import unittest
from collector.historic_build import funds_paper
from collector.historic_merge import add_weekly, against_exchange, another_company
from collector.historic_weekly import entries
from collector.sharepoint_index import _tier

OLD = "CORPORATE ACTION COMPANY CLOSURE DATE DIVIDEND BONUS PAYMENT DATE AGM DATE EX-DIV PRICE ORIBA PLC 04/11/2014 N1.50 NIL 19/11/2014 N/A N40.4 ZENDA FOODS PLC 05/11/2014 7.5 kobo NIL 24/11/2014 20/11/2014 N5.29 KOLA PLC 07/11/2014 NIL 1 FOR 2 N/A 20/11/2014 N0.50 NEW LISTING A total of 5,000"
NEW = "S/N Security Closure Date Last Close Price Dividend Bonus Ex-div Price 1 Oriba Plc 10/04/2024 N22.60 N1.80 NIL N20.80 2 Zenda Foods Plc N3.27 N0.03 NIL N3.24 3 Kola Plc 12/04/2024 N5.00 N0.50 NIL N4.90 Company Open Close"
say = lambda es: [(e["name"], e["ex"], e["amount"], e["payment"]) for e in es]
def row(t, a, q="2023-05-31", pay="2023-06-20", proof="one_document", docs=1, cur="NGN", frm="stated", url="https://x/1.pdf"): return dict(ticker=t, dividend_per_share=a, currency=cur, dividend_type="final", qualification_date=q, qualification_from=frm if q else "", payment_date=pay, filed="", status="", proof=proof, documents=docs, tax="", note="", source_url=url, use="")
def week(t, a, q="2023-05-31", pay=""): return dict(ticker=t, dividend_per_share=a, dividend_type="dividend", qualification_date=q, payment_date=pay, first_seen="2023-06-02", source_url="https://x/w.pdf")


class Reports(unittest.TestCase):
    def test_old_table(self): self.assertEqual(say(entries(OLD, "2014-11-07")), [("ORIBA PLC", "2014-11-04", 1.5, "2014-11-19"), ("ZENDA FOODS PLC", "2014-11-05", 0.075, "2014-11-24")])
    def test_payment_before_the_meeting_is_a_swapped_column(self): self.assertEqual(entries(OLD.replace("24/11/2014 20/11/2014", "20/11/2014 24/11/2014"), "2014-11-07")[1]["payment"], "")
    def test_new_table_shared_day_and_a_row_that_does_not_add_up(self): self.assertEqual(say(entries(NEW, "2024-04-12")), [("Oriba Plc", "2024-04-10", 1.8, ""), ("Zenda Foods Plc", "2024-04-10", 0.03, "")])
    def test_month_first_is_settled_by_the_week(self): self.assertEqual(entries(NEW.replace("10/04/2024", "04/10/2024"), "2024-04-12")[0]["ex"], "2024-04-10")
    def test_a_day_outside_the_week_is_no_day(self): self.assertEqual(entries(NEW.replace("10/04/2024", "10/07/2024"), "2024-04-12"), [])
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
    def test_same_dividend_twice(self): r, _ = against_exchange([row("ORIBA", "0.15", pay=""), row("ORIBA", "0.15", docs=2)], [], []); self.assertEqual([(x["payment_date"]) for x in r], ["2023-06-20"])


class WhosePaper(unittest.TestCase):
    def test_fund(self): self.assertEqual([funds_paper(t, "ORIBA") for t in ("ORIBA_ASSET_MANAGEMENT_LIMITED-ETF_30_FINAL_DIVIDEND", "ORIBA_HOLDINGS_PLC-FINAL_DIVIDEND", "ORIBA_PLC-REFUND_OF_DIVIDEND")], [True, False, False])
    def test_registrar_filed_it(self):
        who = lambda name: ("ZENDA", "") if "ZENDA" in name else ("", ""); r = [row("ORIBA", 3.7468, url="https://x/ZNF_Corporate_Action.pdf"), row("ZENDA", 3.7468, url="https://x/ZENDA_FUND-DIVIDEND.pdf")]
        self.assertEqual([x["ticker"] for x in another_company(r, who)[0]], ["ZENDA"])
    def test_a_round_amount_can_be_two_companies(self): r = [row("ORIBA", 0.5, url="https://x/a.pdf"), row("ZENDA", 0.5, url="https://x/ZENDA.pdf")]; self.assertEqual(len(another_company(r, lambda n: ("ZENDA", ""))[0]), 2)


class Titles(unittest.TestCase):
    T = "50001_ORIBA_PLC-%s_CORPORATE_ACTIONS_MAY_2025.pdf"
    def test_opened(self):
        for t in ("CORPORATE_ACTIONS_OF_ORIBA_PLC", "ORIBA_PLC", "ORRIBA_PLC", "CORPERATE_ACTION", "COPORATE_ACTION_DEC_2024", "CORPORATE_AVTION", "CORPORATE_DISCLOSURE", "NOTICE_OF_AGM", "NOTICE_OF_55TH_ANNUAL_GENERAL_MEETING", "RESOLUTIONS_FROM_THE_3RD_ANNUAL_GENERAL_MEETING", "CLOSURE_OF_REGISTER"): self.assertIsNotNone(_tier(self.T % t), t)
    def test_not_opened(self):
        for t in ("CHANGE_OF_NAME", "APPOINTMENT_OF_DIRECTOR", "INSIDER_DEALING", "NOTICE_OF_BOARD_MEETING", "SUSTAINABILITY_REPORT", "CREDIT_RATING"): self.assertIsNone(_tier(self.T % t), t)
    def test_explicit_titles_still_come_first(self): self.assertEqual((_tier(self.T % "FINAL_DIVIDEND"), _tier(self.T % "ORIBA_PLC")), (0, 1))


if __name__ == "__main__": unittest.main()
