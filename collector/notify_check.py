"""Tell the owner what the daily check found, through one GitHub issue. GitHub e-mails the owner of the repository when it changes.

One issue is kept open and is only written to when the findings change, so the same point never sends a second e-mail. When everything is clear it is closed.
This never fails the job it runs in, and it can only write issues.

    python -m collector.notify_check <report.json> [--dry-run]
"""
import json
import os
import re
import sys
from pathlib import Path

LABEL = "dividend-check"


def decide(report, issue):
    """What to do: ("none",) | ("open", title, body) | ("update", number, title, body) | ("close", number, body). `issue` is the open issue or None."""
    mark = f"check:{report['fingerprint']}"
    if issue and mark in (issue.get("body") or ""): return ("none",)
    clear = report["state"] == "SOUND" and not report["findings"]
    if clear: return ("close", issue["number"], report["body"]) if issue else ("none",)
    return ("update", issue["number"], report["title"], report["body"]) if issue else ("open", report["title"], report["body"])


def main():
    import requests
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")); dry = "--dry-run" in sys.argv; repo = os.environ.get("GITHUB_REPOSITORY", ""); api = f"https://api.github.com/repos/{repo}/issues"
    h = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {os.environ['GH_TOKEN']}"} if os.environ.get("GH_TOKEN") else {})}
    found = [] if dry else requests.get(api, params=dict(labels=LABEL, state="open"), headers=h, timeout=30).json(); issue = next((i for i in found if isinstance(i, dict) and "pull_request" not in i), None)
    act = decide(report, issue); print("NOTIFY", act[0], *(act[1:3] if act[0] != "none" else ()), sep=" | ")
    if dry or act[0] == "none": return
    if act[0] == "open": requests.post(api, json=dict(title=act[1], body=act[2], labels=[LABEL], assignees=[repo.split("/")[0]]), headers=h, timeout=30).raise_for_status()
    elif act[0] == "update":
        requests.patch(f"{api}/{act[1]}", json=dict(title=act[2], body=act[3]), headers=h, timeout=30).raise_for_status()
        requests.post(f"{api}/{act[1]}/comments", json=dict(body="The findings have changed.\n\n" + re.sub(r"<!--.*?-->", "", act[3])), headers=h, timeout=30).raise_for_status()
    else: requests.post(f"{api}/{act[1]}/comments", json=dict(body=act[2]), headers=h, timeout=30).raise_for_status(); requests.patch(f"{api}/{act[1]}", json=dict(state="closed"), headers=h, timeout=30).raise_for_status()


if __name__ == "__main__": main()
