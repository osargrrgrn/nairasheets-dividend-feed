# Price history: before and after (branch `collector-session-dates`, not merged)

Backup of every feed file taken before any change: git tag `backup-before-session-dates-2026-11-30` (commit 055cb44) and a copy outside the repository.

## Summary

| | Before | After |
|---|---|---|
| Sessions in `price_history.csv` | 48 (22 Sep to 27 Nov) | 49 (22 Sep to 30 Nov) |
| Recovered | | **2026-11-23** (lost: filed as 24 Nov, then overwritten), **2026-11-30** (not yet filed when checked) |
| Removed as invalid | | **2026-10-01** (Independence Day, market closed; 97.3% of prices copy 30 Sep) |
| Sessions changed | | none |
| Sessions confirmed identical to the git download history | | 27 of the 27 that can be checked (from 23 Oct onward) |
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
