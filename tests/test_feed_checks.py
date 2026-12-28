from collector.feed_checks import check

def row(**k):
    base = dict(event_id="a", ticker="X", dividend_per_share="1", currency="NGN", dividend_type="final", qualification_date="2025-01-01",
                payment_date="2025-02-01", status="proposed", source_url="https://x/1.pdf", source_title="X DIVIDEND ANNOUNCEMENT")
    base.update(k); return base

def codes(rows): return {c for c, _, _ in check(rows)}

def test_duplicate_credit_and_conflicts():
    assert "same_dates_same_amount_duplicate" in codes([row(event_id="a"), row(event_id="b", source_url="https://x/2.pdf")])
    assert "same_dates_different_amounts" in codes([row(event_id="a"), row(event_id="b", dividend_per_share="2")])
    assert "same_amount_and_type_within_120_days" in codes([row(event_id="a"), row(event_id="b", qualification_date="2025-03-01", payment_date="2025-03-20")])

def test_currency_cancel_and_stale_links():
    assert "non_ngn_currency" in codes([row(currency="USD")])
    assert "foreign_issuer_amount_labelled_ngn" in codes([row(ticker="AIRTELAFRI")])
    assert "payment_before_qualification" in codes([row(payment_date="2024-12-01")])
    assert "one_source_feeds_several_events" in codes([row(event_id="a"), row(event_id="b", qualification_date="2026-01-01", payment_date="2026-02-01")])
    assert "source_title_not_about_dividends" in codes([row(source_title="AIRTEL MONEY OFFER PRICE")])
    assert codes([row()]) == set()
