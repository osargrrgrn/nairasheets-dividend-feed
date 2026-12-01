"""
What the Google Sheet relies on, checked on the published files.

The sheet reads docs/prices.csv, docs/price_history.csv and docs/price_sparkline.csv with IMPORTDATA. Its formulas
are not in this repository, so this pins the SHAPE those formulas can depend on: header names and order, one row
per ticker per date, plain numbers, ISO dates, nothing added or reordered. New files (price_sessions.csv,
price_flags.csv) are extra files the sheet does not import.
"""
import csv
import math
from datetime import date
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def rows(name):
    with (DOCS / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.reader(fh))


def test_prices_csv_shape_is_unchanged():
    r = rows("prices.csv")
    assert r[0] == ["ticker", "company", "price", "updated_at"]
    assert all(len(x) == len(r[0]) for x in r[1:])


def test_price_history_is_date_ticker_close_one_row_per_pair():
    r = rows("price_history.csv")
    assert r[0] == ["date", "ticker", "close"]
    seen = set()
    for d, t, c in r[1:]:
        date.fromisoformat(d)
        assert math.isfinite(float(c)) and float(c) > 0
        assert (d, t) not in seen
        seen.add((d, t))
    keys = [(x[0], x[1]) for x in r[1:]]
    assert keys == sorted(keys), "rows stay sorted by date then ticker, as before"


def test_sparkline_is_ticker_then_iso_dates_oldest_first_matching_the_history():
    r = rows("price_sparkline.csv")
    head = r[0]
    assert head[0] == "ticker" and len(head) <= 91
    dates = head[1:]
    assert dates == sorted(dates) and all(date.fromisoformat(d) for d in dates)
    assert all(len(x) == len(head) for x in r[1:])
    hist = {}
    for d, t, c in rows("price_history.csv")[1:]:
        hist[(d, t)] = float(c)
    for x in r[1:]:
        t, last = x[0], ""
        for d, cell in zip(dates, x[1:]):
            if (d, t) in hist:
                last = hist[(d, t)]               # a day with no row carries the previous close forward, as before
            assert cell == "" if last == "" else float(cell) == last, (t, d)
    assert set(dates) <= {d for d, _t in hist}


def test_every_session_the_sparkline_shows_is_a_real_filed_session():
    sessions = {x[0]: x for x in rows("price_sessions.csv")[1:]}
    for d in rows("price_sparkline.csv")[0][1:]:
        assert d in sessions, d
