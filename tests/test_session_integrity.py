"""Pass 3.7A: a close is never filed on download time alone. Regression tests for the 23-24 Dec 2026 delayed-publication incident."""
import csv
from datetime import date, datetime, timezone

import pytest

from collector import price_history as ph
from collector import price_manifest, session_correction as sc, session_guard as sg
from collector.sessions import Calendar

CAL = Calendar.load()


def utc(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)


def market(base, moves=None, n=146):
    p = {f"T{i:03d}": f"{base + i:.2f}" for i in range(n)}
    for k, v in (moves or {}).items():
        p[f"T{k:03d}"] = f"{float(p[f'T{k:03d}']) + v:.2f}"
    return p


# 22 Dec close, 23 Dec close (62 tickers moved), and the 24 Dec close never seen
D22 = market(100)
D23 = market(100, {i: 1.0 for i in range(0, 60)})
HIST = {"2026-12-21": market(99), "2026-12-22": D22}


# --- the incident ----------------------------------------------------------------------------------------------------

def test_lagging_source_frozen_on_prior_close_is_quarantined_not_filed():
    """24 Dec 12:48 UTC (13:48 Lagos, mid-session) the page already shows the 23 Dec close; 16:24 UTC it is unchanged. It cannot be the 24 Dec close."""
    first_seen = utc("2026-12-24 12:48")
    d = ph.decide(utc("2026-12-24 16:24"), D23, HIST, CAL, first_seen_at=first_seen)
    assert d.action == "QUARANTINE"
    assert d.session == date(2026, 12, 24)
    assert d.status == "UNRESOLVED"
    assert "13:48" in d.reason and "cannot be its close" in d.reason


def test_without_the_guard_the_old_rule_filed_it_as_24_dec():
    """What happened: with no memory of earlier sightings the same download is recorded under the download date."""
    d = ph.decide(utc("2026-12-24 16:24"), D23, HIST, CAL)
    assert (d.action, d.session) == ("RECORD", date(2026, 12, 24))


def test_genuine_close_first_seen_after_the_close_is_still_filed():
    d = ph.decide(utc("2026-12-24 16:24"), D23, HIST, CAL, first_seen_at=utc("2026-12-24 15:45"))  # 16:45 Lagos
    assert d.action == "RECORD" and d.status == "INFERRED"


def test_snapshot_taken_just_before_the_close_does_not_block_the_real_close():
    """A quiet last hour can leave the final snapshot equal to the close. Only prices seen more than 90 minutes before the close are refused."""
    d = ph.decide(utc("2026-12-24 15:40"), D23, HIST, CAL, first_seen_at=utc("2026-12-24 14:10"))  # 15:10 Lagos, 50 min before the close
    assert d.action == "RECORD"


def test_a_source_that_confirms_the_session_overrides_the_timing_rule():
    d = ph.decide(utc("2026-12-24 16:24"), D23, HIST, CAL, source_session=date(2026, 12, 24), first_seen_at=utc("2026-12-24 12:48"))
    assert d.action == "RECORD" and d.status == "VERIFIED"


def test_source_frozen_all_day_on_the_previous_close_is_still_rejected_as_stale():
    d = ph.decide(utc("2026-12-23 16:30"), D22, HIST, CAL, first_seen_at=utc("2026-12-22 16:39"))
    assert d.action == "REJECT" and "stale" in d.reason


def test_existing_sessions_are_not_touched_by_the_guard():
    d = ph.decide(utc("2026-12-22 16:39"), D22, {"2026-12-21": market(99)}, CAL, first_seen_at=utc("2026-12-22 16:39"))
    assert d.action == "RECORD"


def test_every_filed_session_keeps_the_download_time_basis_labelled_inferred():
    d = ph.decide(utc("2026-12-22 16:39"), D22, {"2026-12-21": market(99)}, CAL)
    assert d.status == "INFERRED"


# --- sightings memory ------------------------------------------------------------------------------------------------

def test_sightings_remember_first_seen_and_ignore_repeats(tmp_path):
    s = []
    s = sg.record(s, D23, utc("2026-12-24 12:48"))
    s = sg.record(s, D23, utc("2026-12-24 21:28"))
    assert len(s) == 1 and s[0]["first_seen"] == utc("2026-12-24 12:48") and s[0]["last_seen"] == utc("2026-12-24 21:28")
    assert sg.earliest_sighting(s, D23) == utc("2026-12-24 12:48")
    assert sg.published_before_close(s, D23, date(2026, 12, 24)) == utc("2026-12-24 12:48")
    assert sg.published_before_close(s, D23, date(2026, 12, 23)) is None   # seen after the 23 Dec cutoff: fine for 23 Dec


def test_near_identical_prices_count_as_the_same_download():
    s = sg.record([], D23, utc("2026-12-24 12:48"))
    nearly = dict(D23); nearly["T000"] = "999.00"      # one ticker of 146 differs (0.68%): below SAME_SHARE, so different
    assert sg.earliest_sighting(s, nearly) is None
    many = market(100, {i: 1.0 for i in range(0, 60)}, n=300)
    s2 = sg.record([], many, utc("2026-12-24 12:48"))
    one = dict(many); one["T000"] = "999.00"            # 1 of 300 (0.33%): the same page, one price refined
    assert sg.earliest_sighting(s2, one) == utc("2026-12-24 12:48")


def test_sightings_round_trip_and_stay_small(tmp_path):
    f = tmp_path / "s.json"
    s = []
    for i in range(30):
        s = sg.record(s, market(100 + i), utc("2026-12-24 08:00") .replace(minute=i))
    sg.save(s, f)
    back = sg.load(f)
    assert len(back) == 30
    assert sum(1 for x in back if x["prices"]) == sg.KEEP_PRICES
    assert sg.fingerprint(market(110)) in {x["fp"] for x in back}


def test_unreadable_sightings_file_means_no_memory_not_a_crash(tmp_path):
    f = tmp_path / "s.json"; f.write_text("{not json")
    assert sg.load(f) == []


# --- corroboration and safe correction -------------------------------------------------------------------------------

CHECKS = ([{"session": "2026-12-23", "kind": "BREADTH", "ticker": "", "value": "60/0", "source": "t"}] +
          [{"session": "2026-12-23", "kind": "MOVE", "ticker": f"T{i:03d}", "value": f"{(float(D23[f'T{i:03d}']) / float(D22[f'T{i:03d}']) - 1) * 100:.2f}", "source": "t"} for i in range(0, 6)])


def test_corroboration_passes_when_breadth_and_named_prices_match():
    c = sc.corroborate("2026-12-23", D23, D22, CHECKS)
    assert c["ok"] and c["anchors"] == 6 and c["matched"] == 6


def test_corroboration_fails_on_a_wrong_named_price():
    bad = [dict(x) for x in CHECKS]; bad[1]["value"] = "7.00"
    c = sc.corroborate("2026-12-23", D23, D22, bad)
    assert not c["ok"] and c["mismatches"]


def test_corroboration_needs_enough_evidence():
    c = sc.corroborate("2026-12-23", D23, D22, CHECKS[:3])
    assert not c["ok"] and any("named prices on file" in n for n in c["notes"])


def test_the_lagging_download_fails_corroboration_as_the_24_dec_close():
    checks = [{"session": "2026-12-24", "kind": "BREADTH", "ticker": "", "value": "36/8", "source": "t"}] + \
             [{"session": "2026-12-24", "kind": "CLOSE", "ticker": f"T{i:03d}", "value": "5.00", "source": "t"} for i in range(0, 6)]
    assert not sc.corroborate("2026-12-24", D23, D22, checks)["ok"]


@pytest.fixture
def archive(tmp_path, monkeypatch):
    docs = tmp_path / "docs"; docs.mkdir()
    monkeypatch.setattr(ph, "HISTORY_CSV", docs / "price_history.csv")
    monkeypatch.setattr(ph, "SPARK_CSV", docs / "price_sparkline.csv")
    monkeypatch.setattr(ph, "SESSIONS_CSV", docs / "price_sessions.csv")
    monkeypatch.setattr(ph, "FLAGS_CSV", docs / "price_flags.csv")
    monkeypatch.setattr(sc, "ROOT", tmp_path)
    monkeypatch.setattr(sc, "PROPOSED", tmp_path / "audit" / "proposed")
    ph._write_history({"2026-12-21": market(99), "2026-12-22": D22, "2026-12-24": D23})
    ph._write_sessions({"2026-12-22": {"session": "2026-12-22", "status": "INFERRED", "downloaded_at_utc": "2026-12-22 16:39", "basis": "x", "tickers": 146, "changed_vs_previous": 57, "note": ""},
                        "2026-12-24": {"session": "2026-12-24", "status": "INFERRED", "downloaded_at_utc": "2026-12-24 16:24", "basis": "x", "tickers": 146, "changed_vs_previous": 48, "note": ""}})
    return tmp_path


def _write_checks(path, rows):
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["session", "kind", "ticker", "value", "source"]); w.writeheader(); w.writerows(rows)


def test_relabel_dry_run_changes_no_data(archive, monkeypatch):
    f = archive / "checks.csv"; _write_checks(f, CHECKS); monkeypatch.setattr(sc, "CHECKS_CSV", f)
    before = ph.HISTORY_CSV.read_bytes(), ph.SESSIONS_CSV.read_bytes()
    assert sc.relabel("2026-12-24", "2026-12-23", "lag", apply=False) == 0
    assert (ph.HISTORY_CSV.read_bytes(), ph.SESSIONS_CSV.read_bytes()) == before
    assert (archive / "audit" / "proposed" / "2026-12-24-to-2026-12-23.md").exists()


def test_relabel_apply_moves_the_session_keeps_the_original_and_marks_it_delayed(archive, monkeypatch):
    f = archive / "checks.csv"; _write_checks(f, CHECKS); monkeypatch.setattr(sc, "CHECKS_CSV", f)
    assert sc.relabel("2026-12-24", "2026-12-23", "lag", apply=True) == 0
    h, s = ph._read_history(), ph._read_sessions()
    assert "2026-12-24" not in h and h["2026-12-23"] == D23
    assert s["2026-12-23"]["status"] == "DELAYED" and "2026-12-24" not in s
    assert list((archive / "audit" / "corrections").glob("2026-12-24-relabelled-to-2026-12-23-*.csv"))
    assert (archive / "docs" / "price_manifest.json").exists()
    assert "PLACED" in ph.FLAGS_CSV.read_text()


def test_relabel_refuses_without_corroboration(archive, monkeypatch):
    f = archive / "checks.csv"; _write_checks(f, []); monkeypatch.setattr(sc, "CHECKS_CSV", f)
    before = ph.HISTORY_CSV.read_bytes()
    assert sc.relabel("2026-12-24", "2026-12-23", "lag", apply=True) == 1
    assert ph.HISTORY_CSV.read_bytes() == before


def test_relabel_never_overwrites_a_filed_session(archive, monkeypatch):
    f = archive / "checks.csv"; _write_checks(f, CHECKS); monkeypatch.setattr(sc, "CHECKS_CSV", f)
    assert sc.relabel("2026-12-24", "2026-12-22", "oops", apply=True) == 1
    assert ph._read_history()["2026-12-22"] == D22


def test_relabel_refuses_a_non_trading_day(archive, monkeypatch):
    f = archive / "checks.csv"; _write_checks(f, CHECKS); monkeypatch.setattr(sc, "CHECKS_CSV", f)
    assert sc.relabel("2026-12-24", "2026-12-26", "weekend", apply=True) == 1


def test_quarantine_holds_a_copy_and_changes_nothing_else(archive, monkeypatch):
    monkeypatch.setattr(ph, "QUARANTINE_CSV", archive / "docs" / "price_quarantine.csv")
    monkeypatch.setattr(ph, "QUARANTINE_DIR", archive / "docs" / "quarantine")
    before = ph.HISTORY_CSV.read_bytes()
    d = ph.Decision("QUARANTINE", date(2026, 12, 24), "UNRESOLVED", "early")
    q1 = ph._hold(D23, utc("2026-12-24 16:24"), d); q2 = ph._hold(D23, utc("2026-12-24 21:28"), d)
    assert q1 == q2 and (archive / "docs" / "quarantine" / f"{q1}.csv").exists()
    rows = ph._read_quarantine()
    assert len(rows) == 1 and rows[q1]["state"] == "OPEN" and rows[q1]["first_held_utc"] == "2026-12-24 16:24" and rows[q1]["last_held_utc"] == "2026-12-24 21:28"
    assert ph.HISTORY_CSV.read_bytes() == before


def test_workflows_commit_the_new_files():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for wf in ("update-prices.yml", "price-history.yml"):
        text = (root / ".github" / "workflows" / wf).read_text()
        assert "docs/price_quarantine.csv" in text and "docs/quarantine" in text and "data/price_sightings.json" in text


# --- atomic correction: the wrongly filed session moves AND the true close is filed -----------------------------------

D24 = market(100, {i: 3.0 for i in range(0, 40)})   # the true 24 Dec: 40 stocks up on the 23 Dec close, 20 down
CHECKS_PAIR = CHECKS + ([{"session": "2026-12-24", "kind": "BREADTH", "ticker": "", "value": "40/20", "source": "t"}] +
                        [{"session": "2026-12-24", "kind": "CLOSE", "ticker": f"T{i:03d}", "value": D24[f"T{i:03d}"], "source": "t"} for i in range(0, 6)])


def _pair_setup(archive, monkeypatch, checks=CHECKS_PAIR, prices=D24):
    f = archive / "checks.csv"; _write_checks(f, checks); monkeypatch.setattr(sc, "CHECKS_CSV", f)
    raw = archive / "raw.csv"
    with raw.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["ticker", "company", "price", "updated_at"])
        for t, p in prices.items():
            w.writerow([t, "", p, "2026-12-25 12:37 UTC"])
    return raw


def test_pair_correction_dry_run_changes_nothing(archive, monkeypatch):
    raw = _pair_setup(archive, monkeypatch)
    before = ph.HISTORY_CSV.read_bytes(), ph.SESSIONS_CSV.read_bytes()
    assert sc.correct_pair("2026-12-24", "2026-12-23", str(raw), "2026-12-25 12:37", "lag", apply=False) == 0
    assert (ph.HISTORY_CSV.read_bytes(), ph.SESSIONS_CSV.read_bytes()) == before


def test_pair_correction_moves_and_records_in_one_step(archive, monkeypatch):
    raw = _pair_setup(archive, monkeypatch)
    assert sc.correct_pair("2026-12-24", "2026-12-23", str(raw), "2026-12-25 12:37", "lag", apply=True) == 0
    h, s = ph._read_history(), ph._read_sessions()
    assert h["2026-12-23"] == D23 and {t: float(p) for t, p in h["2026-12-24"].items()} == {t: float(p) for t, p in D24.items()}
    assert s["2026-12-23"]["status"] == "DELAYED" and s["2026-12-24"]["status"] == "CORRECTED" and s["2026-12-24"]["downloaded_at_utc"] == "2026-12-25 12:37"
    assert list((archive / "audit" / "corrections").glob("2026-12-24-relabelled-to-2026-12-23-*.csv"))
    assert (archive / "docs" / "price_manifest.json").exists()


def test_pair_correction_refuses_if_the_new_prices_fail_corroboration(archive, monkeypatch):
    bad = [dict(x) for x in CHECKS_PAIR]; bad[-1]["value"] = "1.00"
    raw = _pair_setup(archive, monkeypatch, checks=bad)
    before = ph.HISTORY_CSV.read_bytes()
    assert sc.correct_pair("2026-12-24", "2026-12-23", str(raw), "2026-12-25 12:37", "lag", apply=True) == 1
    assert ph.HISTORY_CSV.read_bytes() == before


def test_pair_correction_refuses_identical_prices_and_missing_tickers(archive, monkeypatch):
    raw = _pair_setup(archive, monkeypatch, prices=D23)
    assert sc.correct_pair("2026-12-24", "2026-12-23", str(raw), "x", "lag", apply=True) == 1
    short = {k: v for k, v in list(D24.items())[:-1]}
    raw = _pair_setup(archive, monkeypatch, prices=short)
    assert sc.correct_pair("2026-12-24", "2026-12-23", str(raw), "x", "lag", apply=True) == 1


# --- a lagging source: prices first seen AFTER the close, the day after a lagging day ---------------------------------

def _lag_world():
    hist = {"2026-12-21": market(99), "2026-12-22": D22}                       # 23 Dec was never filed
    s = []
    s = sg.record(s, D22, utc("2026-12-22 16:39"))
    s = sg.record(s, D22, utc("2026-12-23 21:31"))                              # still the 22 Dec close, long after 23 Dec closed
    return hist, s


def test_lag_evidence_is_found_when_the_page_was_a_session_behind_after_the_close():
    hist, s = _lag_world()
    assert "never filed" in sg.lagged_previous_session(s, hist, date(2026, 12, 24), CAL)


def test_no_lag_evidence_when_the_previous_day_was_filed_or_the_page_was_current():
    hist, s = _lag_world()
    hist2 = dict(hist); hist2["2026-12-23"] = D23
    assert sg.lagged_previous_session(s, hist2, date(2026, 12, 24), CAL) is None
    s2 = sg.record([], D22, utc("2026-12-23 12:00"))                           # only seen before the close
    assert sg.lagged_previous_session(s2, hist, date(2026, 12, 24), CAL) is None


def test_a_set_first_seen_after_the_close_is_quarantined_after_a_lagging_day():
    hist, s = _lag_world()
    ev = sg.lagged_previous_session(s, hist, date(2026, 12, 24), CAL)
    d = ph.decide(utc("2026-12-24 17:30"), D23, hist, CAL, first_seen_at=utc("2026-12-24 17:30"), lag_evidence=ev)
    assert d.action == "QUARANTINE" and d.status == "UNRESOLVED" and "lags" in d.reason


def test_the_same_download_is_filed_normally_when_there_is_no_lag_evidence():
    hist, _ = _lag_world(); hist["2026-12-23"] = D23
    d = ph.decide(utc("2026-12-24 17:30"), market(100, {i: 3.0 for i in range(0, 40)}), hist, CAL, first_seen_at=utc("2026-12-24 17:30"), lag_evidence=None)
    assert d.action == "RECORD"


def test_a_source_dated_session_skips_the_lag_rule():
    hist, s = _lag_world()
    ev = sg.lagged_previous_session(s, hist, date(2026, 12, 24), CAL)
    d = ph.decide(utc("2026-12-24 17:30"), D23, hist, CAL, source_session=date(2026, 12, 24), first_seen_at=utc("2026-12-24 17:30"), lag_evidence=ev)
    assert d.action != "QUARANTINE"


def test_every_status_has_a_confidence_level():
    for st in ("VERIFIED", "CORRECTED", "DELAYED", "RECOVERED", "INFERRED", "UNRESOLVED"):
        assert not sg.confidence(st).startswith("UNKNOWN")


# --- spreadsheet consumers -------------------------------------------------------------------------------------------

def test_status_file_says_the_latest_download_was_not_filed_and_names_the_last_validated_session(archive, monkeypatch):
    monkeypatch.setattr(ph, "STATUS_CSV", archive / "docs" / "price_status.csv")
    ph._write_status(utc("2026-12-24 16:24"), "QUARANTINED", "held")
    row = list(csv.DictReader((archive / "docs" / "price_status.csv").open()))[0]
    assert list(row) == ph.STATUS_COLUMNS
    assert row["latest_download_result"] == "QUARANTINED" and row["last_validated_session"] == "2026-12-24" and row["last_validated_status"] == "INFERRED"
    assert row["last_validated_confidence"].startswith("MEDIUM")


def test_every_filed_session_has_prices_and_every_price_date_is_a_filed_session():
    """Spreadsheet consumers read dates from price_history.csv: each must be a session the checks accepted (sessions file), and the other way round."""
    import pathlib
    docs = pathlib.Path(ph.__file__).resolve().parents[1] / "docs"
    sessions = {r["session"] for r in csv.DictReader((docs / "price_sessions.csv").open(encoding="utf-8-sig"))}
    dates = {r["date"] for r in csv.DictReader((docs / "price_history.csv").open(encoding="utf-8-sig"))}
    assert dates == sessions


def test_official_calendar_end_of_december_2026():
    """25 and 28 Dec 2026 are confirmed closed against the official NGX holidays page; 29 Dec is the next session."""
    from datetime import date
    from collector.sessions import Calendar
    cal = Calendar.load()
    for d in (date(2026, 12, 25), date(2026, 12, 28)):
        assert not cal.is_trading_day(d) and not cal.is_unconfirmed(d)
    assert not cal.is_trading_day(date(2026, 12, 26)) and not cal.is_trading_day(date(2026, 12, 27))
    assert cal.next_trading_day(date(2026, 12, 24)) == date(2026, 12, 29)
    assert cal.previous_trading_day(date(2026, 12, 29)) == date(2026, 12, 24)
    import json
    from pathlib import Path
    src = {r["date"]: r["source"] for r in json.loads(Path("data/ngx_calendar.json").read_text())["closed"]}
    assert "ngxgroup.com/exchange/trade/becoming-an-investor/trading-holidays" in src["2026-12-25"] and "ngxgroup.com" in src["2026-12-28"]


# --- forward correction of one session that apps may already have accepted ----------------------------------------------

def _forward_setup(archive, monkeypatch, change=None, name="fixed.csv", first=True):
    if first:
        raw = _pair_setup(archive, monkeypatch)
        assert sc.correct_pair("2026-12-24", "2026-12-23", str(raw), "2026-12-25 12:37", "lag", apply=True) == 0
    fixed = dict(D24); fixed.update(change if change is not None else {"T030": f"{float(D24['T030']) + 0.2:.2f}"})
    f2 = archive / name
    with f2.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["ticker", "company", "price", "updated_at"])
        for t, p in fixed.items():
            w.writerow([t, "", p, "2025-12-25 15:00 UTC"])
    return f2


def test_forward_correction_needs_a_later_download_time_and_changes_one_session(archive, monkeypatch):
    f2 = _forward_setup(archive, monkeypatch)
    before_23 = ph._read_history()["2026-12-23"]
    assert sc.correct_session("2026-12-24", str(f2), "2026-12-25 15:00", "one price was mistyped at the source", apply=True) == 0
    h, s = ph._read_history(), ph._read_sessions()
    assert float(h["2026-12-24"]["T030"]) == pytest.approx(float(D24["T030"]) + 0.2)
    assert h["2026-12-23"] == before_23                                   # nothing else moves
    assert s["2026-12-24"]["status"] == "CORRECTED" and s["2026-12-24"]["downloaded_at_utc"] == "2026-12-25 15:00"
    assert list((archive / "audit" / "corrections").glob("2026-12-24-replaced-*.csv"))          # the replaced filing is kept
    assert (archive / "docs" / "price_manifest.json").exists()


def test_forward_correction_refuses_an_older_or_equal_time_so_apps_never_see_a_rollback(archive, monkeypatch):
    f2 = _forward_setup(archive, monkeypatch)
    before = ph.HISTORY_CSV.read_bytes(), ph.SESSIONS_CSV.read_bytes()
    for t in ("2026-12-25 12:37", "2026-12-25 12:00", "2026-12-24 21:00"):
        assert sc.correct_session("2026-12-24", str(f2), t, "x", apply=True) == 1
    assert (ph.HISTORY_CSV.read_bytes(), ph.SESSIONS_CSV.read_bytes()) == before


def test_forward_correction_refuses_a_time_that_is_not_that_sessions_close(archive, monkeypatch):
    f2 = _forward_setup(archive, monkeypatch)
    assert sc.correct_session("2026-12-24", str(f2), "2026-12-24 12:00", "x", apply=True) == 1      # intraday of the session
    assert sc.correct_session("2026-12-24", str(f2), "2026-12-29 20:00", "x", apply=True) == 1      # the close of the next session


def test_forward_correction_needs_corroboration_identical_prices_and_the_same_tickers(archive, monkeypatch):
    f2 = _forward_setup(archive, monkeypatch, change={"T000": 99.0})                                  # contradicts an independent figure
    assert sc.correct_session("2026-12-24", str(f2), "2026-12-25 15:00", "x", apply=True) == 1
    f3 = _forward_setup(archive, monkeypatch, change={}, name="same.csv", first=False)
    assert sc.correct_session("2026-12-24", str(f3), "2026-12-25 15:00", "x", apply=True) == 1      # identical: nothing to correct
    assert sc.correct_session("2026-12-31", str(f3), "2026-12-25 15:00", "x", apply=True) == 2      # not a filed session


def test_forward_correction_dry_run_changes_nothing(archive, monkeypatch):
    f2 = _forward_setup(archive, monkeypatch)
    before = ph.HISTORY_CSV.read_bytes(), ph.SESSIONS_CSV.read_bytes()
    assert sc.correct_session("2026-12-24", str(f2), "2026-12-25 15:00", "x", apply=False) == 0
    assert (ph.HISTORY_CSV.read_bytes(), ph.SESSIONS_CSV.read_bytes()) == before
