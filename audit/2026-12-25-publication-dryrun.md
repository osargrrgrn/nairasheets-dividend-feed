# Publication dry run for draft PR #5 (nothing has been published)

Run on 25 Dec 2026 against `origin/main` at `5ace8eb`. Branch tip at the time: `60ce1b1`. The dry run used a throwaway worktree that has been removed. No file on main or on the branch was changed by it.

## 1. What changed on main since the branch diverged

| Commit | Time (UTC) | Files | Effect |
|---|---|---|---|
| `5ace8eb` "Update NGX prices" | 25 Dec 16:29 | `docs/prices.csv` only | A further download. All 146 prices are **identical** to the 15:04 download and to the genuine 24 Dec close. Only the `updated_at` time differs. |

Nothing else moved on main: no change to dividends, corporate actions, calendar, history, sessions, manifest, workflows or collector code. There are no later valid downloads, dividend updates or corporate actions to preserve beyond this one price file.

## 2. Merge result

- `git merge origin/main` into the branch is clean, with no conflicts. Main's 16:29 `docs/prices.csv` wins, which is correct (the newest download).
- 109 collector tests pass on the merged result.
- Replaying the collector on the merged tree gives: `[History] NOOP: already filed with identical prices`. The corrected 24 Dec session is not touched again. Only `data/price_sightings.json` and `docs/price_status.csv` change, as designed.
- `price_manifest.json` is unchanged by the replay.

## 3. Exactly what publication would change

**Part A: the historical price correction (data only)**

- `docs/price_history.csv`, `docs/price_sessions.csv`, `docs/price_sparkline.csv`, `docs/price_manifest.json`, `docs/price_flags.csv`
- Evidence: `audit/corrections/*`, `audit/raw-downloads/*`, `audit/2026-12-25-reconciliation.csv`, `audit/2026-12-25-correction-writeup.md`, `audit/proposed/*`, `audit/2026-12-24-*`
- Inputs it needs: `data/independent_checks.csv` (7 new sourced anchors), `data/ngx_calendar.json` (25 and 28 Dec confirmed, secondary sources)

**Part B: the broader collector safeguards (code and workflows)**

- `collector/session_guard.py`, `collector/price_history.py`, `collector/session_correction.py`, `collector/audit_dating.py`
- `.github/workflows/update-prices.yml`, `.github/workflows/price-history.yml` (commit lists now include the new status and quarantine files; no new workflow, secret or deployment)
- New files: `docs/price_status.csv`, `docs/price_quarantine.csv`, `docs/quarantine/`, `data/price_sightings.json`
- `tests/test_session_integrity.py`

`docs/prices.csv` is **not** part of either: main's newer copy is kept.

**Recommendation:** publish Part A first, as its own commit, and Part B afterwards. Part A fixes what investors see. Part B only changes how future downloads are judged, and it carries more review risk. They are independent: A does not need B's code, and B's tests do not need A's data other than the calendar and anchors.

## 4. Publication steps (when approved)

1. Immediately before: `git fetch` and re-run section 1. Expect only `docs/prices.csv` commits. If anything else changed on main, stop and re-check.
2. Merge main into the branch, run the 109 tests, and replay the collector (expect NOOP).
3. Apply Part A, then wait for the next scheduled run and confirm it is a NOOP or a normal new session.
4. Apply Part B. Watch the first two scheduled runs and read `docs/price_status.csv`.
5. Do not run two merges at the same time as a scheduled download. The workflows already commit with a rebase, but a quiet moment (after the 16:00 UTC runs, before the next day) is safer.

## 5. Rollback

- **Fast:** `git revert -m 1 <merge commit>` on main. It restores the earlier CSVs exactly, including the wrong 24 Dec. The raw downloads stay in `audit/raw-downloads/`, so the correction can be re-applied with `python -m collector.session_correction correct-pair ... --apply`.
- **After the app has accepted the correction:** a rolled-back feed is older by session and download time, so the app refuses it and keeps the corrected prices. The wrong data cannot come back through the app. Spreadsheet consumers would see the old files again.
- Each correction archives the original file in `audit/corrections/`, so no data is lost either way.

## 6. Open points that need a human decision

- The 25 and 28 Dec holidays are confirmed from secondary sources (CrispNG, FMDQ). No NGX notice was read directly.
- Reuse terms of the news sources used for anchors are unverified.
- **New finding, not changed:** WAPIC's history shows ₦2.17 on 25 Nov and ₦2.30 from 26 Nov. Nairametrics reports the last trade at ₦2.30 on 25 Nov. `collector/audit_dating.py` shows every late-November session was first seen on the page after the market opened and is timed OK (24 to 27 Nov are confirmed by git), so this is **not** the whole-session misdating found in December. It looks specific to WAPIC (for example the source page showing a different price on 25 Nov). The root cause is not established, so no feed data was changed. The app chart uses the sourced listing record for the last traded price. Recommended: check the WAPIC source page for 25 Nov before anyone edits history.
