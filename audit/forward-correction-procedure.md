# Forward correction of a session that apps may already have accepted

## Why a plain revert is not enough

Apps keep the newest `(session, download time)` they have accepted and refuse anything older (so a lagging cache or a rolled-back feed can never overwrite good prices). That protects investors, but it means a revert of the feed does **not** reach an app that already took the corrected prices. A later mistake is fixed by moving **forward**: a new filing of the same session with a **later** download time.

## Procedure

1. **Confirm the problem** with at least two independent published sources (the same standard as the original correction). Add the figures to `data/independent_checks.csv` (at least the breadth and several named closes).
2. **Prepare the verified close** as a CSV with the same tickers as the filed session (`ticker,company,price,updated_at`). Keep the source download or page capture under `audit/raw-downloads/`.
3. **Pick the download time**: later than the filed one (`docs/price_sessions.csv`), in UTC, and still that session's own close (after its close and before the next session's final close is possible). A time that is earlier, equal, intraday or in the future is refused.
4. **Dry run** (changes nothing, writes a proposal under `audit/proposed/`):
   `python -m collector.session_correction correct-session --session 2026-12-24 --prices <close.csv> --downloaded-at "2026-12-26 10:00" --reason "..."`
5. Read the proposal: prices that change, independent figures matched, breadth. It is blocked unless every check passes (corroboration, identical ticker set, at least one price changed, later time, correct session).
6. **Apply** after review: the same command with `--apply`. The replaced filing is saved in `audit/corrections/`, the session becomes `CORRECTED`, `docs/price_flags.csv` records it, and the manifest is rebuilt.
7. Run `python -m pytest`, then publish as its own small pull request. Do not combine it with other changes.

## What apps do (tested in a real browser, `scripts/correction_accept_e2e.py` in the app repo)

| Situation | Result |
|---|---|
| App holds the first correction (12:37); forward correction (15:00) arrives | Accepted: the new price and the new download time are stored; other prices and sessions are untouched |
| The feed is then rolled back to the first correction | Refused: the forward correction stays |
| The feed is rolled back to the original wrong filing | Refused |
| Fresh install | Takes the newest filing |

## What is not possible

- Going back to an older filing for apps that have a newer one. If a forward correction itself turns out to be wrong, correct forward again with a still later time.
- Correcting a session whose real close cannot be verified independently: the command refuses, by design.
- Spreadsheet users who read the CSV files directly see whatever the files hold; the revert of the files works for them (see the rollback in `2026-12-25-correction-publication.md`).

## Tests

`tests/test_session_integrity.py`: five tests cover a clean forward correction (one session changes, the replaced filing is kept), refusal of older, equal and wrong-window times, refusal without corroboration or with identical prices, unknown sessions, and a dry run that changes nothing.
