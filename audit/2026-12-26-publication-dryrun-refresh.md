# Publication dry run, refreshed against the latest main (nothing has been published)

Run on 26 Dec 2026 against `origin/main` at `03ac762` (26 Dec 02:27 UTC, "Update NGX dividend feed"). It supersedes the figures in `2026-12-25-publication-dryrun.md`. Throwaway worktrees were used and removed; no file on main or on either branch was changed.

## 1. What changed on main since the branches diverged

Only dividend and discovery state: `collector_state.json`, `disclosure_archive.json`, `discovery_debug.json`, `known_dates.json`, `review_queue.json`, `docs/pending_dividends.csv`. The last price commit is `fdf1ff5` (25 Dec 21:33 UTC); its 146 prices are identical to the corrected 24 Dec close. No price history, session, manifest, calendar, workflow or collector file moved.

## 2. Draft PR #6 (isolated correction), merged with main

| Check | Result |
|---|---|
| Merge | Clean, no conflicts |
| Files that differ from main afterwards | 21: only the correction data, its inputs and its audit evidence |
| Main's `docs/prices.csv`, `docs/pending_dividends.csv`, `collector_state.json`, `review_queue.json`, `known_dates.json` | Byte-identical to main (newer downloads and dividend changes preserved) |
| `audit/verify_2026_12_25_correction.py` | 25 of 25 pass |
| Main's own tests | 74 pass |
| Collector replay on the merged tree | `NOOP: already filed with identical prices`; no file changed |

## 3. Draft PR #5 (safeguards), merged with main

| Check | Result |
|---|---|
| Merge | Clean |
| Tests | 115 pass (adds the end-of-December calendar test and five forward-correction tests) |
| Verify script | 25 of 25 pass |
| Collector replay | `NOOP`; only `data/price_sightings.json` and `docs/price_status.csv` change, as designed |
| Main-owned files | Byte-identical to main |

## 4. Merge sequence

1. **PR #6 first** (data and evidence). It fixes what investors see and needs no collector code.
2. **PR #5 second** (safeguards). It is stacked on PR #6, so after PR #6 merges its diff shrinks to the safeguards. Retarget it to `main` before merging.
3. Between the two, wait for at least one scheduled price run and confirm it files a normal new session or a NOOP, and does not touch 23 or 24 Dec.
4. Before each step: `git fetch`, then `git diff --name-only <merge-base> origin/main`. Stop if anything other than prices and dividend state moved.
5. Merge in a quiet window (not within 15 minutes of a scheduled run). The workflows commit with a rebase, so a download landing during the merge is preserved.

## 5. Rollback

See `2026-12-25-correction-publication.md` (revert of the merge) and `forward-correction-procedure.md` (what to do once apps have accepted a correction: roll forward, never back).
