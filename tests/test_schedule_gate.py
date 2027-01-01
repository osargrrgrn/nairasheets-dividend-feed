"""An attempt that skipped is never a collection. Invented runs."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from collector.schedule_gate import FRESH, LATE, decide, go, last_real, late, proof, real_end

NOW = datetime(2031, 5, 1, 12, tzinfo=timezone.utc)
ago = lambda h: (NOW - timedelta(hours=h)).isoformat().replace("+00:00", "Z")
job = lambda c, h=1, n="update": [dict(name="gate", conclusion="success", completed_at=ago(h)), dict(name=n, conclusion=c, completed_at=ago(h))]
def last(*runs, me=None, branch="main"): return last_real([dict(id=i, head_branch=branch) for i in range(len(runs))], lambda i: runs[i], me)


def test_skipped_attempts_never_move_the_time(): assert last(*[job("skipped", h) for h in (1, 2, 3, 4, 5)], job("success", 6)) == NOW - timedelta(hours=6)
def test_failed_cancelled_and_running_do_not_count(): assert last(job("failure", 1), job("cancelled", 1), [dict(name="update", conclusion=None, completed_at=None)], job("success", 9)) == NOW - timedelta(hours=9)
def test_a_run_does_not_see_itself(): assert last(job("success", 0), job("success", 5), me=0) == NOW - timedelta(hours=5)
def test_other_branches_do_not_count(): assert last(job("success", 1), branch="draft/x") is None
def test_the_check_job_is_not_a_collection(): assert real_end(job("success", 1, "check")) is None
def test_the_end_counts_and_not_the_start(): assert real_end(job("success", 2)) == NOW - timedelta(hours=2)
def test_four_hours(): assert [go(NOW - timedelta(hours=h), NOW) for h in (1, 3.99, 4, 9)] == [False, False, True, True]
def test_nothing_known_means_collect(): assert go(None, NOW)
def test_by_hand_always_collects(): assert go(NOW, NOW, force=True)
@pytest.mark.parametrize("age, is_late", [
    (timedelta(hours=12, minutes=1), False), (timedelta(hours=24), False),                  # the old limit, and a whole day: no warning
    (timedelta(hours=26) - timedelta(seconds=1), False), (timedelta(hours=26), False), (timedelta(hours=26) + timedelta(seconds=1), True), (timedelta(hours=40), True)])
def test_the_warning_starts_after_26_hours(age, is_late):
    assert LATE == timedelta(hours=26) and late(NOW - age, NOW) is is_late
    assert decide(late(NOW - age, NOW), None) == ("open" if is_late else "none")            # one issue is opened, only past the limit
    assert decide(late(NOW - age, NOW), {"number": 1}) == ("none" if is_late else "close")  # and an open one closes by itself
def test_no_collection_at_all_is_late(): assert late(None, NOW)
def test_the_warning_did_not_change_when_to_collect():
    assert FRESH == timedelta(hours=4) and 'cron: "43 */2 * * *"' in Path(".github/workflows/update-dividends.yml").read_text()
@pytest.mark.parametrize("where", ["collector/schedule_gate.py", ".github/workflows/watch-dividends.yml"])
def test_the_words_give_the_same_limit(where):
    t = Path(where).read_text(); assert "26 hours" in t and "12 hours" not in t and "twelve hours" not in t
def test_one_issue_only(): assert [decide(True, None), decide(True, {"number": 1}), decide(False, {"number": 1}), decide(False, None)] == ["open", "none", "close", "none"]
def test_a_day_of_dropped_starts():      # every second planned start is lost: still a collection at least every eight hours
    t, last_, ends = NOW, NOW - timedelta(hours=4), []
    for i in range(0, 48, 4):
        n = t + timedelta(hours=i)
        if go(last_, n): last_ = n + timedelta(minutes=25); ends.append(last_)
    assert max(b - a for a, b in zip(ends, ends[1:])) <= timedelta(hours=8)


GOOD = dict(_written=100, sharepoint_index=dict(files_seen=7000, pages=3, errors=[])); FEED = [["a", "b"], ["1", "2"]]
def test_proof(): assert proof(GOOD, 50, FEED) == ""
def test_nothing_new_is_still_a_real_collection(): assert proof({**GOOD, "total_new_pdfs": 0}, 50, FEED) == ""
def test_library_not_read(): assert all("library" in proof({**GOOD, "sharepoint_index": x}, 50, FEED) for x in ({}, dict(files_seen=0, pages=1, errors=[]), dict(files_seen=10, pages=1, errors=["timeout"])))
def test_record_of_an_earlier_run(): assert "no record" in proof(GOOD, 101, FEED)
def test_empty_or_broken_feed(): assert proof(GOOD, 50, FEED[:1]) and proof(GOOD, 50, FEED + [["1"]])


def test_the_workflow_keeps_its_protections():
    t = Path(".github/workflows/update-dividends.yml").read_text()
    assert "group: dividend-feed\n  cancel-in-progress: false" in t and "    needs: gate\n    if: needs.gate.outputs.go == 'true'" in t
    gate = t[t.index("  gate:"):t.index("  update:")]; assert "write" not in gate
    update = t[t.index("  update:"):t.index("  check:")]; assert update.index("git push origin HEAD:main") < update.index("schedule_gate proof")
    w = Path(".github/workflows/watch-dividends.yml").read_text(); assert "contents: read" in w and "contents: write" not in w
