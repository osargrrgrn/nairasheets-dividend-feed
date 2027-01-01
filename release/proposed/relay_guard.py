"""PROPOSED, NOT ACTIVE. Decides whether one link of the relay may do anything. Everything it needs comes from GitHub's own record of the runs, not from the timer, so a missing, deleted or wrong timer cannot make the relay run away.

It stops, and the chain ends with it, when any of these is not met:
  switch     the repository variable DIVIDEND_RELAY says "on". Missing or anything else means off: this is the stop button
  waited     this run really waited: at least 3 h 30 min between its creation and now. Without the timer it starts at once, and stops here
  apart      no other link went through in the last 3 h 30 min
  cap        fewer than 7 links went through in the last 24 hours
Anything that cannot be read counts as not met."""
import json, os, sys, urllib.request
from datetime import datetime, timedelta, timezone

LEAST, CAP = timedelta(hours=3, minutes=30), 7
at = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))


def decide(switch, run, others, now):
    """(may it go on, why not)"""
    if (switch or "").strip().lower() != "on": return False, "switched off"
    try:
        if now - at(run["created_at"]) < LEAST: return False, "this link did not wait: the timer is missing or too short"
        gone = [at(r["updated_at"]) for r in others if r["id"] != run["id"] and r["conclusion"] == "success"]
    except (KeyError, TypeError, ValueError, AttributeError): return False, "the record of the runs cannot be read"
    if any(now - t < LEAST for t in gone): return False, "another link went through a short while ago"
    if sum(now - t < timedelta(hours=24) for t in gone) >= CAP: return False, "the limit for one day is reached"
    return True, ""


def main():
    repo, me, head = os.environ["GITHUB_REPOSITORY"], int(os.environ["GITHUB_RUN_ID"]), {"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept": "application/vnd.github+json"}
    get = lambda p: json.load(urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{repo}/actions{p}", headers=head), timeout=30))
    # a link that was stopped ends as "failure", so only links that really went through are counted
    try: run, others = get(f"/runs/{me}"), get("/workflows/dividend-relay.yml/runs?per_page=50")["workflow_runs"]
    except Exception as e: run, others = {}, [{}]; print("cannot read:", type(e).__name__)
    ok, why = decide(os.environ.get("DIVIDEND_RELAY"), run, others, datetime.now(timezone.utc))
    print("GO" if ok else f"STOP: {why}. No collection is started and no next link.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__": main()
