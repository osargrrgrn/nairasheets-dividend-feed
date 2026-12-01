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
    assert assign_session(utc("2026-11-30 13:53"), CAL).kind == "INTRADAY"  # 14:53 Lagos, before 15:00


def test_download_after_close_is_that_days_session():
    a = assign_session(utc("2026-11-30 14:11"), CAL)  # 15:11 Lagos
    assert (a.kind, a.session) == ("CLOSE", date(2026, 11, 30))
    assert assign_session(utc("2026-11-30 22:25"), CAL).session == date(2026, 11, 30)


def test_weekend_download_is_fridays_close():
    assert assign_session(utc("2026-11-28 01:55"), CAL).session == date(2026, 11, 27)
    assert assign_session(utc("2026-11-29 12:00"), CAL).session == date(2026, 11, 27)
    assert assign_session(utc("2026-11-30 07:00"), CAL).session == date(2026, 11, 27)  # Monday before 10:00 Lagos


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
    assert assign_session(utc("2027-02-01 15:00"), CAL).calendar_gap is True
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
    d = decide(utc("2026-11-27 15:00"), today, prev, CAL)
    assert d.action == "RECORD"
    assert unchanged_ratio(today, prev["2026-11-26"])[0] > 0.9


def test_identical_prices_on_a_trading_day_are_flagged_as_stale_source_data():
    prev = {"2026-11-26": market()}
    d = decide(utc("2026-11-27 15:00"), dict(prev["2026-11-26"]), prev, CAL)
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
    assert decide(utc("2026-11-30 15:00"), {"A": "1.00"}, {}, CAL).action == "REJECT"


def test_source_session_if_available_must_agree():
    ok = decide(utc("2026-11-30 15:00"), market(), {}, CAL, source_session=date(2026, 11, 30))
    assert ok.action == "RECORD" and ok.status == "VERIFIED"
    bad = decide(utc("2026-11-30 15:00"), market(), {}, CAL, source_session=date(2026, 11, 27))
    assert bad.action == "REJECT"
