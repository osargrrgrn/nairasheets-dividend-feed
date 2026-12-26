# 23 and 24 Dec 2026: correction of the mis-dated session (Pass 3.7B)

Status: prepared on the draft branch only. Not published to main.

## What was wrong
The session filed as 24 Dec held the 23 Dec close (see `2026-12-24-price-dating-investigation.md`). The source page showed the 23 Dec close until after the 24 Dec session ended, and the true 24 Dec close first appeared in the download of 25 Dec 12:37 UTC (Christmas Day, market closed).

## What the correction does (one step, `python -m collector.session_correction correct-pair ... --apply`)
- Moves the wrongly filed prices to session 23 Dec (status DELAYED).
- Files the true 24 Dec close from the 25 Dec 12:37 UTC download (status CORRECTED).
- Keeps the original filing in `audit/corrections/` and the raw downloads in `audit/raw-downloads/`.
- Rebuilds the sparkline, session list and manifest, and logs both changes in `docs/price_flags.csv`.

## Evidence
- 23 Dec: breadth 33/15 matches published; 11 of 11 named moves match.
- 24 Dec: breadth 36/8/102 matches published (Vanguard, Nairametrics, Daily Trust, Gazette); 10 of 10 named closes or moves match. All 146 tickers are present in 22, 23 and 24 Dec.
- Per-ticker table: `2026-12-25-reconciliation.csv`.
- The three 25 Dec downloads (12:37, 13:51, 15:04 UTC) hold identical prices.

## Calendar
25 Dec and 28 Dec are marked confirmed in `data/ngx_calendar.json` on this branch. Source: the NGX trading calendar as reported by CrispNG, plus FMDQ's 2026 holiday list. No NGX notice was read directly, so this is secondary evidence. Without it the live collector rejected the 25 Dec download ("prices moved on an unconfirmed holiday").

## App check
`scripts/correction_accept_e2e.py` in the app repo uses these real files: an install holding the wrong 24 Dec accepts the correction, a lagging cache is refused, offline and reload keep the corrected prices, and a fresh install accepts it.

## Not done
Nothing was published to main. Publishing needs review, then one commit of the files listed above.
