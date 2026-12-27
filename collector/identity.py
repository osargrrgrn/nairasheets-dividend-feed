"""Stable dividend identities with revision history.

event_id is a content hash, so it changes whenever an amount or date is corrected. A series_id names the dividend itself and never changes.
It is assigned once, stored in docs/dividend_series.csv and never recomputed from the event's fields.

Rules
- A ticker that was renamed (WAPCO to HBMNG) maps to one canonical instrument, so a rename does not split a series.
- A new event joins an existing series when it has the same event_id, or the same canonical instrument and compatible type and its payment or
  qualification date is within WINDOW_DAYS of the series' latest revision AND either the amount is the same (a revised date) or the filing
  says it is amended/revised/corrected (an amended amount). Nearness alone is never enough: two different amounts close in time stay separate
  series and are listed as collisions for review.
- Otherwise it starts a new series. Two interims in one year are two series, because their payments are far apart.
- Revisions are appended, never edited. An older revision records superseded_by and the reason.
"""
import csv, hashlib, os, re
from datetime import date

WINDOW_DAYS = 45
FIELDS = ["series_id", "revision", "event_id", "ticker", "canonical_ticker", "dividend_per_share", "dividend_type", "status",
          "qualification_date", "payment_date", "source_url", "recorded_on", "superseded_by", "reason"]
GENERIC = {"", "dividend", "distribution"}

def _d(s):
    try: return date.fromisoformat(s)
    except Exception: return None

def canonical(ticker, renames=None):
    t = (ticker or "").upper().strip()
    seen = set()
    while renames and t in renames and t not in seen:
        seen.add(t); t = renames[t]
    return t

def _compatible(a, b):
    a, b = (a or "").lower(), (b or "").lower()
    return a == b or a in GENERIC or b in GENERIC

def _near(a, b):
    da, db = _d(a), _d(b)
    return bool(da and db and abs((da - db).days) <= WINDOW_DAYS)

AMEND_WORDS = re.compile(r"\b(amended|revised|corrected|correction|supersed\w*|replac\w*)\b", re.I)

def _same_amount(a, b):
    try: a, b = float(a), float(b)
    except Exception: return False
    return a > 0 and b > 0 and abs(a - b) <= max(0.0001, 0.001 * max(a, b))

def _amends(ev):
    return bool(AMEND_WORDS.search((ev.get("source_title") or "") + " " + (ev.get("source_url") or "").rsplit("/", 1)[-1].replace("_", " ")))

def _new_id(canon, ordinal_key):
    return "S" + hashlib.sha1(f"{canon}|{ordinal_key}".encode()).hexdigest()[:12]

class Registry:
    def __init__(self, rows=None, renames=None):
        self.rows = [dict(r) for r in (rows or [])]
        self.renames = renames or {}

    @classmethod
    def load(cls, path, renames=None):
        rows = list(csv.DictReader(open(path, encoding="utf-8-sig"))) if os.path.exists(path) else []
        return cls(rows, renames)

    def save(self, path):
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(self.rows)

    def _latest(self, sid):
        revs = [r for r in self.rows if r["series_id"] == sid]
        return max(revs, key=lambda r: int(r["revision"]))

    def series_for_event(self, event_id):
        for r in self.rows:
            if r["event_id"] == event_id: return r["series_id"]
        return None

    def find_series(self, ev):
        c = canonical(ev["ticker"], self.renames)
        for sid in dict.fromkeys(r["series_id"] for r in self.rows if r["canonical_ticker"] == c):
            last = self._latest(sid)
            if last["superseded_by"] == "withdrawn": continue
            if _compatible(last["dividend_type"], ev.get("dividend_type")) and (_same_amount(last["dividend_per_share"], ev["dividend_per_share"]) or _amends(ev)) and (_near(last["payment_date"], ev["payment_date"]) or _near(last["qualification_date"], ev.get("qualification_date", ""))):
                return sid
        return None

    def record(self, ev, today="", reason="", series_id=None):
        """Add an event. Returns (series_id, revision). Re-recording an event already present changes nothing."""
        existing = self.series_for_event(ev["event_id"])
        if existing: return existing, int(next(r for r in self.rows if r["event_id"] == ev["event_id"])["revision"])
        sid = series_id or self.find_series(ev)
        c = canonical(ev["ticker"], self.renames)
        if sid is None:
            n = len({r["series_id"] for r in self.rows if r["canonical_ticker"] == c})
            sid = _new_id(c, f"{n}|{ev['event_id']}"); rev = 1
        else:
            last = self._latest(sid); rev = int(last["revision"]) + 1
            last["superseded_by"] = ev["event_id"]
            if not last.get("reason"): last["reason"] = reason or "amended amount or revised date"
        self.rows.append({"series_id": sid, "revision": str(rev), "event_id": ev["event_id"], "ticker": ev["ticker"], "canonical_ticker": c,
                          "dividend_per_share": ev["dividend_per_share"], "dividend_type": ev.get("dividend_type", ""), "status": ev.get("status", ""),
                          "qualification_date": ev.get("qualification_date", ""), "payment_date": ev["payment_date"], "source_url": ev.get("source_url", ""),
                          "recorded_on": today, "superseded_by": "", "reason": reason if rev == 1 else ""})
        return sid, rev

    def withdraw(self, event_id, reason):
        for r in self.rows:
            if r["event_id"] == event_id and not r["superseded_by"]:
                r["superseded_by"] = "withdrawn"; r["reason"] = reason; return True
        return False

    def history(self, sid):
        return sorted((r for r in self.rows if r["series_id"] == sid), key=lambda r: int(r["revision"]))
