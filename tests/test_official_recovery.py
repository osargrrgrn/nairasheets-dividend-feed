"""Recovery with the exchange's list, the daily check and its safeguards. All issuers are made up."""
import unittest
import unittest.mock

from collector import daily_check as dc
from collector.gap_discovery import wanted
from collector.official_check import exchange_state, settle
from collector.parse import parse_dividend_pdf
from collector.rounding_rules import classify, settle as settle_rule


def paper(n, amount=0.0, q="", p="", filed="2025-04-01", title="ZENDA PLC-CORPORATE ACTIONS", **k):
    return dict(dict(ticker="ZENDA", company="Zenda Plc", dividend_per_share=amount, currency="NGN", dividend_type="final", qualification_date=q, payment_date=p, closure_date="", announcement_date="", registrar="",
                     status="declared", source_url=f"https://x/{n}_ZENDA.pdf", source_title=title, confidence="high", unverified=[], filed=filed), **k)


def marks(*days, who="ZENDA", last="2025-12-31"): return {who: [[ex, dict(exDiv=ex, final=str(a)), "daily"] for ex, a in days], "OTHER": [[last, {}, "daily"]]}
def run(papers, m, published=(), held=(), **k): return settle(papers, list(published), list(held), m, {"ZENDA": "ZENDA"}, **k)


class Recovery(unittest.TestCase):
    def test_amount_in_one_paper_dates_in_another(self):
        done, wait, _ = run([paper(1, 0, "2025-05-21", "2025-05-28"), paper(2, 0.07, filed="2025-05-29", title="ZENDA PLC-AGM RESOLUTIONS")], marks(("2025-05-22", 0.07)))
        self.assertEqual([(e["dividend_per_share"], e["qualification_date"], e["payment_date"]) for e in done], [(0.07, "2025-05-21", "2025-05-28")]); self.assertEqual(wait, [])

    def test_no_payment_day_is_never_made_up(self):
        done, wait, _ = run([paper(1, 0.5, "2025-05-21")], marks(("2025-05-22", 0.5)))
        self.assertEqual(done, []); self.assertEqual((wait[0]["payment_date"], wait[0]["payment_basis"]), ("", "not_established"))

    def test_disagreeing_payment_days_stay_open(self):
        done, wait, _ = run([paper(1, 0.5, "2025-05-21", "2025-06-02"), paper(2, 0.5, "2025-05-21", "2025-06-09")], marks(("2025-05-22", 0.5)))
        self.assertEqual(done, []); self.assertIn("disagree", wait[0]["payment_note"])

    def test_another_amount_recovers_nothing(self): self.assertEqual(run([paper(1, 0.9, "2025-05-21", "2025-06-02")], marks(("2025-05-22", 0.5)))[:2], ([], []))
    def test_the_list_alone_recovers_nothing_in_the_feed(self): self.assertEqual(run([], marks(("2025-05-22", 0.5)))[:2], ([], []))
    def test_the_list_alone_is_labelled_in_the_history(self): self.assertEqual(run([], marks(("2025-05-22", 0.5)), list_only=True)[1][0]["evidence"], "exchange_list")
    def test_published_dividend_is_not_doubled(self): self.assertEqual(run([paper(1, 0.5, "2025-05-21", "2025-06-02")], marks(("2025-05-22", 0.5)), [paper(1, 0.5, "2025-05-21", "2025-06-02")])[:2], ([], []))
    def test_repeated_list_days_are_one_dividend(self):
        m = {"ZENDA": [[d, dict(exDiv="2025-05-22", final="0.5"), "daily"] for d in ("2025-05-22", "2025-06-22", "2025-07-22")]}
        self.assertEqual(len(run([paper(1, 0.5, "2025-05-21", "2025-06-02")], m)[0]), 1)
    def test_undated_paper_that_fits_two_dividends_is_not_used(self): self.assertEqual(run([paper(1, 0.1, filed="2025-06-15", title="ZENDA PLC-PRESS RELEASE")], marks(("2025-05-22", 0.1), ("2025-08-08", 0.1)))[:2], ([], []))
    def test_cancelled_is_not_revived(self): self.assertEqual(run([paper(1, 0.5, "2025-05-21", "2025-06-02", status="cancelled")], marks(("2025-05-22", 0.5)))[:2], ([], []))
    def test_a_proposal_is_not_promoted_by_the_ex_day(self): self.assertEqual(run([paper(1, 0.5, "2025-05-21", "2025-06-02", status="proposed")], marks(("2025-05-22", 0.5)))[0][0]["status"], "proposed")

    def test_states(self):
        m = marks(("2025-05-22", 0.5)); s = lambda *a, **k: exchange_state(paper(1, *a, **k), m, {"ZENDA": "ZENDA"})
        self.assertEqual([s(0.5, "2025-05-21"), s(5.0, "2025-05-21"), s(0.5, "2026-05-21"), s(0.5, "2025-09-01"), s(0.03, "2025-05-21", currency="USD")], ["agrees", "differs", "not_yet", "not_shown", "foreign"])
        self.assertEqual(exchange_state(paper(1, 0.5, "2025-05-21", ticker="FUNDX"), m, {}), "not_covered")

    def test_gap_queues_only_near_notices(self):
        f = [("a_CORPORATE_DISCLOSURE.pdf", "u1", "2025-04-24", "ZENDA"), ("a_QUARTER_1_FINANCIAL_STATEMENT.pdf", "u2", "2025-04-24", "ZENDA"), ("b.pdf", "u3", "2023-04-24", "ZENDA"), ("c.pdf", "u4", "2025-04-24", "OTHER")]
        self.assertEqual([x["url"] for x in wanted([("ZENDA", "2025-05-12", [4.0])], f, set())], ["u1"])


class Amounts(unittest.TestCase):
    def read(self, s): e = parse_dividend_pdf("ZENDA PLC hereby announce as follows: Proposed Dividend " + s + " subject to appropriate withholding tax and approval will be paid to shareholders", "u", "ZENDA PLC CORPORATE ACTION"); return e.dividend_per_share, bool(e.unverified)
    def test_wordings(self):
        for s, v in (("A Final Dividend of 7kobo per Nominal value of the Ordinary Shares,", 0.07), ("A Final Dividend of N1.25 kobo gross for every ordinary share of 50k each,", 1.25), ("A Final Dividend of =N=0.50 for every share of 50K,", 0.5), ("A Final Dividend of 40 kebo for every share of 50 Kobo,", 0.4)): self.assertEqual(self.read(s), (v, False), s)
    def test_part_of_a_kobo_is_held(self): self.assertEqual(self.read("A Final Dividend of 0.05k per share,"), (0.05, True))
    def test_damaged_amount_is_not_cut_short(self): self.assertEqual(self.read("A Final Dividend of N3.sok for every share of 50K,")[0], 0.0)
    def test_part_already_paid(self): self.assertEqual(self.read("A final Dividend of 40k per N2.00k ordinary share out of which 6k per N2.00k had been paid to shareholders in December and the final 34k,")[0], 0.34)
    def test_year_total_is_not_the_dividend(self): self.assertNotEqual(self.read("we propose a full year dividend of N5.50k per share for 2025 comprising an interim dividend of N1.50k paid in August, and a final of N4.00k,")[0], 5.5)


class Daily(unittest.TestCase):
    got = {f"C{i}": dict(exDiv="2025-01-02") for i in range(150)}
    def test_safeguards(self):
        j = lambda *a, **k: dc.judge(*a, **k)[0]
        self.assertEqual(j("2025-06-10", self.got, "2025-06-11", 150), "SOUND"); self.assertEqual(j("2025-06-10", None, "2025-06-11", 150), "FAILED")
        self.assertEqual(j("2025-06-10", dict(list(self.got.items())[:70]), "2025-06-11", 150), "INCOMPLETE"); self.assertEqual(j("2025-06-02", self.got, "2025-06-11", 150), "STALE")
        self.assertEqual(j("2025-06-10", self.got, "2025-06-11", 150, upcoming=[(f"C{i}", "2025-06-03") for i in range(5)]), "FROZEN")
    def test_holidays_do_not_make_it_stale(self): self.assertEqual(dc.judge("2025-06-04", self.got, "2025-06-11", 150, closed={"2025-06-06", "2025-06-09"})[0], "SOUND")
    def test_kinds(self):
        m = marks(("2025-05-22", 5.0)); c = {"ZENDA": "ZENDA"}; k = lambda *rows: [f[0] for f in dc.findings(list(rows), m, c)]; good = paper(1, 5.0, "2025-05-21", "2025-06-02", event_id="a")
        self.assertEqual([k(good), k(dict(good, dividend_per_share=1.0)), k(dict(good, dividend_per_share=0.004)), k(), k(dict(good, qualification_date="2025-04-25")), k(good, dict(good, event_id="b", payment_date="2025-06-09"))],
                         [[], ["amount"], ["currency"], ["missing"], ["date", "not_shown"], ["duplicate"]])
    def test_undated_dividends_are_checked_too(self): self.assertEqual(dc.findings([paper(1, 5.0, "2025-05-21", "", event_id="a")], marks(("2025-05-22", 5.0)), {"ZENDA": "ZENDA"}), [])
    def test_unsound_is_never_verified(self): self.assertFalse(dc.report("STALE", "", "2025-06-10", [], {}, {})["verified"])
    def test_sound_but_different_is_not_verified(self):
        r = dc.report("SOUND", "", "2025-12-31", [paper(1, 5.0, "2025-05-21")], marks(("2025-05-22", 0.5)), {"ZENDA": "ZENDA"}); self.assertFalse(r["verified"]); self.assertEqual(r["counts"], {"amount": 1})


class Accounts(unittest.TestCase):
    entry = dict(ticker="ZENDA", document="ZENDA AUDITED ACCOUNTS 2025.pdf", url="acc", filed="2026-03-30", yearEnd=[2025, 12], audited=True, paid=[[0.12, "w"]])
    def test_paid_is_read_and_proposed_is_not(self):
        from collector.accounts_evidence import read
        self.assertEqual([a for a, _ in read("In respect of the previous year, a dividend of 12 kobo per share amounting to N719 million was paid during the year.")], [0.12])
        self.assertEqual(read("The directors have proposed a dividend of 15 kobo per share for approval."), []); self.assertEqual(read("Unclaimed dividend of 12 kobo per share has not been paid."), [])
    def test_accounts_prove_the_amount_and_nothing_else(self):
        done, wait, _ = run([], marks(("2025-05-22", 0.12)), accounts=[self.entry]); self.assertEqual(done, []); self.assertEqual((wait[0]["payment_date"], wait[0]["evidence"]), ("", "audited_accounts_and_exchange_list"))
        done, _, _ = run([paper(1, 0, "2025-05-21", "2025-06-02")], marks(("2025-05-22", 0.12)), accounts=[self.entry]); self.assertEqual(done[0]["payment_date"], "2025-06-02")
    def test_wrong_year_amount_or_unaudited_does_not_count(self):
        for change in (dict(yearEnd=[2024, 12]), dict(paid=[[0.2, "w"]]), dict(audited=False)): self.assertEqual(run([], marks(("2025-05-22", 0.12)), accounts=[{**self.entry, **change}])[:2], ([], []))
    def test_without_the_list_accounts_add_nothing(self): self.assertEqual(run([], {"OTHER": [["2025-12-31", {}, "daily"]]}, accounts=[self.entry])[:2], ([], []))


class FeedFile(unittest.TestCase):
    def test_undated_row_is_kept_and_marked(self):
        import csv, pathlib, tempfile
        from collector.entitlements import rows_without_payment_day
        from collector.publish import write_csv
        w = dict(paper(1, 0.5, "2025-05-21"), event_id="a", payment_note="payment_date: no document states it"); d = dict(paper(2, 0.7, "2025-05-21", "2025-06-02"), event_id="b")
        self.assertEqual(rows_without_payment_day([w], [dict(d, dividend_per_share=0.5)]), [])
        with tempfile.TemporaryDirectory() as t:
            p = pathlib.Path(t) / "f.csv"; write_csv(p, [d] + rows_without_payment_day([w], [d])); r = list(csv.DictReader(p.open(encoding="utf-8-sig")))
        self.assertEqual([(x["payment_date"], x["payment_date_status"], x["payment_note"]) for x in r], [("2025-06-02", "confirmed", ""), ("", "unconfirmed", "no official paper found that states it clearly")])
    def test_dividend_table_in_accounts(self):
        from collector.accounts_evidence import read
        t = "Dividend proposed 400,000 720,000 Number of shares issued and ranking for dividend {n} 6,000,000 Proposed dividend per share (kobo) 10 12 Dividend paid during the year 720,000 600,000 Dividend paid per share ({u}) {e} 10 There were no events"
        self.assertEqual([a for a, _ in read(t.format(n="6,000,000", u="kobo", e="12"))], [0.12]); self.assertEqual([a for a, _ in read(t.format(n="6,000,000,000", u="kobo", e="12"))], [0.12])
        self.assertEqual([a for a, _ in read(t.format(n="480,000", u="naira", e="1.50"))], [1.5])
        self.assertEqual(read(t.format(n="6,000,000", u="kobo", e="15")), []); self.assertEqual(read("Dividend paid per share (kobo) 12 10"), []); self.assertEqual(read("Proposed dividend per share (kobo) 12 10 Dividend proposed 720,000 Number of shares in issue 6,000,000"), [])
    def test_accounts_are_shared_out(self):
        from collector.accounts_evidence import choose
        files = [(f"{i}_ZENDA-ANNUAL_REPORT_{i}.pdf", f"z{i}", "2025-06-01", "ZENDA") for i in range(20)] + [("9_MOKO-QUARTER_5-_FINANCIAL_STATEMENT_FOR_2024.pdf", "m5", "2025-03-31", "MOKO"), ("8_MOKO-FINANCIAL_STATEMENTS_FOR_2024.pdf", "m1", "2025-02-01", "MOKO"), ("7_MOKO-QUARTER_5.pdf", "old", "2020-03-31", "MOKO")]
        asked = [("ZENDA", "2024-11-06", [4.0]), ("ZENDA", "2025-03-06", [5.0]), ("MOKO", "2024-10-08", [0.12])]; got = [u for _, u, _, _ in choose(asked, files, set(), 4)]
        self.assertIn("m5", got[:3]); self.assertEqual(len(got), 4); self.assertNotIn("old", [u for _, u, _, _ in choose(asked, files, set(), 99)]); self.assertNotIn("m5", [u for _, u, _, _ in choose(asked, files, {"m5"}, 99)])
        self.assertLessEqual(sum(w == "ZENDA" for w, *_ in choose(asked, files, set(), 99)), 6)
    def test_list_that_contradicts_itself(self):
        from collector.daily_check import changed
        day = lambda d, **v: [d, dict(exDiv="2025-05-13", **v), "daily"]
        self.assertEqual(changed([day("2025-05-14", final="0.5"), day("2025-05-20", final="0.8")], ["2025-05-13"], 0.5), [("2025-05-13", 0.5, 0.8)])
        self.assertEqual(changed([day("2025-05-14", final="0.8"), day("2025-05-20", final="0.5")], ["2025-05-13"], 0.5), [])
        self.assertEqual(changed([day("2025-05-14", final="0.5"), day("2025-05-20", final="0.5", interim="0.2")], ["2025-05-13"], 0.5), [])
        self.assertEqual(changed([day("2025-05-14", final="0.5"), ["2026-05-20", {"exDiv": "2026-05-13", "final": "0.9"}, "daily"]], ["2025-05-13"], 0.5), [])
    def test_note_is_plain(self):
        from collector.entitlements import plain_note
        self.assertEqual(plain_note("payment_date: official documents disagree: 2025-06-02 (1_ZENDA); 2025-06-09 (2_ZENDA, 3_ZENDA)"), "official papers give different dates: 2025-06-02, 2025-06-09")
    def test_symbols_follow_chains_and_leave_the_unproven(self):
        from collector import symbol_changes as sc
        reg = [dict(old="OLDA", new="MIDA", ratio=[1, 1]), dict(old="MIDA", new="NEWA", ratio=[1, 1])]
        with unittest.mock.patch.object(sc, "register", lambda: reg), unittest.mock.patch.object(sc, "_load_renames", dict): self.assertEqual((sc.canonical_ticker("OLDA"), sc.symbol_map(), sc.canonical_ticker("ZENDA")), ("NEWA", {"OLDA": "NEWA", "MIDA": "NEWA"}, "ZENDA"))


class Rounding(unittest.TestCase):
    act = dict(issuer="ZENDA", kind="SPLIT", effectiveDate="2022-03-30", qualificationDate="", exDate="")
    def rule(self, **k): return dict(dict(company="ZENDA", kind="SPLIT", rule="ROUND_UP", filed="2021-12-31", url="u", document="d", words="w"), **k)
    def test_classify(self):
        self.assertEqual(classify("After the share reconstruction, holders left with fractional shares will have their shares rounded up to the next whole share")[0][:2], ("SPLIT", "ROUND_UP"))
        self.assertEqual(classify("The bonus shares due to a fraction of a share shall be rounded down")[0][:2], ("BONUS", "ROUND_DOWN"))
    def test_rule_reaches_its_event(self): self.assertEqual(settle_rule(self.act, [self.rule()], [])[0], "ROUND_UP")
    def test_other_company_or_kind_does_not(self): self.assertEqual([settle_rule(self.act, [self.rule(**k)], [])[0] for k in (dict(company="OTHER"), dict(kind="BONUS"))], ["", ""])
    def test_disagreement_applies_nothing(self): self.assertEqual(settle_rule(self.act, [self.rule(), self.rule(rule="ROUND_DOWN", url="v")], [])[0], "")


class WhoAndWhat(unittest.TestCase):
    def test_a_name_of_common_words_names_nobody_else(self):
        from collector import tickers
        with unittest.mock.patch.dict(tickers.ALIASES, {"REAL ESTATE INVESTMENT TRUST": "GENX"}, clear=True):
            self.assertEqual(tickers.resolve_ticker("", "44052 QUILLA REAL ESTATE INVESTMENT TRUST DISTRIBUTION"), ""); self.assertEqual(tickers.resolve_ticker("", "44052 REAL ESTATE INVESTMENT TRUST DISTRIBUTION"), "GENX")
    def test_reconstruction_paper_cancels_no_dividend(self):
        from collector.revisions import cancels_dividend
        self.assertFalse(cancels_dividend("The reconstruction involves the cancellation of three shares in every four held. Dividend will be paid on 28 May"))
        self.assertTrue(cancels_dividend("The Board hereby announces that the proposed dividend of 10 kobo has been cancelled"))
    def test_registrar_and_funds(self):
        from collector.identify import recognise
        t = "QUILLA PROPERTY FUND announces a distribution of N3.70 per unit to unitholders. Registrar: Africa Prudential Plc, Lagos. Africa Prudential Plc will pay. "
        self.assertEqual(recognise("", "Corporate Action Announcement", t), "")


if __name__ == "__main__": unittest.main()
