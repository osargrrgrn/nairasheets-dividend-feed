import hashlib
import json
import re
from pathlib import Path

from collector import price_manifest

ROOT = Path(__file__).resolve().parents[1]


def _docs(tmp_path, history="date,ticker,close\n2026-12-18,AAA,10.00\n2026-12-18,BBB,20.00\n"):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "price_history.csv").write_text(history, encoding="utf-8", newline="\n")
    (d / "price_sessions.csv").write_text(
        "session,status,downloaded_at_utc,basis,tickers,changed_vs_previous,note\n"
        "2026-12-17,INFERRED,2026-12-17 18:30,after the close on a trading day,2,1,\n"
        "2026-12-18,INFERRED,2026-12-18 18:12,after the close on a trading day,2,1,\n",
        encoding="utf-8", newline="\n")
    return d


def test_manifest_fingerprints_the_two_files_and_names_the_newest_session(tmp_path):
    d = _docs(tmp_path)
    m = price_manifest.build(d)
    assert m["session"] == "2026-12-18" and m["downloaded_at_utc"] == "2026-12-18 18:12"
    assert m["history_sha256"] == hashlib.sha256((d / "price_history.csv").read_bytes()).hexdigest()
    assert m["sessions_sha256"] == hashlib.sha256((d / "price_sessions.csv").read_bytes()).hexdigest()


def test_a_correction_that_keeps_dates_and_ticker_count_still_changes_the_manifest(tmp_path):
    d = _docs(tmp_path)
    before = price_manifest.build(d)
    (d / "price_history.csv").write_text("date,ticker,close\n2026-12-18,AAA,10.05\n2026-12-18,BBB,20.00\n", encoding="utf-8", newline="\n")
    after = price_manifest.build(d)
    assert after["session"] == before["session"] and after["history_sha256"] != before["history_sha256"]


def test_writing_is_repeat_safe_and_never_makes_an_empty_commit(tmp_path):
    d = _docs(tmp_path)
    assert price_manifest.write(d) is True      # first time: file created
    assert price_manifest.write(d) is False     # nothing changed: file untouched
    assert json.loads((d / "price_manifest.json").read_text())["schema"] == 1


# --- the schedule: NairaSheets keeps its intraday runs, and there are two fresh morning downloads ---------------------

WF = (ROOT / ".github" / "workflows" / "update-prices.yml").read_text(encoding="utf-8")


def test_intraday_collection_for_nairasheets_is_unchanged():
    assert 'cron: "11,41 9-20 * * 1-5"' in WF          # every half hour from 10:11 to 21:41 WAT, Monday to Friday


def test_two_morning_downloads_monday_to_saturday_before_the_open():
    assert 'cron: "45 5 * * 1-6"' in WF and 'cron: "37 7 * * 1-6"' in WF
    # 05:45 UTC = 06:45 WAT; 07:37 UTC = 08:37 WAT: both before the 09:00 WAT open
    for h, m in ((5, 45), (7, 37)):
        assert (h + 1) * 60 + m < 9 * 60


def test_the_manifest_is_committed_with_the_files_it_describes():
    for name in ("update-prices.yml", "price-history.yml"):
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert "collector.price_manifest" in text and "docs/price_manifest.json" in text
        assert re.search(r"REBUILD='[^']*collector\.price_manifest", text)   # a rebuild after a lost race regenerates it too
