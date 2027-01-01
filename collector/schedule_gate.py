"""When to collect, and when to raise the alarm. Attempts are planned every two hours, because GitHub drops many planned starts; most attempts that do start find a fresh collection and stop.

    python -m collector.schedule_gate gate [--force]     prints and hands on  go=true / go=false
    python -m collector.schedule_gate proof              fails unless this run really read NGX's library and left a whole feed
    python -m collector.schedule_gate watch [--dry-run]  opens one issue when no real collection finished for 12 hours, closes it after the next one

A REAL collection is a finished `update` job on main that ended well, and that job ends well only after `proof`. An attempt that stopped early has that job marked "skipped": it is green, and it never counts.
Nothing is written to the repository here: the time of the last collection is read from GitHub's own record of the jobs, so no attempt can move it."""
import csv
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

FRESH, LATE, LABEL, FILE = timedelta(hours=4), timedelta(hours=12), "collection-late", "update-dividends.yml"
at = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))


def real_end(jobs):
    """When this run's collection finished, or None when it collected nothing."""
    done = [at(j["completed_at"]) for j in jobs if j.get("name") == "update" and j.get("conclusion") == "success" and j.get("completed_at")]
    return max(done) if done else None


def last_real(runs, jobs_of, me=None):
    """The newest real collection on main. Newest runs first; a run that was only skipped is passed over, however many there are."""
    for r in runs:
        if str(r["id"]) == str(me) or r.get("head_branch") != "main": continue
        end = real_end(jobs_of(r["id"]))
        if end: return end
    return None


def go(last, now, force=False): return force or last is None or now - last >= FRESH
def late(last, now): return last is None or now - last > LATE


def proof(debug, started, feed):
    """Why this run is not a real collection, or ""."""
    s = debug.get("sharepoint_index") or {}
    if debug.get("_written", 0) < started: return "the collector left no record of this run"
    if s.get("errors") or not s.get("files_seen") or not s.get("pages"): return "NGX's document library was not read"
    if len(feed) < 2: return "the feed is empty"
    if any(len(r) != len(feed[0]) for r in feed): return "the feed has broken lines"
    return ""


def decide(is_late, issue): return "open" if is_late and not issue else "close" if issue and not is_late else "none"


class Hub:
    def __init__(self):
        import requests
        self.r = requests; self.api = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}"; self.h = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {os.environ['GH_TOKEN']}"}
    def get(self, path, **q):
        for i in range(3):
            a = self.r.get(self.api + path, params=q, headers=self.h, timeout=30)
            if a.status_code < 500: break
            time.sleep(5 * (i + 1))
        a.raise_for_status(); return a.json()
    def runs(self): return sorted((r for n in (1, 2) for r in self.get(f"/actions/workflows/{FILE}/runs", per_page=50, page=n, branch="main")["workflow_runs"]), key=lambda r: r["created_at"], reverse=True)
    def jobs(self, i): return self.get(f"/actions/runs/{i}/jobs", per_page=30)["jobs"]
    def issue(self): return next((i for i in self.get("/issues", labels=LABEL, state="open") if "pull_request" not in i), None)
    def send(self, how, path, body): getattr(self.r, how)(self.api + path, json=body, headers=self.h, timeout=30).raise_for_status()


def main():
    what, now = sys.argv[1], datetime.now(timezone.utc); show = lambda t: t.strftime("%d %b %Y %H:%M UTC") if t else "none found"
    if what == "proof":
        f = Path("discovery_debug.json"); d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}; d["_written"] = f.stat().st_mtime if f.exists() else 0
        why = proof(d, float(os.environ.get("COLLECTION_STARTED") or 0), list(csv.reader(open("docs/dividends.csv", encoding="utf-8-sig")))); print("NOT A REAL COLLECTION: " + why if why else f"REAL COLLECTION: {d['sharepoint_index']['files_seen']} files seen in NGX's library"); sys.exit(1 if why else 0)
    hub = Hub(); last = None
    try: last = last_real(hub.runs(), hub.jobs, os.environ.get("GITHUB_RUN_ID"))
    except Exception as e:      # not knowing is no reason to leave the feed without a collection, nor to send an alarm
        print("GitHub's record could not be read:", repr(e))
        if what == "watch": return
    if what == "gate":
        g = go(last, now, "--force" in sys.argv); print(f"Last real collection: {show(last)}. {'Collecting now.' if g else 'Less than four hours ago, so this attempt stops here. It does not count as a collection.'}")
        for k, text in (("GITHUB_OUTPUT", f"go={'true' if g else 'false'}\n"), ("GITHUB_STEP_SUMMARY", f"### {'Collecting' if g else 'Skipped: nothing was collected'}\n\nLast real collection: {show(last)}\n")):
            if os.environ.get(k): open(os.environ[k], "a").write(text)
        return
    issue = hub.issue(); act = decide(late(last, now), issue); print(f"WATCH | last real collection {show(last)} | {act}")
    if "--dry-run" in sys.argv or act == "none": return
    if act == "open": hub.send("post", "/issues", dict(title="No dividend collection for more than 12 hours", labels=[LABEL], assignees=[os.environ["GITHUB_REPOSITORY"].split("/")[0]],
        body=f"Last real collection: **{show(last)}**.\n\nAttempts that were skipped are not counted. The published dividends are unchanged and still usable, but new announcements may be missing.\n\nThis closes by itself after the next real collection."))
    else: hub.send("post", f"/issues/{issue['number']}/comments", dict(body=f"Collected again: {show(last)}.")); hub.send("patch", f"/issues/{issue['number']}", dict(state="closed"))


if __name__ == "__main__": main()
