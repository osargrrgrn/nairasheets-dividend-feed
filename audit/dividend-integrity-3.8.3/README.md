# Dividend Integrity Audit, Pass 3.8.3

Status: DRAFT. `docs/dividends.csv` is not changed in this branch. The corrected feed is in `dividends.corrected.csv` beside this file, so nothing is published by merging. To adopt it, run:

    python3 -m collector.apply_corrections docs/dividends.csv data/dividend_corrections.csv docs/dividends.csv docs/dividend_series.csv audit/dividend-integrity-3.8.3/before_after_changes.csv

## What was wrong

1. **Amounts written in words were not read.** Stanbic's AGM resolutions say "three hundred kobo" and "four hundred kobo". The parser found no amount, and the pipeline then borrowed an amount from a neighbouring row. That gave the wrong N1.50 (2025) and N2.00 (2026) rows, exactly half the true N3.00 and N4.00. Fixed in `collector/parse.py` (`normalize_number_words`). Borrowed amounts are now marked `review`.
2. **A fund notice took the operating company's ticker.** NGX document 43220 is the Stanbic IBTC ETF 30 distribution (N1.50 per unit). A ticker hint made it STANBIC. Fixed with `guard_ticker` in `collector/tickers.py`.
3. **Kobo and naira were mixed up** in other notices (see the table in `before_after_changes.csv`). Example: NGX Group "N1:30k" read as 30 kobo; Custodian final N2.50 stored as N0.50.
4. **A superseded payment date was kept.** Ikeja Hotel's 3 Aug 2026 row was replaced by the 24 Jul 2026 announcement for the same N0.30 dividend.

## Demo portfolio impact (engine run on the before and after snapshots, as of 24 Dec 2026)

| | Before | After |
|---|---|---|
| Dividend income counted | N138,820.74 | N135,220.74 |
| Declared part | N81,348.99 | N83,868.99 |
| Proposed part | N57,471.75 | N51,351.75 |

The N3,600 fall is: ETF 30 row removed from Stanbic (N1,080), wrong N1.50 and N2.00 Stanbic rows removed (N1,080 and N1,440), and the duplicate Ikeja row removed (N1,350 replaced by the same N1,350 on the correct date, so no change there). The two correct Stanbic finals (N2,160 and N2,880) were already counted as proposed and are now declared. The other 12 corrections change no demo income because the demo portfolio does not hold those stocks. Details: `demo_reconciliation_before.csv` and `demo_reconciliation_after.csv`.

## Evidence quality

Primary NGX text was read (in search excerpts, not full PDFs) for: 44116 (Stanbic 2025), 43329 (UCAP), 47549 (NGX Group), 47501, 47557 and 47700 (Unilever, United Capital, Custodian 2026), and the Fidelity AGM notice. Most other corrections rest on secondary sources (AfricanFinancials, StockAnalysis, news reports) and are marked `medium` in the confidence column. NGX documents 43220, 47068, 47543, 46549 and 47471 could not be opened directly in this pass. Their content comes from ChatGPT's reading and from news reports.

## Unresolved, not changed

- Ikeja Hotel `4fe3c386a227a29d` (15 kobo, pay 14 Aug 2026). Document 47543 approves FY2024 15 kobo and FY2025 30 kobo. A 15 kobo dividend was already paid on 1 Aug 2025. Unknown whether this is a second payment, a re-approval, or a dating error.
- Fidelity Bank 16 May 2024: a declared 0.60 final and a proposed 0.25 interim share one payment date. Cannot tell which is real.
- The other proposed rows (about 45) were screened by the automated audit (`audit_findings.csv`) but not each checked against a primary filing. A proposed row is a scheduled payment from a pre-payment announcement. It does not prove payment.
- Airtel Africa: five rows labelled NGN carry dollar-sized amounts (0.0238 to 0.0357). They are quarantined in the snapshot as USD. The labelling defect is in the feed rows. Not corrected, because no exchange rate is applied.

## Identity and revision history

`collector/identity.py` gives each dividend a `series_id` that never changes. A corrected amount or revised date adds a revision; the older revision records `superseded_by` and the reason. Two interims in one year are two series. A ticker rename (WAPCO to HBMNG) keeps one series. `dividend_series.csv` is the registry, with 190 series.
