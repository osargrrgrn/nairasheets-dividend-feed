# Publication of the 23/24 Dec 2026 session correction (isolated; nothing is published until approved)

This branch holds **only the historical price correction and the evidence for it**. The broader collector safeguards (code, workflows, quarantine, status file, tests) stay in draft PR #5, which is stacked on this branch.

Built from `origin/main` at `fdf1ff5` (25 Dec 21:33 UTC). Main has moved since the correction was prepared, but only in files this change does not touch: `docs/prices.csv` (newer, identical-price downloads), `docs/pending_dividends.csv`, `collector_state.json`, `discovery_debug.json`, `review_queue.json`. Those updates are preserved untouched.

## Files in this change

| Group | Files |
|---|---|
| Data | `docs/price_history.csv`, `docs/price_sessions.csv`, `docs/price_sparkline.csv`, `docs/price_manifest.json`, `docs/price_flags.csv` |
| Inputs | `data/independent_checks.csv` (7 new sourced anchors, 10 for 24 Dec), `data/ngx_calendar.json` (25 and 28 Dec confirmed against the official NGX holidays page) |
| Evidence | `audit/raw-downloads/*` (the three genuine downloads), `audit/corrections/*` (the original filing), `audit/2026-12-25-reconciliation.csv` (146 rows), `audit/2026-12-25-correction-writeup.md`, `audit/proposed/*`, the 24 Dec investigation files |
| Checks | `audit/verify_2026_12_25_correction.py` and its saved output |

Not in this change: `docs/prices.csv` and every dividend file (main's newer copies are kept), all collector code, workflows and tests.

## What it does

The 24 Dec session had been filed with the 23 Dec close because the real 24 Dec close was only published after the Christmas holiday. The branch relabels the wrongly filed prices as 23 Dec (status DELAYED) and records the genuine 24 Dec close (status CORRECTED, downloaded 25 Dec 12:37 UTC). History, sessions, sparkline and manifest agree. No other session changes.

## Evidence (all re-run on this branch)

- `python3 audit/verify_2026_12_25_correction.py`: 25 checks, 0 failures (`audit/2026-12-25-verification-output.txt`). It covers: 146 tickers on each of 22, 23 and 24 Dec; 24 Dec equals the preserved 12:37 download for every ticker; 23 Dec equals the archived original filing; every session before 23 Dec is identical to main; breadth 36 up, 8 down, 102 unchanged; manifest hashes; sparkline; 10 named anchors for 24 Dec and 11 for 23 Dec with sources; 25 and 28 Dec closed; next session 29 Dec.
- `python3 -m pytest tests`: main's own 74 tests pass on this branch (the new DELAYED and CORRECTED statuses and the new flag kinds are accepted).
- Independent review (ChatGPT, 25 Dec): all 146 prices for 23 and 24 Dec matched.
- App side: existing installs holding the wrong 24 Dec accept the correction; a lagging cache is refused; offline and reconnection behave (14 browser checks, `scripts/correction_accept_e2e.py` in the app repo).

## Procedure (when approved)

1. `git fetch`. Run `git diff --name-only <merge-base> origin/main`. Expected: only `docs/prices.csv`, dividend files and collector state. If main touched any file in the table above, stop and re-check.
2. Merge main into this branch (expect no conflicts), then run `python3 audit/verify_2026_12_25_correction.py` and `python3 -m pytest tests`.
3. Merge at a quiet time (not within 15 minutes of a scheduled run). The workflows commit with a rebase, so a download landing during the merge is preserved.
4. After the merge, confirm the next scheduled run does not alter 23 or 24 Dec (the production collector will see the same prices as already filed). Check `docs/price_sessions.csv` and the app's price status line.
5. Merge PR #5 (safeguards) separately, afterwards.

## Rollback

- `git revert -m 1 <merge commit>`. This restores the earlier history, sessions, sparkline, manifest and flags exactly, including the wrong 24 Dec filing. The raw downloads and the archived original remain in `audit/`, so the correction can be re-applied.
- Apps that already accepted the correction keep it: a rolled-back feed is older by session and download time and is refused, so the wrong data cannot come back through the app. Spreadsheet consumers would see the old files again.

## Limits

- 25 and 28 Dec are confirmed from the official NGX holidays page. The page also lists Eidul-Fitr as 20 and 23 March 2026, which differs from our calendar (19 and 20 March); that is outside this change and should be checked separately.
- The reuse terms of the news sources used for the anchors are unverified.
- The production feed still holds the wrong 24 Dec until this is merged.
