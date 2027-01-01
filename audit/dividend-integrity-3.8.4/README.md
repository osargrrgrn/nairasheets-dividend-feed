# Dividend Integrity Audit, Pass 3.8.4

Status: DRAFT. `docs/dividends.csv` is not changed. The corrected feed is `dividends.corrected.csv` in this folder. Nothing is published by merging.

## Root causes found

1. **Vitafoam N5.30 became N1.30 by candidate scoring, not OCR.** Document 48550 is a 113-page annual report with a normal text layer (OCR not used). It contains the parent's N5.30 notice and, in the notes, subsidiary dividends ("N1.30 per share ... proposed by Vitavisco Nigeria Limited"). The scorer picked the sentence with the most keywords nearby (N1.30, score 172) over the real notice (157). Fixed: another company's dividend is excluded, and two competing amounts close in score are flagged as unverified.
2. **GTCO 2025 had no amount of its own.** Document 43658 is a scan. OCR printed the naira sign as 8 ("87.03"), so no amount was found, and the record borrowed N8.1176 from the April 2026 exchange-rate notice. Fixed: the OCR repair gives N7.03, marked unverified; the 2026 notice can no longer lend its amount to a 2025 row.
3. **BUA Foods FY2024 N13 took the FY2025 N28 dates.** Document 44108 writes "21 st August 2025" and "11 th September 2025"; the date parser missed split ordinals, so the row borrowed 4 Jun and 15 Jul 2026 from the other dividend. Fixed in `normalize_ngx_dividend_text`.
4. **AIICO FY2024 7 kobo took the FY2025 12 kobo dates.** Document 44170 has no dates at all. The row borrowed 27 May and 5 Jun 2026. Fixed by the financial-year guard; the row is removed from the corrected feed until its own 2025 dates are read.
5. **Vitafoam historical hundredfold pairs (0.0156 and 1.56, 0.0105 and 1.05).** The notices say "N1.56kobo" and "N1.05kobo": a naira sign, a decimal point and a stray "kobo". One parse read it as 1.56 kobo. Fixed: read as naira and flagged unverified.
6. **The borrowed-amount safeguard was undone.** `enrich_from_pending` set `review`, then `refresh_confidence` promoted any complete record to `high`. Fixed with persistent field-level provenance (`unverified`): `refresh_confidence`, the publish gate and the pending file all honour it, and the pending queue stores it across runs. Tests cover the whole chain.
7. **A 45-day window was the only identity test.** Now a dividend joins a series only with the same amount (a revised date) or a filing that says it is amended or revised. Different amounts close in time stay separate and are listed in `dividend_collisions.csv`. The registry runs inside `collector.run` on every run (`collector/series_gate.py`) and keeps one active revision per series; removed rows are listed in `dividend_superseded.csv`. Repeated runs change nothing (tested).

## Demo portfolio (as of 26 Dec 2026, application engine)

| Stage | Dividend income counted |
|---|---|
| Original | N138,820.74 |
| After 3.8.3 Stanbic and other corrections | N135,220.74 |
| After 3.8.4 (GTCO N7.03, duplicate and re-dated rows removed) | **N133,263.06** |

GTCO 2025 pays N12,654 for 2,000 shares (it was N14,611.68). Total overstatement found: N5,557.68. `demo_reconciliation_before.csv` and `demo_reconciliation_after.csv` list every event.

## Counts for the corrected feed

| | Events |
|---|---|
| Events in the original feed | 204 |
| Amended (amount, dates or source) | 13 |
| Reassigned to another instrument | 1 |
| Removed as wrong or duplicate (reviewed) | 4 |
| Removed by the identity gate as duplicates or re-dated rows | 5 |
| Events in the corrected feed | 195 |
| Read from the original notice text by me or by ChatGPT, matching the corrected value | 9 |
| Flagged for a person to check (see `audit_findings.csv`, `dividend_collisions.csv`) | 38 |
| Not yet checked against a primary source | 148 |

"Not yet checked" means only the automatic checks ran on them. They are not known to be wrong.
