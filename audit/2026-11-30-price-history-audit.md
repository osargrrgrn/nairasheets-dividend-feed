# Price history audit

## Current status (final merge candidate, reconciled with production main at 175becd)

| | Production main | Merge candidate |
|---|---|---|
| Sessions | 49 (22 Sep to 1 Dec) | 51 (18 Sep to 30 Nov) |
| Recovered from git downloads | | 2026-11-23 (lost), 2026-11-30 (never filed under its own date), 2026-09-18 and 2026-09-21 (before the archive began) |
| Removed | | **2026-12-01**: the old recorder repeated the bug on 1 Dec. It ran at 05:23 UTC with Monday's closes (downloaded 03:58 UTC) and filed them as 1 Dec. They are identical to the recovered 30 Nov session. Tuesday 1 Dec itself is not filed yet. **2026-10-01**: the market was closed (Independence Day), confirmed by the NGX weekly report for the week ended 2 Oct 2026. The removed rows are kept in `audit/removed/2026-10-01-closes.csv`; the original download is git commit 783c495 |
| Not applied | | Four prices in the 1 Oct download differ from 30 Sep (ACCESSCORP, FIDELITYBK 22.55 to 21.65, RTBRISCOE, UBA). They are not attributed to 30 Sep. **Still to check against NGX's official 30 Sep closes** |
| Sessions consistent with the stored git downloads | | 50 of 51 sessions checked (165 downloads from 19 Sep) |
| Unresolved gaps (weekday, no session, not a calendar holiday) | | none |
| Merged production updates | | all commits on main since the backup are in the branch; dividend, pending-dividend and state files are identical to main |
| Google Sheets | | `prices.csv`, `dividends.csv`, `pending_dividends.csv` are identical to main (ChatGPT's review of the live sheet: it imports only `prices.csv` and the dividend file) |

Consistency with the stored downloads shows that the archive matches what the source served. It does not show that the source matched official NGX closing prices.

Everything below is the earlier rounds, kept for the record.

## Earlier round: before and after (branch `collector-session-dates`, not merged)

Backup of every feed file taken before any change: branch `backup/feed-before-session-dates-2026-11-30` and tag `backup-before-session-dates-2026-11-30` (both at commit 055cb44 on main), plus a copy outside the repository.

## Summary

| | Before | After |
|---|---|---|
| Sessions in `price_history.csv` | 48 (22 Sep to 27 Nov) | 49 (22 Sep to 30 Nov) |
| Recovered | | **2026-11-23** (lost: filed as 24 Nov, then overwritten), **2026-11-30** (not yet filed when checked) |
| Removed as invalid | | **2026-10-01** (Independence Day, market closed; 97.3% of prices copy 30 Sep) |
| Sessions changed | | none |
| Sessions consistent with the stored git downloads | | 27 of the 27 that can be checked (from 23 Oct onward). This shows the archive matches what the source served, not that the source matched official NGX closing prices |
| Cannot be checked | | 22 Sep to 22 Oct (22 sessions): git holds no download before 23 Oct. Kept as they are, marked UNVERIFIABLE |
| Unresolved gaps (weekday, no session, not a calendar holiday) | | none |

Columns of `price_history.csv`, `price_sparkline.csv` and `prices.csv` are unchanged. The sparkline now has one different date column (23 Nov in, 1 Oct out), as it already varied day to day.

## Things to know before merging

- **Calendar:** 1 Oct, 1 May, 12 Jun, 27-28 May, 25 and 28 Dec are the usual or estimated dates (`confirmed: false` in `data/ngx_calendar.json`) and need checking against NGX notices. The 1 Oct removal rests on the data (97.3% copy of the day before), not only on the calendar.
- **No session date from the source.** The source page gives only the download time, so every session is `INFERRED` from time plus calendar, never `VERIFIED`. The code accepts a source session date if one is ever found and rejects a mismatch.
- **Closing prices settle late.** The first download after 15:00 Lagos differed from the final one for up to 34 of 146 tickers (27 Oct). Later downloads in the same window refine the session; after the next open it is frozen. Replaying every stored download this way reproduces the archive exactly for all 27 checkable sessions.
- **30 Nov is provisional** until Tuesday 10:00 Lagos; the recorder will refine it if needed.

## Audit before (archive as it was, replayed against git)

# Price history audit

Archive: 48 sessions (2026-09-22 to 2026-11-27). Downloads replayed from git: 102 (first 2026-10-23 22:03 UTC).

| Session | Verdict |
|---|---|
| 2026-09-22 | UNVERIFIABLE (before the first stored download) |
| 2026-09-23 | UNVERIFIABLE (before the first stored download) |
| 2026-09-24 | UNVERIFIABLE (before the first stored download) |
| 2026-09-25 | UNVERIFIABLE (before the first stored download) |
| 2026-09-28 | UNVERIFIABLE (before the first stored download) |
| 2026-09-29 | UNVERIFIABLE (before the first stored download) |
| 2026-09-30 | UNVERIFIABLE (before the first stored download) |
| 2026-10-01 | INVALID: the market was closed (Independence Day) and 97.3% of prices copy 2026-09-30; UNVERIFIABLE (before the first stored download) |
| 2026-10-02 | UNVERIFIABLE (before the first stored download) |
| 2026-10-05 | UNVERIFIABLE (before the first stored download) |
| 2026-10-06 | UNVERIFIABLE (before the first stored download) |
| 2026-10-07 | UNVERIFIABLE (before the first stored download) |
| 2026-10-08 | UNVERIFIABLE (before the first stored download) |
| 2026-10-09 | UNVERIFIABLE (before the first stored download) |
| 2026-10-12 | UNVERIFIABLE (before the first stored download) |
| 2026-10-13 | UNVERIFIABLE (before the first stored download) |
| 2026-10-14 | UNVERIFIABLE (before the first stored download) |
| 2026-10-15 | UNVERIFIABLE (before the first stored download) |
| 2026-10-16 | UNVERIFIABLE (before the first stored download) |
| 2026-10-19 | UNVERIFIABLE (before the first stored download) |
| 2026-10-20 | UNVERIFIABLE (before the first stored download) |
| 2026-10-21 | UNVERIFIABLE (before the first stored download) |
| 2026-10-22 | UNVERIFIABLE (before the first stored download) |
| 2026-11-23 | MISSING from archive (recoverable) |
| 2026-11-30 | MISSING from archive (recoverable) |

Sessions confirmed identical by replay: **25**.

Weekdays with no session and no calendar holiday (unresolved gaps): **none**.
Weekdays with no session that the calendar lists as closed: none.
Sessions in the archive that fall on a calendar holiday: 2026-10-01.

## Downloads that the rules would not file

| Commit | Download (UTC) | Decision | Reason |
|---|---|---|---|

## Audit after (same check run on the corrected archive)

# Price history audit

Archive: 49 sessions (2026-09-22 to 2026-11-30). Downloads replayed from git: 102 (first 2026-10-23 22:03 UTC).

| Session | Verdict |
|---|---|
| 2026-09-22 | UNVERIFIABLE (before the first stored download) |
| 2026-09-23 | UNVERIFIABLE (before the first stored download) |
| 2026-09-24 | UNVERIFIABLE (before the first stored download) |
| 2026-09-25 | UNVERIFIABLE (before the first stored download) |
| 2026-09-28 | UNVERIFIABLE (before the first stored download) |
| 2026-09-29 | UNVERIFIABLE (before the first stored download) |
| 2026-09-30 | UNVERIFIABLE (before the first stored download) |
| 2026-10-02 | UNVERIFIABLE (before the first stored download) |
| 2026-10-05 | UNVERIFIABLE (before the first stored download) |
| 2026-10-06 | UNVERIFIABLE (before the first stored download) |
| 2026-10-07 | UNVERIFIABLE (before the first stored download) |
| 2026-10-08 | UNVERIFIABLE (before the first stored download) |
| 2026-10-09 | UNVERIFIABLE (before the first stored download) |
| 2026-10-12 | UNVERIFIABLE (before the first stored download) |
| 2026-10-13 | UNVERIFIABLE (before the first stored download) |
| 2026-10-14 | UNVERIFIABLE (before the first stored download) |
| 2026-10-15 | UNVERIFIABLE (before the first stored download) |
| 2026-10-16 | UNVERIFIABLE (before the first stored download) |
| 2026-10-19 | UNVERIFIABLE (before the first stored download) |
| 2026-10-20 | UNVERIFIABLE (before the first stored download) |
| 2026-10-21 | UNVERIFIABLE (before the first stored download) |
| 2026-10-22 | UNVERIFIABLE (before the first stored download) |

Sessions confirmed identical by replay: **27**.

Weekdays with no session and no calendar holiday (unresolved gaps): **none**.
Weekdays with no session that the calendar lists as closed: 2026-10-01.
Sessions in the archive that fall on a calendar holiday: none.

## Downloads that the rules would not file

| Commit | Download (UTC) | Decision | Reason |
|---|---|---|---|

## Second review round (ChatGPT review of commit 69c5a23)

| Finding | Fix | Test |
|---|---|---|
| Two workflows could write the archive at once; failed rebases were ignored | One shared concurrency group `price-archive`. `collector/commit_and_push.sh` never ignores a failed rebase: it discards our commit, resets to the latest main, regenerates the files and retries, and fails the job after four attempts. Tried locally against a bare repository with a racing push and a real conflict. | local script test |
| A stale download could overwrite valid closes as a "refinement" | Stale-source evidence is checked first, before filing, refining or replacing, against the last 5 sessions (not only the previous one) | `test_stale_download_cannot_replace_valid_closes_even_if_few_tickers_differ` (the 146-ticker, 35-differ case), `..._matching_an_older_session...` |
| Minimum ticker count of 50 | A download needs 95% of the previous session's tickers; with no history, at least 100. Non-finite prices, repeated tickers, mixed download times and unreadable times reject the whole download | completeness and reader tests |
| `--correct` could bypass validation | It runs the same checks (intraday, completeness, stale, reader problems), needs `--reason`, keeps the original rows in `audit/corrections/`, and logs original and replacement (download time, ticker counts, prices.csv hash) | four correction tests |
| Calendar loader dropped `confirmed`; uncovered years only warned | `confirmed` is kept. A session that relies on an unconfirmed holiday, or a year not in the calendar, is filed with a warning and a note in `price_sessions.csv`. Prices that move on an unconfirmed holiday are held for a calendar check instead of being filed under the day before. 2027 estimates added (all unconfirmed). A test fails from October each year until next year's holidays are added | calendar tests |
| 99.5% rule was a fixed rejection | It is evidence only: ignored when the source supplies a session date (none does today) | `test_a_session_the_source_confirms_is_not_rejected_for_being_unchanged` |
| Remote backup | Pushed as a branch (the tag push kept dropping) | `git ls-remote` |
| Google Sheets import test | The sheet itself could not be opened from here. `tests/test_sheet_contract.py` pins what any IMPORTDATA formula can depend on (headers, order, one row per ticker and date, ISO dates, plain numbers, sparkline matches history). **Still to do by Osar: a copy-test in a copy of the sheet** | contract tests |

Audit re-run after these changes: 27 sessions consistent, no unresolved gaps, no new differences.
