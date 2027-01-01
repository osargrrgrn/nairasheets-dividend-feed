# Dividend Collection: New Schedule

**What changes:** when the collection is attempted. The collector, the feed, the rules and the prices do not change.

| | Before | After |
|---|---|---|
| Planned attempts a day | 5 | 12, at minute 43 of every second hour (UTC) |
| An attempt soon after a collection | Collects again | Stops at once when a real collection finished less than 4 hours ago |
| What counts as a collection | A green run | A finished collecting job that really read NGX's document library and left a whole feed |
| Two at once | Not possible | Not possible (same lock). The second waits, looks again and usually stops |
| Alarm | None | One GitHub issue when no real collection finished for 12 hours. It closes by itself |

A skipped attempt shows its collecting job as "skipped". The time of the last collection is read from GitHub's own record of finished jobs, so no attempt can move it.

**Limit:** the alarm runs on GitHub too. If GitHub starts nothing at all, the alarm is late as well.

## Backup

The state before the change is the commit named in the pull request. Published files and the collector's memory are in Git, and this change touches none of them.

## Rollback

`git revert -m 1 <merge commit>` and push to main (or "Revert" on the pull request). The old five-a-day schedule is back at once. No data has to be restored.

## After Release

Two real automatic collections are checked: event "schedule", collecting job "success", proof line in the log, and the feed compared row by row with the one before.
