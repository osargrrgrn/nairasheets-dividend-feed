"""The relay, run on a pretend GitHub with a pretend clock: nothing leaves this computer. The steps are read from the real workflow file."""
import re, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from release.proposed.relay_guard import CAP, LEAST, decide

FILE = Path(__file__).parents[1] / "release/proposed/dividend-relay.yml"; T0 = datetime(2031, 1, 1, tzinfo=timezone.utc); iso = lambda t: t.isoformat().replace("+00:00", "Z")


def github(hours, timer, guarded=True, switch=lambda t: "on", limit=5000, cron=6):
    """Every run the relay causes within `hours`. `timer` in minutes: what the environment really makes a run wait. A run takes one minute."""
    steps = FILE.read_text(); starts_itself = "gh workflow run dividend-relay.yml" in steps; asks = "relay_guard.py" in steps; order = steps.find("python -u release/proposed/relay_guard.py") < steps.find("gh workflow run dividend-relay.yml")
    assert starts_itself and asks and order
    queue = [T0 + timedelta(hours=h) for h in range(0, hours, cron)]; runs, went = [], []; n = 0; busy = T0
    while queue and n < limit:
        queue.sort(); made = queue.pop(0); n += 1; now = max(made + timedelta(minutes=timer), busy) + timedelta(minutes=1); busy = now      # one at a time
        if now > T0 + timedelta(hours=hours): continue
        me = {"id": n, "created_at": iso(made), "updated_at": iso(now), "conclusion": None}
        ok = decide(switch(now), me, runs, now)[0] if guarded else True
        me["conclusion"] = "success" if ok else "failure"; runs.append(me)
        if ok: went.append(now); queue.append(now)
    return n, went


class Relay(unittest.TestCase):
    def test_the_flaw_without_the_guard(self): n, went = github(48, 0, guarded=False, limit=2000); self.assertGreaterEqual(len(went), 1990)
    def test_no_timer(self): n, went = github(48, 0); self.assertEqual(went, []); self.assertEqual(n, 8)        # only the eight planned starts of two days, each stopped at once
    def test_a_timer_that_is_too_short(self):
        for m in (1, 30, 120, 200): n, went = github(48, m); self.assertEqual((went, n), ([], 8), m)
    def test_the_right_timer(self):
        n, went = github(72, 240); gaps = [b - a for a, b in zip(went, went[1:])]; self.assertGreaterEqual(min(gaps), LEAST); self.assertLessEqual(max(gaps), timedelta(hours=8)); self.assertGreaterEqual(len(went), 12); self.assertLess(n, 60)
    def test_the_stop_button(self): _, went = github(72, 240, switch=lambda t: "on" if t < T0 + timedelta(hours=20) else "off"); self.assertTrue(went); self.assertLess(max(went), T0 + timedelta(hours=20))
    def test_off_unless_switched_on(self):
        for v in (None, "", "off", "yes"): self.assertEqual(github(48, 240, switch=lambda t: v)[1], [])
    def test_never_more_than_the_limit_in_a_day(self):
        past = [{"id": i, "created_at": iso(T0), "updated_at": iso(T0 + timedelta(hours=1 + i * 2)), "conclusion": "success"} for i in range(CAP)]; now = T0 + timedelta(hours=20)
        self.assertEqual(decide("on", {"id": 99, "created_at": iso(now - timedelta(hours=4))}, past, now), (False, "the limit for one day is reached"))
    def test_what_cannot_be_read_stops_it(self):
        for run, others in (({}, []), ({"id": 1, "created_at": "?"}, []), ({"id": 1, "created_at": iso(T0)}, [{}]), ({"id": 1, "created_at": iso(T0)}, None)): self.assertFalse(decide("on", run, others, T0 + timedelta(hours=9))[0])
    def test_it_is_only_proposed(self): self.assertFalse(list((Path(__file__).parents[1] / ".github/workflows").glob("*relay*")))


if __name__ == "__main__": unittest.main()
