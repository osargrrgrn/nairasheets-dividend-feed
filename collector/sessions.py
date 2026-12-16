"""
collector/sessions.py

Which NGX trading session does a set of downloaded prices belong to?

The price source (a scraped web page) gives no session date, only the moment
we downloaded it. So the session is worked out from the download time and the
NGX trading calendar, and it is never simply "the date of the download":

  * Trading hours depend on the date (see HOURS, Lagos time, WAT = UTC+1, no
    daylight saving). From Monday 27 April 2026 NGX trades 09:00-16:00 (NGX
    announcement "NGX expands trading window from 9:00 a.m. to 4:00 p.m.").
    Before that the collector's schedule is kept exactly as it was, so earlier
    sessions are assigned as they always were.
  * Closing prices count as available from CLOSE_PUBLISHED, a PROVISIONAL
    buffer after the close. It is our operating assumption, not an NGX
    statement of when closing prices are final. (The price source itself keeps
    refining a close for some hours: price_history.py REFINE_MAX_CHANGED.)
  * A download between that time on a trading day and the open of the next
    trading day holds the closing prices of the most recently COMPLETED
    session. A Tuesday 02:00 download is Monday's close; so is a Saturday
    download of Friday's.
  * A download during trading hours holds intraday prices. It is not a close.

Three different dates are kept apart:
  session date        the trading session the prices belong to (this module)
  last price change   when a ticker's number last moved (derived from history)
  last refresh        when the data was downloaded (prices.csv updated_at)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
CALENDAR_JSON = ROOT / "data" / "ngx_calendar.json"

LAGOS = ZoneInfo("Africa/Lagos")


@dataclass(frozen=True)
class Hours:
    """Trading hours in force from `since` (Lagos time). `published` is a provisional buffer after `close`, not an NGX guarantee."""

    since: date
    open: time
    close: time
    published: time


# Oldest first. The first row is the schedule this collector used before NGX extended the trading window; it is kept unchanged
# for every earlier date. (NGX's own earlier opening time was reported as 09:30; the collector never ran between 09:30 and 10:00, so
# keeping 10:00 changes no recorded session.)
HOURS = (
    Hours(date.min, time(10, 0), time(14, 30), time(15, 0)),
    Hours(date(2026, 4, 27), time(9, 0), time(16, 0), time(16, 30)),
)


def hours_on(d: date) -> Hours:
    """The trading hours that applied on trading day `d`."""
    current = HOURS[0]
    for h in HOURS:
        if h.since <= d:
            current = h
    return current


# The hours in force today, for messages and tools that only need "now".
OPEN, CLOSE, CLOSE_PUBLISHED = (HOURS[-1].open, HOURS[-1].close, HOURS[-1].published)


class Calendar:
    def __init__(self, closed: dict, covers=(), confirmed=None):
        self.closed = dict(closed)          # iso date -> name
        self.covers = {str(y) for y in covers}
        # iso date -> True when an NGX notice or federal declaration confirms the closure; absent = confirmed
        self.confirmed = {k: True for k in self.closed} if confirmed is None else dict(confirmed)

    @classmethod
    def load(cls, path: Path = CALENDAR_JSON) -> "Calendar":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = raw.get("closed", [])
        return cls({r["date"]: r["name"] for r in rows}, raw.get("covers", []), {r["date"]: bool(r.get("confirmed", False)) for r in rows})

    def is_unconfirmed(self, d: date) -> bool:
        return d.isoformat() in self.closed and not self.confirmed.get(d.isoformat(), False)

    def covered(self, d: date) -> bool:
        """False for a year the calendar does not list: only weekends are known there."""
        return str(d.year) in self.covers

    def is_trading_day(self, d: date) -> bool:
        return d.weekday() < 5 and d.isoformat() not in self.closed

    def previous_trading_day(self, d: date) -> date:
        """The latest trading day strictly before d."""
        d = d - timedelta(days=1)
        while not self.is_trading_day(d):
            d -= timedelta(days=1)
        return d

    def next_trading_day(self, d: date) -> date:
        d = d + timedelta(days=1)
        while not self.is_trading_day(d):
            d += timedelta(days=1)
        return d


@dataclass(frozen=True)
class Assignment:
    kind: str                 # 'CLOSE' | 'INTRADAY'
    session: date             # the session the prices belong to (for INTRADAY: the session in progress)
    reason: str
    calendar_gap: bool = False
    # non-empty when the session depends on a holiday that is only estimated, or on a year the calendar does not list
    uncertain: str = ""
    # True when the download itself falls on an unconfirmed holiday: if prices moved, the market may really have traded
    on_unconfirmed_holiday: bool = False
    # True when the download falls on any listed holiday (confirmed or not): the market was not trading, so prices that moved are not a new session
    on_holiday: bool = False


def assign_session(downloaded_at: datetime, cal: Calendar) -> Assignment:
    """Work out which session a download belongs to from when it was made."""
    if downloaded_at.tzinfo is None:
        downloaded_at = downloaded_at.replace(tzinfo=timezone.utc)
    local = downloaded_at.astimezone(LAGOS)
    d, t = local.date(), local.time()
    gap = not cal.covered(d)

    def previous():
        """Previous trading day, and the unconfirmed holidays that had to be stepped over to find it."""
        x, notes = d, []
        while True:
            x -= timedelta(days=1)
            if cal.is_trading_day(x):
                return x, notes
            if cal.is_unconfirmed(x):
                notes.append(f"{x.isoformat()} {cal.closed[x.isoformat()]}")

    def uncertain(extra=()):
        bits = []
        if gap:
            bits.append(f"year {d.year} is not in the calendar (weekends only)")
        bits += [f"assumes {n} was a holiday (unconfirmed)" for n in extra]
        return "; ".join(bits)

    if cal.is_trading_day(d):
        hrs = hours_on(d)
        if t < hrs.open:
            prev, notes = previous()
            return Assignment("CLOSE", prev, f"before the {hrs.open:%H:%M} open on a trading day: last completed session", gap, uncertain(notes))
        if t < hrs.published:
            return Assignment("INTRADAY", d, "during trading, or before closing prices are final: not a close", gap, uncertain())
        return Assignment("CLOSE", d, "after the close on a trading day", gap, uncertain())
    prev, notes = previous()
    here = []
    on_unconfirmed = cal.is_unconfirmed(d)
    if on_unconfirmed:
        here.append(f"{d.isoformat()} {cal.closed[d.isoformat()]}")
    why = cal.closed.get(d.isoformat(), "weekend")
    return Assignment("CLOSE", prev, f"market closed ({why}): last completed session", gap, uncertain(here + notes), on_unconfirmed, d.isoformat() in cal.closed)


def parse_stamp(text: str) -> datetime | None:
    """'2026-11-30 22:25 UTC' -> aware datetime; None if it cannot be read."""
    s = (text or "").strip()
    if s.endswith("UTC"):
        s = s[:-3].strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None
