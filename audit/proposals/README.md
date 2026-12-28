# AssetMeter • 3.8.5 proposal audit
Local review package for nairasheets-dividend-feed PR 7 at 00a93d288c7a44530d54c190c7e7b8a24a778b51. Extract from the repository root. All paths are additions. Existing dependencies suffice. No workflow, app, production feed or database writes are included.

## Checks
Run from the root with repository dependencies installed.

    python -m unittest discover -s tests -p test_proposal_audit.py
    python -m collector.check_coverage audit/dividend-integrity-3.8.4/dividends.corrected.csv > comparison.csv
    python -m collector.proposal_audit sample-manifest.json new-report.json

The coverage command deliberately exits 1 while any reference event is missing or inconsistent. It reserves exact matches before pairing events on ticker and either date. It ignores extras, so a passing run still requires duplicate and source review. The sample uses the historical benchmark for 12 instruments through 27 Dec 2026. Never use its values as parser inputs or automatic corrections.

The last command is optional and requires NGX access. Supply a small JSON list of trusted notices selected from disclosure_archive.json, each with url, title and optionally ticker. Only direct HTTPS doclib.ngxgroup.com PDF URLs are eligible. Use a new output name. The runner downloads each supplied item once per occurrence. It creates a review record on read or parser failure. Discovery upstream of the manifest is outside this test. No new services are required.

## Decisions
proposed_preview is an internal preview candidate only. Keep income false. Show unknown dates as To be announced only when explicitly indicated. Keep approximate and deadline qualifiers visible. Do not show investor-specific entitlement without a verified register date and eligible holding. All other outcomes require review. The check compares the parser with explicit wording from the same document. It does not independently authenticate a filing or verify shareholder approval. Groups and revision warnings operate within one supplied batch. Before release, reconcile earlier revisions across batches, verify issuer, share class and payment terms, and exercise the app separately. Avoid dismissing the queue solely because a payment date passes.

## Recorded results
The archived gaps.csv checks 54 primary schedules against the unchanged 195-event draft. 34 match exactly, 17 are absent and 3 differ. Review GTCO holder class and amount, the Okomu postponement and Wema qualification date. Retain both PRESCO periods when dates coincide.

replay.csv compares the existing parser and shadow extractor on the same 37 readable first-source text extracts obtained through web document retrieval. Baseline 27 exact, shadow 36 exact. The original Okomu notice says 18 November 2024. The subsequent notice changed that to 21 November. The first-source test does not supply that revision. Another 17 sources lacked usable extracts in this run. Blank issues in this file indicate field checks only, before batch and current-date checks. Historical events do not belong in the upcoming list.

These are development examples used to refine the rules. Raw PDFs, OCR quality, live discovery, real-time delivery and out-of-sample accuracy remain untested. No filing text is bundled. The focused tests use synthetic examples. Run the existing full regression suite and a fresh blind sample before considering adoption.
