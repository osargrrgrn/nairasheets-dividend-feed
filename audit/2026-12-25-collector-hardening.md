# Collector hardening, Pass 3.7B

Status: draft branch only. Nothing here runs in production until reviewed and merged.

## 1. The weakness that remained
The 90-minute rule catches a late close that was already on the page before the market closed. It cannot catch a lagging page whose new prices are first seen after the close.
Rule added (`session_guard.lagged_previous_session`, step 3c in `price_history.decide`): if the previous trading day was never filed and the page was still showing the older close after that day closed, the source is a session behind. Any not-source-dated set first seen after that is quarantined (UNRESOLVED) until independent figures confirm it.

Replay of the real downloads, 14 to 25 Dec 2026 (corrected archive as the starting point for 14 Dec):
- 22 Dec 16:39 filed normally.
- 23 Dec: all downloads rejected as stale (as before).
- 24 Dec 16:24, 20:42, 21:28: quarantined by the 90-minute rule (first seen 13:48 Lagos).
- 25 Dec 12:37, 13:51, 15:04: quarantined by the new rule. They are the true 24 Dec close, so they wait for corroboration, which is the intended safe behaviour.

Cost: after a lagging day, the first genuine close is held until someone runs the correction tool. That is rare and visible (`docs/price_quarantine.csv`, `docs/price_status.csv`).

## 2. Confidence levels (`session_guard.confidence`)
| Status | Meaning | Confidence |
|---|---|---|
| VERIFIED | the source states the session date | High |
| CORRECTED, DELAYED | placed or replaced after independent published figures matched (breadth and at least 5 named prices or moves, zero mismatches) | High |
| INFERRED | timing rule only; no contradicting evidence | Medium |
| RECOVERED | rebuilt from a stored download | Medium |
| UNRESOLVED | quarantined, not published as a session | None |

Independent price verification is required before an ambiguous session is treated as verified. Medium sessions are not upgraded without it.

## 3. Independent corroboration strategy
Now: `data/independent_checks.csv` holds published breadth, named closes and named percentage moves, each with its source. Only numbers and the source name are stored, not article text.
Sources used so far: Nairametrics, Vanguard, Daily Trust, Gazette, TheWill, Proshare, Mansa Markets, Rio Times, InvestData. Their reuse terms have not been checked; facts (prices) are being cited as evidence, not republished.
Better primary sources, not yet used: the NGX Daily Official List and the NGX weekly market report (public PDFs on doclib.ngxgroup.com). Their reuse terms are unverified. The unsent NGX enquiry in the app repo covers this question; it has not been sent and was not touched.
Rule: no session is auto-confirmed by a secondary source. A person runs `session_correction` after reviewing the dry-run proposal.

## 4. Holiday calendar
25 Dec and 28 Dec 2026 are marked confirmed on this branch, from the NGX trading calendar as reported by CrispNG and FMDQ's 2026 holiday list. No NGX notice was read directly. Before this, the live collector rejected the 25 Dec download as "prices moved on an unconfirmed holiday".

## 5. Spreadsheet (Google Sheets) consumers
Read: `docs/prices.csv`, `docs/price_history.csv`, `docs/price_sparkline.csv` through IMPORTDATA.
- `prices.csv` is simply the newest download. Its `updated_at` is a download time, not a trading date, and it is replaced even when the history guard holds the set back. That is how a sheet could show the 23 Dec close next to a 24 Dec timestamp. This file is unchanged so existing sheets keep working.
- `price_history.csv` and the sparkline carry session dates and only hold sessions the checks accepted. A test now asserts that every date in the history is a filed session and the other way round.
- New, additive: `docs/price_status.csv` (one row): the newest download's result (FILED, QUARANTINED or NOT_FILED), the last validated session, its status and confidence. A sheet can show it beside the prices. No existing column or file changed, and the existing sheet-contract tests pass.
Limit: a sheet that reads only `prices.csv` can still show held prices without a warning. The fix is for the sheet to read `price_status.csv`.

## 6. Runbook when a set is quarantined
1. Read `docs/price_quarantine.csv` and the dry run: `python -m collector.session_correction resolve --id <id> --to <date> --reason "..."`.
2. Add sourced anchors to `data/independent_checks.csv` until the proposal passes.
3. If an earlier session was filed wrongly, use `correct-pair` (moves it and files the true close in one step). Review the proposal in `audit/proposed/`, then add `--apply`.
