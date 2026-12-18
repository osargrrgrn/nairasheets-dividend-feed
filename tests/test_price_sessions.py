from datetime import date, datetime, timezone

import pytest

from collector.price_history import Decision, decide, unchanged_ratio
from collector.sessions import Calendar, assign_session, parse_stamp

CAL = Calendar.load()


def utc(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)


def market(change=0.4, base=100.0, n=146):
    """n tickers; `change` is the share whose price differs from base-level prices."""
    k = int(n * change)
    return {f"T{i:03d}": f"{base + (1 if i < k else 0) + i:.2f}" for i in range(n)}


# --- which session a download belongs to --------------------------------------------------

def test_overnight_download_after_monday_is_monday():
    # Tuesday 2:01 AM Lagos = Tuesday 01:01 UTC: Tuesday's session has not started
    a = assign_session(utc("2026-11-24 01:01"), CAL)
    assert (a.kind, a.session) == ("CLOSE", date(2026, 11, 23))


def test_delayed_run_just_after_midnight_utc_is_still_the_previous_session():
    # the real case that lost 23 Nov: filed under 24 Nov by the old rule
    assert assign_session(utc("2026-11-24 01:58"), CAL).session == date(2026, 11, 23)


def test_download_during_trading_is_intraday_not_a_close():
    a = assign_session(utc("2026-11-30 09:11"), CAL)  # 10:11 Lagos
    assert a.kind == "INTRADAY"
    assert assign_session(utc("2026-11-30 13:53"), CAL).kind == "INTRADAY"  # 14:53 Lagos: still trading since 27 Apr 2026
    assert assign_session(utc("2026-11-30 15:20"), CAL).kind == "INTRADAY"  # 16:20 Lagos: closed at 16:00 but before the 16:30 buffer
    assert assign_session(utc("2026-11-30 07:59"), CAL).kind == "CLOSE"     # 08:59 Lagos: before the 09:00 open


def test_download_after_close_is_that_days_session():
    a = assign_session(utc("2026-11-30 15:30"), CAL)  # 16:30 Lagos
    assert (a.kind, a.session) == ("CLOSE", date(2026, 11, 30))
    assert assign_session(utc("2026-11-30 22:25"), CAL).session == date(2026, 11, 30)


def test_weekend_download_is_fridays_close():
    assert assign_session(utc("2026-11-28 01:55"), CAL).session == date(2026, 11, 27)
    assert assign_session(utc("2026-11-29 12:00"), CAL).session == date(2026, 11, 27)
    assert assign_session(utc("2026-11-30 07:00"), CAL).session == date(2026, 11, 27)  # Monday before the open


def test_holiday_download_is_the_last_completed_session():
    # Thursday 1 Oct 2026 (Independence Day): nothing traded; the data is Wednesday's close
    assert assign_session(utc("2026-10-01 13:00"), CAL).session == date(2026, 9, 30)
    # and Friday 2 Oct before the open is still Wednesday's
    assert assign_session(utc("2026-10-02 06:00"), CAL).session == date(2026, 9, 30)
    assert assign_session(utc("2026-10-02 15:00"), CAL).session == date(2026, 10, 2)


def test_good_friday_and_easter_monday():
    assert assign_session(utc("2026-04-06 15:00"), CAL).session == date(2026, 4, 2)
    assert assign_session(utc("2026-04-07 06:00"), CAL).session == date(2026, 4, 2)


def test_year_missing_from_the_calendar_is_flagged():
    a = assign_session(utc("2028-02-01 15:00"), CAL)
    assert a.calendar_gap is True and "not in the calendar" in a.uncertain
    assert assign_session(utc("2026-11-30 15:00"), CAL).calendar_gap is False


def test_stamp_parsing():
    assert parse_stamp("2026-11-30 22:25 UTC") == utc("2026-11-30 22:25")
    assert parse_stamp("garbage") is None


# --- what to do with a download -----------------------------------------------------------

def test_new_session_is_recorded_under_the_session_date_not_the_download_date():
    prev = {"2026-11-20": market(base=100)}
    d = decide(utc("2026-11-24 01:58"), market(base=100, change=0.4) | {"T000": "999.00"}, prev, CAL)
    assert d.action == "RECORD" and d.session == date(2026, 11, 23) and d.status == "INFERRED"


def test_repeated_download_is_idempotent():
    p = market()
    hist = {"2026-11-23": p}
    d = decide(utc("2026-11-24 01:58"), dict(p), hist, CAL)
    assert d.action == "NOOP"


def test_conflicting_prices_are_not_written_over_history():
    p = market()
    hist = {"2026-11-23": p}
    other = dict(p); other["T001"] = "55555.00"
    # a row from before this system (no download time on record) is never silently replaced
    d = decide(utc("2026-11-24 03:00"), other, hist, CAL)
    assert d.action == "CONFLICT" and d.log is True
    # an older download cannot replace a newer one
    d = decide(utc("2026-11-24 00:30"), other, hist, CAL, recorded_at={"2026-11-23": utc("2026-11-24 01:00")})
    assert d.action == "CONFLICT"
    # a rewrite of most of the market is not a refinement
    wild = {t: f"{float(v) + 7:.2f}" for t, v in p.items()}
    d = decide(utc("2026-11-24 03:00"), wild, hist, CAL, recorded_at={"2026-11-23": utc("2026-11-23 15:30")})
    assert d.action == "CONFLICT"


def test_prices_that_settle_after_the_first_post_close_download_refine_the_same_session():
    first = market()
    later = dict(first)
    for i in range(10): later[f"T{i:03d}"] = f"{float(later[f'T{i:03d}']) + 0.2:.2f}"
    hist = {"2026-11-23": first}
    d = decide(utc("2026-11-23 18:45"), later, hist, CAL, recorded_at={"2026-11-23": utc("2026-11-23 15:18")})
    assert d.action == "UPDATE" and d.session == date(2026, 11, 23)


def test_intraday_download_is_never_filed():
    assert decide(utc("2026-11-30 11:00"), market(), {}, CAL).action == "REJECT"


def test_unchanged_prices_from_a_real_new_session_are_filed():
    # 90% unchanged is a normal quiet session: filed
    prev = {"2026-11-26": market(change=0.0)}
    today = market(change=0.0); 
    for i in range(0, 14): today[f"T{i:03d}"] = f"{float(today[f'T{i:03d}']) + 0.5:.2f}"
    d = decide(utc("2026-11-27 16:00"), today, prev, CAL)
    assert d.action == "RECORD"
    assert unchanged_ratio(today, prev["2026-11-26"])[0] > 0.9


def test_identical_prices_on_a_trading_day_are_flagged_as_stale_source_data():
    prev = {"2026-11-26": market()}
    d = decide(utc("2026-11-27 16:00"), dict(prev["2026-11-26"]), prev, CAL)
    assert d.action == "REJECT" and d.log is True and "stale" in d.reason


def test_stale_repeat_after_a_holiday_does_not_create_a_session():
    # the page still shows Wednesday's close on Thursday 1 Oct; it belongs to Wednesday, which is already filed
    wed = market()
    d = decide(utc("2026-10-01 14:00"), dict(wed), {"2026-09-30": wed}, CAL)
    assert d.action == "NOOP" and d.session == date(2026, 9, 30)


def test_missing_download_time_is_flagged_not_guessed():
    d = decide(None, market(), {}, CAL)
    assert d.action == "REJECT" and d.log is True


def test_too_few_tickers():
    assert decide(utc("2026-11-30 16:00"), {"A": "1.00"}, {}, CAL).action == "REJECT"


def test_source_session_if_available_must_agree():
    ok = decide(utc("2026-11-30 16:00"), market(), {}, CAL, source_session=date(2026, 11, 30))
    assert ok.action == "RECORD" and ok.status == "VERIFIED"
    bad = decide(utc("2026-11-30 16:00"), market(), {}, CAL, source_session=date(2026, 11, 27))
    assert bad.action == "REJECT"


# --- second review round -------------------------------------------------------------------

def changed(prices, k, bump=3.0):
    out = dict(prices)
    for i in range(k):
        t = f"T{i:03d}"
        out[t] = f"{float(out[t]) + bump:.2f}"
    return out


def test_stale_download_cannot_replace_valid_closes_even_if_few_tickers_differ():
    fri = market()
    mon = changed(fri, 35)                       # 35 of 146 = 23.97% differ from Friday: inside the refinement limit
    hist = {"2026-11-27": fri, "2026-11-30": mon}
    rec = {"2026-11-30": utc("2026-11-30 16:00")}
    d = decide(utc("2026-11-30 19:00"), dict(fri), hist, CAL, recorded_at=rec)   # the website reverts to Friday's prices
    assert d.action == "REJECT" and d.log is True and "stale" in d.reason
    # a genuine small refinement still works
    d = decide(utc("2026-11-30 19:00"), changed(mon, 10, 0.2), hist, CAL, recorded_at=rec)
    assert d.action == "UPDATE"


def test_stale_data_matching_an_older_session_is_also_caught():
    a, b, c = market(base=100), market(base=300), market(base=500)
    hist = {"2026-11-23": a, "2026-11-24": b, "2026-11-25": c}
    d = decide(utc("2026-11-26 16:00"), dict(a), hist, CAL)
    assert d.action == "REJECT" and "possible stale" in d.reason


def test_a_session_the_source_confirms_is_not_rejected_for_being_unchanged():
    prev = {"2026-11-26": market()}
    d = decide(utc("2026-11-27 16:00"), dict(prev["2026-11-26"]), prev, CAL, source_session=date(2026, 11, 27))
    assert d.action == "RECORD" and d.status == "VERIFIED"


def test_completeness_is_relative_to_the_previous_session():
    prev = {"2026-11-26": market()}
    ok = {t: v for i, (t, v) in enumerate(changed(prev["2026-11-26"], 40).items()) if i < 139}     # 139 of 146 = 95.2%
    assert decide(utc("2026-11-27 16:00"), ok, prev, CAL).action == "RECORD"
    short = {t: v for i, (t, v) in enumerate(changed(prev["2026-11-26"], 40).items()) if i < 138}
    d = decide(utc("2026-11-27 16:00"), short, prev, CAL)
    assert d.action == "REJECT" and d.log and "incomplete" in d.reason
    assert decide(utc("2026-11-27 16:00"), {t: v for i, (t, v) in enumerate(prev["2026-11-26"].items()) if i < 60}, prev, CAL).action == "REJECT"


def test_without_history_a_download_needs_the_minimum_universe():
    assert decide(utc("2026-11-27 16:00"), market(n=99), {}, CAL).action == "REJECT"
    assert decide(utc("2026-11-27 16:00"), market(n=100), {}, CAL).action == "RECORD"


def test_any_validation_problem_rejects_the_download():
    d = decide(utc("2026-11-27 16:00"), market(), {}, CAL, problems=["ABC: non-finite price 'inf'"])
    assert d.action == "REJECT" and d.log


# the file-reading side and the explicit correction command
import csv as _csv
from collector import price_history as ph


@pytest.fixture
def feed(tmp_path, monkeypatch):
    for name, rel in [("ROOT", ""), ("PRICES_CSV", "docs/prices.csv"), ("HISTORY_CSV", "docs/price_history.csv"), ("SPARK_CSV", "docs/price_sparkline.csv"),
                      ("SESSIONS_CSV", "docs/price_sessions.csv"), ("FLAGS_CSV", "docs/price_flags.csv")]:
        monkeypatch.setattr(ph, name, tmp_path / rel if rel else tmp_path)
    (tmp_path / "docs").mkdir()
    return tmp_path


def write_prices(root, prices, stamp="2026-11-23 18:00 UTC", extra_rows=(), stamps=None):
    with (root / "docs" / "prices.csv").open("w", newline="") as fh:
        w = _csv.writer(fh); w.writerow(["ticker", "price", "updated_at"])
        for i, (t, v) in enumerate(prices.items()):
            w.writerow([t, v, (stamps[i] if stamps else stamp)])
        for r in extra_rows:
            w.writerow(r)


def test_reader_rejects_infinite_duplicate_and_inconsistent_rows(feed):
    write_prices(feed, market(), extra_rows=[["T000", "7.00", "2026-11-23 18:00 UTC"]])
    assert any("more than once" in x for x in ph._read_prices()[2])
    write_prices(feed, market(), extra_rows=[["BAD", "inf", "2026-11-23 18:00 UTC"]])
    assert any("non-finite" in x for x in ph._read_prices()[2])
    write_prices(feed, market(), extra_rows=[["BAD", "nan", "2026-11-23 18:00 UTC"]])
    assert any("non-finite" in x for x in ph._read_prices()[2])
    write_prices(feed, market(), stamps=["2026-11-23 18:00 UTC"] * 145 + ["2026-11-23 17:00 UTC"])
    assert any("different download times" in x for x in ph._read_prices()[2])
    write_prices(feed, market(), stamp="not a time")
    assert any("cannot be read" in x for x in ph._read_prices()[2])
    write_prices(feed, market())
    stamp, prices, problems = ph._read_prices()
    assert problems == [] and len(prices) == 146 and stamp == utc("2026-11-23 18:00")


def fill_history(feed, sessions):
    ph._write_history(sessions)


def test_correction_cannot_bypass_intraday_exclusion(feed):
    old = market(); fill_history(feed, {"2026-11-20": market(base=50), "2026-11-23": old})
    write_prices(feed, changed(old, 80), stamp="2026-11-24 10:30 UTC")    # 11:30 Lagos on Tuesday: intraday
    ph.main(["--correct", "2026-11-23", "--reason", "test"])
    assert ph._read_history()["2026-11-23"] == old


def test_correction_needs_a_reason_and_valid_data(feed):
    old = market(); fill_history(feed, {"2026-11-20": market(base=50), "2026-11-23": old})
    write_prices(feed, changed(old, 80), stamp="2026-11-23 18:00 UTC")
    ph.main(["--correct", "2026-11-23"])                                      # no reason
    assert ph._read_history()["2026-11-23"] == old
    write_prices(feed, {t: v for i, (t, v) in enumerate(changed(old, 80).items()) if i < 90}, stamp="2026-11-23 18:00 UTC")
    ph.main(["--correct", "2026-11-23", "--reason", "test"])                  # incomplete download
    assert ph._read_history()["2026-11-23"] == old


def test_valid_correction_replaces_keeps_the_original_and_logs_both_sides(feed):
    old = market(); fill_history(feed, {"2026-11-20": market(base=50), "2026-11-23": old})
    new = changed(old, 80)
    write_prices(feed, new, stamp="2026-11-23 18:00 UTC")
    ph.main(["--correct", "2026-11-23", "--reason", "source corrected the closes"])
    assert ph._read_history()["2026-11-23"] == new
    kept = list((feed / "audit" / "corrections").glob("2026-11-23-original-*.csv"))
    assert len(kept) == 1 and len(kept[0].read_text().splitlines()) == 147
    flag = ph.FLAGS_CSV.read_text()
    assert "CORRECTED" in flag and "source corrected the closes" in flag and "Original:" in flag and "Replacement:" in flag and "sha256" in flag


def test_full_run_files_a_session_and_repeats_are_harmless(feed):
    fill_history(feed, {"2026-11-20": market(base=50)})
    write_prices(feed, changed(market(base=50), 40), stamp="2026-11-24 01:30 UTC")    # overnight: Monday 23 Nov's close
    ph.main([]); first = (ph.HISTORY_CSV.read_text(), ph.SESSIONS_CSV.read_text())
    ph.main([]); assert (ph.HISTORY_CSV.read_text(), ph.SESSIONS_CSV.read_text()) == first
    assert "2026-11-23" in ph._read_history() and "2026-11-24" not in ph._read_history()


# --- calendar confidence -------------------------------------------------------------------

def test_calendar_keeps_which_holidays_are_confirmed():
    assert CAL.is_unconfirmed(date(2026, 5, 1)) and not CAL.is_unconfirmed(date(2026, 4, 3))
    assert not CAL.is_unconfirmed(date(2026, 10, 1))      # confirmed by the NGX weekly report for the week ended 2 Oct
    assert CAL.confirmed["2026-03-19"] is True


def test_assignment_that_relies_on_an_unconfirmed_holiday_says_so():
    a = assign_session(utc("2026-05-04 06:00"), CAL)          # Monday before the open: Thursday 30 Apr's close, skipping 1 May (unconfirmed)
    assert a.session == date(2026, 4, 30) and "2026-05-01" in a.uncertain
    assert assign_session(utc("2026-04-07 06:00"), CAL).uncertain == ""   # Good Friday / Easter Monday are confirmed
    assert assign_session(utc("2026-10-02 06:00"), CAL).uncertain == ""   # 1 Oct is confirmed
    d = decide(utc("2026-05-04 06:00"), market(base=100), {"2026-04-29": market(base=50)}, CAL)
    assert d.action == "RECORD" and "unconfirmed" in d.note


def test_prices_that_move_on_an_unconfirmed_holiday_are_held_for_a_calendar_check():
    hist = {"2026-04-30": market()}
    d = decide(utc("2026-05-01 16:00"), changed(hist["2026-04-30"], 60), hist, CAL)
    assert d.action == "REJECT" and d.log and "unconfirmed holiday" in d.reason
    # prices identical to the previous session are consistent with the closure
    assert decide(utc("2026-05-01 16:00"), dict(hist["2026-04-30"]), hist, CAL).action == "NOOP"


def test_prices_that_move_on_a_confirmed_holiday_are_not_attributed_to_the_previous_session():
    # 1 Oct 2026 (confirmed closure): four prices moved in the only download that day; they must not refine 30 Sep
    wed = market()
    hist = {"2026-09-30": wed}
    d = decide(utc("2026-10-01 16:19"), changed(wed, 4), hist, CAL, recorded_at={"2026-09-30": utc("2026-09-30 18:00")})
    assert d.action == "REJECT" and d.log and "confirmed market holiday" in d.reason


def test_calendar_covers_the_current_year_and_the_next_one_in_the_last_quarter():
    today = datetime.now(timezone.utc).date()
    assert str(today.year) in CAL.covers
    if today.month >= 10:
        assert str(today.year + 1) in CAL.covers, "add next year's holidays to data/ngx_calendar.json"


# --- final release checks ------------------------------------------------------------------

def test_correct_command_touches_only_the_session_it_names_even_for_a_new_session(feed):
    base = market(base=50)
    fill_history(feed, {"2026-11-20": base})
    write_prices(feed, changed(base, 40), stamp="2026-11-24 01:30 UTC")        # this download is Monday 23 Nov's close, which is not filed yet
    ph.main(["--correct", "2026-11-19", "--reason", "wrong date"])
    assert "2026-11-23" not in ph._read_history()                              # a RECORD of a different session is not allowed through --correct
    ph.main(["--correct", "2026-11-23", "--reason", "file the missing close"])
    assert "2026-11-23" in ph._read_history()


def test_coverage_cannot_erode_a_little_each_day():
    full = market()
    hist = {"2026-11-20": full}
    day = full
    for i, d in enumerate(["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26"]):
        day = {t: v for j, (t, v) in enumerate(changed(day, 30, 0.1 * (i + 1)).items()) if j < len(day) - 6}   # each day drops 6 more tickers (4%)
        d = decide(utc(f"{d} 16:00"), day, dict(hist), CAL)
        if d.action != "RECORD":
            assert "incomplete" in d.reason
            break
        hist[d.session.isoformat()] = day
    else:
        raise AssertionError("gradual shrinking was never stopped")
    assert len(day) >= 0.90 * 146 - 6


# --- trading hours depend on the date -----------------------------------------------------


def test_hours_change_on_27_april_2026_and_earlier_dates_keep_the_old_schedule():
    from collector.sessions import hours_on
    from datetime import time

    old, new = hours_on(date(2026, 4, 24)), hours_on(date(2026, 4, 27))
    assert (old.open, old.close, old.published) == (time(10, 0), time(14, 30), time(15, 0))
    assert (new.open, new.close, new.published) == (time(9, 0), time(16, 0), time(16, 30))
    assert hours_on(date(2025, 1, 6)) == old and hours_on(date(2026, 12, 15)) == new


def test_a_download_at_15_11_lagos_was_a_close_before_27_april_and_is_intraday_after():
    assert assign_session(utc("2026-04-24 14:11"), CAL).kind == "CLOSE"      # Friday 24 April, old hours: 15:11 is after the 15:00 buffer
    assert assign_session(utc("2026-04-27 14:11"), CAL).kind == "INTRADAY"   # Monday 27 April, new hours: market closes at 16:00
    assert assign_session(utc("2026-04-27 15:30"), CAL).kind == "CLOSE"
    assert assign_session(utc("2026-04-27 07:30"), CAL).session == date(2026, 4, 24)  # 08:30 Lagos Monday, before the 09:00 open


def test_the_real_15_dec_download_is_intraday():
    # the 13:51 UTC download of 15 December 2026 was taken at 14:51 Lagos, while the market was open
    a = assign_session(utc("2026-12-15 13:51"), CAL)
    assert (a.kind, a.session) == ("INTRADAY", date(2026, 12, 15))
    assert assign_session(utc("2026-12-15 06:31"), CAL).session == date(2026, 12, 14)


# --- early-morning downloads (06:45 and 08:37 WAT, Monday to Saturday) ---------------------------------------------

def _filed(session_iso, filed_utc, base=100.0):
    """A session already filed from an earlier download, plus the day before it."""
    return {session_iso: market(base=base)}, {session_iso: utc(filed_utc)}


def _refined(prices, k=8, by=0.3):
    out = dict(prices)
    for i in range(k):
        out[f"T{i:03d}"] = f"{float(out[f'T{i:03d}']) + by:.2f}"
    return out


@pytest.mark.parametrize("when,session", [
    ("2026-12-15 05:45", date(2026, 12, 14)),   # Tuesday 06:45 WAT -> Monday's close
    ("2026-12-15 07:37", date(2026, 12, 14)),   # Tuesday 08:37 WAT -> Monday's close
    ("2026-12-19 05:45", date(2026, 12, 18)),   # SATURDAY 06:45 WAT -> Friday's close
    ("2026-12-19 07:37", date(2026, 12, 18)),   # Saturday 08:37 WAT -> Friday's close
    ("2026-12-21 05:45", date(2026, 12, 18)),   # MONDAY 06:45 WAT -> still Friday's close (Monday has not opened)
    ("2026-12-21 07:37", date(2026, 12, 18)),   # Monday 08:37 WAT -> still Friday's close
])
def test_morning_downloads_belong_to_the_previous_trading_session(when, session):
    a = assign_session(utc(when), CAL)
    assert (a.kind, a.session) == ("CLOSE", session)


def test_overnight_correction_refines_the_previous_session():
    hist, rec = _filed("2026-12-14", "2026-12-14 17:40")
    d = decide(utc("2026-12-15 05:45"), _refined(hist["2026-12-14"]), hist, CAL, recorded_at=rec)
    assert d.action == "UPDATE" and d.session == date(2026, 12, 14)


def test_friday_correction_arriving_on_saturday_morning_is_filed_under_friday():
    hist, rec = _filed("2026-12-18", "2026-12-18 18:12")
    for t in ("2026-12-19 05:45", "2026-12-19 07:37"):
        d = decide(utc(t), _refined(hist["2026-12-18"]), hist, CAL, recorded_at=rec)
        assert d.action == "UPDATE" and d.session == date(2026, 12, 18), t


def test_friday_correction_arriving_early_monday_is_still_fridays():
    hist, rec = _filed("2026-12-18", "2026-12-18 18:12")
    d = decide(utc("2026-12-21 05:45"), _refined(hist["2026-12-18"]), hist, CAL, recorded_at=rec)
    assert d.action == "UPDATE" and d.session == date(2026, 12, 18)


def test_a_morning_run_that_github_delays_past_the_open_is_intraday_and_never_filed():
    hist, rec = _filed("2026-12-18", "2026-12-18 18:12")
    moved = _refined(hist["2026-12-18"], k=40, by=1.0)       # trading has started: prices differ from Friday's close
    for t in ("2026-12-21 08:00", "2026-12-21 08:40", "2026-12-21 12:30", "2026-12-21 15:20"):
        a = assign_session(utc(t), CAL)
        assert a.kind == "INTRADAY", t
        d = decide(utc(t), moved, hist, CAL, recorded_at=rec)
        assert d.action == "REJECT" and not d.log, t           # normal, quiet, nothing filed; prices.csv still updates for NairaSheets
    assert assign_session(utc("2026-12-21 07:59"), CAL).kind == "CLOSE"   # one minute before the 09:00 WAT open


def test_holiday_morning_does_not_attribute_a_move_to_the_previous_session():
    # Good Friday 2026-04-03 (confirmed closed): prices that differ from Thursday's close are not filed
    hist, rec = _filed("2026-04-02", "2026-04-02 15:30")
    d = decide(utc("2026-04-03 05:45"), _refined(hist["2026-04-02"]), hist, CAL, recorded_at=rec)
    assert d.action == "REJECT" and d.session == date(2026, 4, 2)
    # unchanged prices on the holiday morning are simply "already filed"
    assert decide(utc("2026-04-03 05:45"), dict(hist["2026-04-02"]), hist, CAL, recorded_at=rec).action == "NOOP"


def test_an_older_morning_download_cannot_replace_a_newer_filed_correction():
    hist, rec = _filed("2026-12-18", "2026-12-19 05:50")      # already refined by the 06:45 run
    d = decide(utc("2026-12-19 05:45"), _refined(hist["2026-12-18"], by=0.5), hist, CAL, recorded_at=rec)
    assert d.action == "CONFLICT"
