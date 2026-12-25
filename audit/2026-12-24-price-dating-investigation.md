# Price dating investigation: the "24 Dec 2026" session

Status: findings and a proposed correction. **Nothing in the published archive has been changed.** Branch `draft/session-integrity-3.7a`.

## Finding

The session filed as **2026-12-24** holds the **23 Dec 2026 closing prices**. The 24 Dec close has not been collected. The 22 Dec session and every earlier session checked are correctly dated.

## Evidence

Independently published figures for 23 and 24 Dec (sources in `data/independent_checks.csv`) against the feed:

| Check | Published | Feed session "24 Dec" | Matches |
|---|---|---|---|
| Breadth, 23 Dec | 33 gainers, 15 losers | 33 up, 15 down vs 22 Dec | 23 Dec |
| Breadth, 24 Dec | 36 gainers, 8 losers | 33 up, 15 down | not 24 Dec |
| UNILEVER close, 24 Dec | 124.30 (from 113.00) | 113.00 | 23 Dec |
| DANGCEM close, 24 Dec | 1,309.70 (from 1,190.70) | 1,190.70 | 23 Dec |
| OANDO close, 24 Dec | 52.00 (from 47.80) | 47.80 | 23 Dec |
| 23 Dec moves: SUNUASSUR, FIDSON, ETI, NGXGROUP, HMCALL, UCAP, ROYALEX, FIDELITYBK, GTCO, ZENITHBANK, ACCESSCORP | +10.00, +10.00, +4.41, +4.35, -7.41, +1.22, +1.05, -1.25, -1.12, +0.87, +0.85 (%) | identical to the cent | 23 Dec |

All 11 of the 23 Dec named moves and the breadth match. None of the 24 Dec closes match.

## Timeline (UTC; Lagos is UTC+1; NGX trades 09:00 to 16:00 Lagos)

| When | What the source page served | What the collector did |
|---|---|---|
| 22 Dec 16:39 | 22 Dec close (TRANSCOHOT 319.50, PRESCO 1,620.70 confirmed) | filed 22 Dec (correct) |
| 23 Dec 12:41 to 21:31 | **still the 22 Dec close**, in every download, after the 23 Dec close | rejected 23 Dec as stale (the guard worked) |
| 24 Dec 12:48 (13:48 Lagos) | **the 23 Dec close appears**, mid-session. 48 tickers differ from 22 Dec | not a close (during trading) |
| 24 Dec 12:48 to 21:28 | identical to the 12:48 download in every later run, including after the 24 Dec close | 16:24 UTC: filed as the 24 Dec close |

So the source published the 23 Dec close about 21 hours late, and it was still serving the 23 Dec close at 22:28 Lagos on 24 Dec, six hours after the 24 Dec close.

## Root cause

1. The source page carries no trading date. The session was decided from the download time: anything downloaded after 16:30 Lagos on a trading day is that day's close (`collector/sessions.py`).
2. The source lags by a variable amount (same day on 22 Dec, one session late on 23 to 24 Dec). The stale-data guard compares a download only with earlier filed sessions. On 23 Dec the lagging page was identical to 22 Dec and was rejected. On 24 Dec the lagging page had changed (it now held the 23 Dec close), so it was different from every filed session and passed.
3. The collector had no memory of what was on the page earlier the same day, although the evidence was there: the prices were on the page at 13:48 Lagos, two hours before the close.

This is the same family as the 1 Dec 2026 fault (`price_flags.csv`: "MISDATED: holds the closes of session 2026-11-30"): a close filed under the date of the download.

## Audit of history

`python -m collector.audit_dating` replays all 239 downloads stored in git and finds when each filed session's prices first appeared on the page (`audit/2026-12-24-session-dating-audit.csv`).

* 67 sessions (18 Sep to 24 Dec). **66 are consistent**: their prices first appeared after the session closed. **One is suspect: 2026-12-24.**
* Independent figures exist for 14, 15, 17, 18, 21, 22 and 23 Dec. All match their session except "24 Dec".
* **Limits.** Timing evidence cannot detect a lag in which the wrong close first appears only after the next close. Sessions before 14 Dec have no independent figures on file, so they are checked for timing and for agreement with stored downloads only. Add figures to `data/independent_checks.csv` to extend this.
* Missing sessions: none other than the unfiled 23 Dec close (now identified) and 24 Dec close (not yet published by the source). Duplicated sessions: none.
* Holiday handling: 25 Dec (Friday) and 28 Dec (Boxing Day observed) are listed as unconfirmed in `data/ngx_calendar.json`; check against NGX notices.

## Implications

* Anyone using the feed since 24 Dec 16:24 UTC sees "Prices as of 24 Dec 2026" with 23 Dec closes. Holdings are valued one session late. The missed 24 Dec move was about +3.12% on the All-Share Index; DANGCEM, UNILEVER, GTCO and OANDO moved most.
* The portfolio history has a point dated 24 Dec holding 23 Dec values and no 23 Dec point. Gains and performance for those two days are shifted, and the true 24 Dec move is absent.
* Realised gains, cost basis, transactions and dividends do not use these prices and are unaffected.
* Unrealised-profit and total-profit figures, and anything valued at the latest close, are wrong by one session until the correction.
* Apps that already stored the "24 Dec" snapshot will not accept a corrected older session by themselves (see the app report).

## Proposed correction (not applied)

1. Review `audit/proposed/2026-12-24-to-2026-12-23.md`, generated by the dry run below.
2. `python -m collector.session_correction relabel --from 2026-12-24 --to 2026-12-23 --reason "..." --apply` moves the session, copies the original to `audit/corrections/`, marks 23 Dec `DELAYED`, logs it, and rebuilds the sparkline and manifest. It refuses unless the target day is a trading day, empty, and corroborated by independent figures (breadth within one and at least five named prices, none wrong).
3. The next genuine download of the 24 Dec close is then filed normally under 24 Dec.
4. **Publish the relabel and the true 24 Dec close in one commit.** The app (`src/market/feedDirect.ts`) re-derives the session from the download time and refuses a feed whose newest session is older than the one it holds. Checked by reading the code:
   * relabel alone (newest session becomes 23 Dec, older than the stored "24 Dec"): installed apps **refuse** it and keep the wrong prices;
   * a DELAYED 23 Dec row as the newest session: even a fresh app refuses it ("does not match its download time");
   * relabel plus the genuine 24 Dec close, same commit: the newest session is still 24 Dec with a later download time, which the app already accepts as a same-session correction; the DELAYED 23 Dec row is history and is not re-checked.
   Until the source publishes the 24 Dec close, `record` would hit a conflict with the wrongly filed session, so the order is: wait for the real close (it shows up as a CONFLICT flag), then relabel and record together.
   If you prefer to correct before the real close exists, the app needs a change first (accept a DELAYED newest session and a withdrawn newer one). That is a market-module change and is not made here.

## What changed on this branch

* `collector/session_guard.py`: remembers each distinct download and when it was first seen. Prices seen more than 90 minutes before a session's close cannot be that close.
* `collector/price_history.py`: new `QUARANTINE` outcome. The download is copied to `docs/quarantine/`, a row goes in `docs/price_quarantine.csv`, a flag is logged, and **nothing else changes**. The last validated session stays last.
* Statuses: `VERIFIED`, `INFERRED`, `DELAYED`, `UNRESOLVED` (quarantine).
* `collector/session_correction.py`: dry-run-by-default `relabel` and `resolve`, with corroboration. Never overwrites a filed session.
* `collector/audit_dating.py`: the history audit and sighting seed.
* Both workflows now commit the new files. No new workflow, no secret, no deployment.
* `tests/test_session_integrity.py`: 23 tests, including the incident, the 90-minute margin, a source-confirmed session, corroboration, dry run, refusal and quarantine. A replay of the real downloads from 14 to 24 Dec reproduces every correctly filed session exactly and quarantines the 24 Dec download.

## Residual risks and next steps

* A source that lags with no earlier sighting of the late prices is still filed on timing alone. Close that with an independent secondary source for every session. Candidates: the NGX Daily Official List, or published market reports (breadth plus top gainers and losers). Their reuse terms must be checked first. `independent_checks.csv` is the input format a collector step would fill.
* `docs/prices.csv` still shows the latest download. Its `updated_at` is the download time, not a trading date. Google Sheets users should read the session files.
* A legitimate close identical to a snapshot 90 or more minutes earlier would be quarantined. That is the safe failure (a missing close, resolved by `resolve`).
