"""Writes docs/price_manifest.json: the fingerprints of price_history.csv and price_sessions.csv as they are in the SAME commit.

Why: an app that reads the two files separately (through a cache, or without being able to ask which commit is newest) cannot otherwise tell whether
the history it got is the one that belongs to the session file it got. Same dates and the same number of stocks do not prove it, because a late
correction changes prices, not dates or counts. With the manifest the app hashes what it downloaded and compares. A mismatch means "not a matching
set": it keeps its last verified prices and tries again later.

The file holds no clock reading, so it changes only when one of the two files changes (no empty commits).
Run after collector.price_history, and commit it together with the two files.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
HISTORY = "price_history.csv"
SESSIONS = "price_sessions.csv"
MANIFEST = DOCS / "price_manifest.json"


def build(docs: Path = DOCS) -> dict:
    hist = (docs / HISTORY).read_bytes()
    sess = (docs / SESSIONS).read_bytes()
    with (docs / SESSIONS).open(encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("session")]
    newest = max(rows, key=lambda r: r["session"])
    return {
        "schema": 1,
        "session": newest["session"],
        "downloaded_at_utc": newest.get("downloaded_at_utc", ""),
        "history_sha256": hashlib.sha256(hist).hexdigest(),
        "history_bytes": len(hist),
        "sessions_sha256": hashlib.sha256(sess).hexdigest(),
        "sessions_bytes": len(sess),
    }


def write(docs: Path = DOCS) -> bool:
    """Returns True if the file changed."""
    text = json.dumps(build(docs), indent=1, sort_keys=True) + "\n"
    path = docs / "price_manifest.json"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8", newline="\n")
    return True


if __name__ == "__main__":
    changed = write()
    print("price_manifest.json " + ("updated" if changed else "unchanged"))
    sys.exit(0)
