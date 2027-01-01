"""An attempt that skipped is never a collection. Invented runs."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from collector.schedule_gate import decide, go, last_real, late, proof, real_end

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
def test_twelve_hours(): assert [late(x, NOW) for x in (NOW - timedelta(hours=11.9), NOW - timedelta(hours=12.1), None)] == [False, True, True]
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


class FakeHub:
    """GitHub, played: the runs, the open warning, and what is sent."""
    def __init__(self, ends, open_issue): self.ends, self.open, self.sent = ends, open_issue, []
    def runs(self): return [dict(id=i, head_branch="main") for i in range(len(self.ends))]
    def jobs(self, i): return job(*self.ends[i])
    def issue(self): return self.open
    def send(self, how, path, body): self.sent.append((how, path, body.get("state") or body.get("title") or body.get("body")))


def watch(monkeypatch, ends, open_issue):
    import collector.schedule_gate as g
    shift = datetime.now(timezone.utc) - NOW; hub = FakeHub(ends, open_issue); real = g.last_real
    monkeypatch.setattr(g, "Hub", lambda: hub); monkeypatch.setattr(g, "last_real", lambda *a: (lambda t: t and t + shift)(real(*a))); monkeypatch.setattr(sys, "argv", ["x", "watch"]); monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo"); g.main(); return hub.sent


def test_the_warning_closes_after_a_genuine_collection(monkeypatch):
    sent = watch(monkeypatch, [("success", 1)], {"number": 10}); assert [s[:2] for s in sent] == [("post", "/issues/10/comments"), ("patch", "/issues/10")] and sent[1][2] == "closed"
def test_skipped_and_failed_attempts_do_not_close_it(monkeypatch): assert watch(monkeypatch, [("skipped", 1), ("failure", 2), ("success", 14)], {"number": 10}) == []
def test_the_warning_opens_once(monkeypatch): assert len(watch(monkeypatch, [("success", 14)], None)) == 1


def test_the_relay_is_only_proposed_and_cannot_touch_the_feed():
    import yaml
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent; w = yaml.safe_load((root / "release/proposed/dividend-relay.yml").read_text()); j = w["jobs"]["next"]
    assert not (root / ".github/workflows/dividend-relay.yml").exists() and w["permissions"] == {"actions": "write", "contents": "read"} and j["environment"] == "dividend-timer" and [s["uses"] for s in j["steps"] if "uses" in s] == ["actions/checkout@v4"] and "relay_guard.py" in j["steps"][1]["run"] and "--force" not in str(j)
    run = j["steps"][2]["run"]; assert run.count("gh workflow run") == 2 and "update-dividends.yml --ref main -f automatic=true" in run
    u = (root / "release/proposed/update-dividends.yml").read_text(); now = (root / ".github/workflows/update-dividends.yml").read_text(); assert "!inputs.automatic && '--force'" in u
    strip = lambda x: x.replace(" && !inputs.automatic", ""); a, b = strip(u).splitlines(), now.splitlines(); assert [l for l in b if l not in a] == [] and len(a) - len(b) == 5      # nothing else differs from what runs today
