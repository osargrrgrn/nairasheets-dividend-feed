from collector.run import _apply_known_dates

KNOWN = {"GTCO": [{"dividend_per_share": 11.76, "currency": "NGN", "type": "final", "qualification_date": "2026-04-15", "payment_date": "2026-04-24"}]}

def row(**k):
    r = dict(ticker="GTCO", dividend_per_share=11.76, currency="NGN", qualification_date="", payment_date="", source_title="46540 GTCO CORPORATE ANNOUNCEMENT CORPORATE ACTIONS APRIL 2026")
    r.update(k); return r

def test_same_period_fill_is_marked_unverified():
    rep = {}
    r = _apply_known_dates([row()], KNOWN, rep)[0]
    assert r["qualification_date"] == "2026-04-15" and r["confidence"] == "review" and len(r["unverified"]) == 2
    assert rep["events_filled"] == 1

def test_other_financial_year_is_never_borrowed():
    rep = {}
    r = _apply_known_dates([row(source_title="43658 GTCO CORPORATE ACTIONS APRIL 2025")], KNOWN, rep)[0]
    assert r["qualification_date"] == "" and rep["rejected_other_period"] == 1

def test_document_date_is_never_overwritten_but_conflict_is_counted():
    rep = {}
    r = _apply_known_dates([row(qualification_date="2026-04-13", payment_date="2026-04-28")], KNOWN, rep)[0]
    assert (r["qualification_date"], r["payment_date"]) == ("2026-04-13", "2026-04-28") and rep["conflicts"] == 2 and rep["events_filled"] == 0

def test_ambiguous_entries_fill_nothing():
    rep = {}
    k = {"GTCO": KNOWN["GTCO"] + [dict(KNOWN["GTCO"][0], qualification_date="2026-04-16")]}
    r = _apply_known_dates([row()], k, rep)[0]
    assert r["qualification_date"] == "" and rep["ambiguous"] == 1
