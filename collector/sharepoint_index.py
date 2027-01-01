"""
collector/sharepoint_index.py — Patch 53d

Primary discovery source: NGX's own document library.

doclib.ngxgroup.com is a SharePoint site whose REST API is anonymously
readable (verified from GitHub Actions, Sept 2026):

  GET /_api/web/GetFolderByServerRelativeUrl('/Financial_NewsDocs')/Files
      ?$select=Name,ServerRelativeUrl,TimeCreated
      &$filter=TimeCreated ge datetime'YYYY-01-01T00:00:00Z'
      &$top=5000&$skip=N

This enumerates every file NGX has uploaded since the given date, straight
from the source. Aggregators (AbokiForex, NaijaTicker, TRW) only expose
recent filings; this exposes all of them.

Behaviour per run:
- Fetch all files created since 1 January of the previous year, paging by
  5000 (verified to work).
- Keep filenames that look dividend-related.
- Drop anything already in the archive or strongly irrelevant.
- Order so dedicated dividend / corporate-action announcements come first,
  then by document number ascending, because discover.py caps new PDFs per
  run and the parser processes them in that order.

The parser, reconciliation, integrity gate and publication rules are
unchanged. This module only supplies URLs.
"""

from __future__ import annotations

import re
import time
from datetime import date
from difflib import SequenceMatcher

import requests

BASE = "https://doclib.ngxgroup.com"
FOLDER = "/Financial_NewsDocs"
API = f"{BASE}/_api/web/GetFolderByServerRelativeUrl('{FOLDER}')/Files"

HEADERS = {
    "Accept": "application/json;odata=verbose",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
}

PAGE = 5000
MAX_PAGES = 10          # 50,000 files — library is ~30,000 today
TIMEOUT = (10, 90)

NUM_RE = re.compile(r"^(\d{3,6})_")

# NGX filenames: <number>_<COMPANY>-<TITLE>_CORPORATE_ACTIONS_<MONTH>_<YEAR>.pdf
# The trailing "_CORPORATE_ACTIONS_..." is a *category* present on almost every
# filing, so it must be stripped before judging relevance.
CATEGORY_SUFFIX_RE = re.compile(r"_?CORPORATE[_ ]ACTIONS?[_ ][A-Z]+[_ ]20\d\d(?:\.pdf)?$", re.I)

# Titles that are dividend events or contain the dividend decision.
TIER1_RE = re.compile(
    r"DIVIDEND|DISTRIBUTION|UNIT[_ ]?HOLDER|NIDF|NGX[_ ]NOTIFICATION|QUALIFICATION|"
    r"CORPORATE[_ ]ACTIONS?[_ ]ANNOUNCEMENT|CORPORATE[_ ]ACTION[_ ](?:FY|20\d\d|\d{4})|"
    r"CORPORATE[_ ]ACTIONS?$|CORPORATE[_ ]ACTIONS?[_ ]FOR[_ ]|REAL[_ ]ESTATE[_ ]INVESTMENT[_ ]TRUST",
    re.I,
)
TIER2_RE = re.compile(
    r"NOTICES?[_ ]OF[_ ]ANNUAL[_ ]GENERAL|AGM[_ ]RESOLUTION|RESOLUTIONS?[_ ]PASSED|RESOLUTIONS?[_ ](?:OF|AT)|OUTCOME[_ ]OF|"
    r"NOTICE[_ ]OF[_ ]DECISION|POST[_ ]BOARD|BOARD[_ ]APPROVAL|"
    # A changed, postponed or cancelled meeting usually moves the dividend payment date, and its title rarely says "dividend".
    r"(?:CHANGE|RE-?SCHEDUL\w*?|POSTPONE\w*?|ADJOURN\w*?|REVISED|AMENDED|CANCEL\w*?)[A-Z_ ]*?[_ ](?:AGM|ANNUAL[_ ]GENERAL)|"
    r"(?:AGM|GENERAL[_ ]MEETING)[A-Z_ ]*?[_ ](?:CHANGE|RE-?SCHEDUL|POSTPONE|ADJOURN|REVISED|AMENDED|CANCEL)|"
    # Generic "ANNOUNCEMENT" titles (Zenith, GTCO use these for dividends and
    # for everything else). Fetched after explicit dividend titles so they
    # never crowd out the budget; the parser discards the non-dividend ones.
    r"(?:^|[_ ])ANNOUNCEMENT(?:$|[_ ])",
    re.I,
)
# Titles that only say "a company notice": corporate action(s) in any wording or spelling, a plain corporate disclosure, the closing of the register, a meeting. They are read after the explicit ones, and the paper itself decides.
TIER3_RE = re.compile(r"COR?P\w{3,7}[_ ]+A[A-Z]{1,2}TIONS?(?:$|[^A-Z])|CORPORATE[_ ](?:DISCLOSURE|INFORMATION|ANN?OUN?CEMENT)|CLOSURE[_ ]OF[_ ](?:THE[_ ])?REGISTER|(?:^|[^A-Z])AGM(?:$|[^A-Z])|GENERAL[_ ]MEETING", re.I)
# Never dividend events, whatever the category says.
NEGATIVE_RE = re.compile(
    r"BOARD[_ ]CHANGE|TRADING[_ ]SYMBOL|CLOSED?[_ ]PERIOD|RECONSTRUCTION|APPOINTMENT|"
    r"RESIGNATION|RETIREMENT|UNCLAIMED|TENDER[_ ]OFFER|GOVERNANCE|INSIDER|DEALING|"
    r"VOTING|LITIGATION|CHANGE[_ ]OF[_ ]NAME|BOARD[_ ]MEETING|NOTICE[_ ]OF[_ ]BOARD|"
    r"SUSTAINABILITY|COMPLAINT|WHISTLE|RIGHTS[_ ]ISSUE|BONUS[_ ]ISSUE|SHARE[_ ]BUY|"
    r"CAPITAL[_ ]MARKETS[_ ]DAY|PRESS[_ ]RELEASE|EARNINGS|FINANCIAL[_ ]STATEMENT|QUARTER",
    re.I,
)


# The only kinds of paper that are not opened as notices. Everything else is, last in the queue: a filter that has to recognise a dividend by its title misses every title nobody thought of.
# Accounts are left to the step that reads accounts (accounts_evidence); the others never announce a dividend.
RULED_OUT_RE = re.compile(
    r"FINANCIAL[_ ]+STATEMENT|FINANCIALSTATEMENT|ANNUAL[_ ]+REPORT|(?:^|[^A-Z])U?AFS(?:$|[^A-Z])|(?:^|[^A-Z])UFS(?:$|[^A-Z])|UNAUDITED|AUDITED[_ ]+(?:ACCOUNT|RESULT|IFRS|CONSOLIDATED|FINANCIAL|ANNUAL)|QUARTER[_ ]+\d[_ ]*-?[_ ]*FINANCIAL|FORECAST|"
    r"INSIDER|SHARE[_ ]+DEALING|DEALING[S]?[_ ]+IN|DIRECTOR'?S?[_ ]+DEALING|CLOSED?[_ ]+PERIOD|NOTICES?[_ ]+OF[_ ]+(?:BOARD|COMPLETION)|SHAREHOLDING|FREE[_ ]+FLOAT|APPOINTMENT|RESIGNATION|RETIREMENT|BOARD[_ ]+CHANGE|CHANGE[_ ]+OF[_ ]+NAME|"
    r"TRADING[_ ]+SYMBOL|COMMERCIAL[_ ]+PAPER|VOTING|GOVERNANCE|SUSTAINABILITY|WHISTLE|COMPLAINT|LITIGATION|RIGHTS?[_ ]+ISSUE|TENDER[_ ]+OFFER|SHARE[_ ]+BUY|CREDIT[_ ]+RATING|CAPITAL[_ ]MARKETS[_ ]DAY|NCCG|^CIRCULAR",
    re.I,
)
# A release about the accounts is not the accounts: it is where the board says what it pays.
RELEASE_RE = re.compile(r"(?:PRESS|EARNINGS?|RESULTS?)[_ ]+(?:RELEASE|STATEMENT|ANNOUN?C)", re.I)


def _ruled_out(name: str) -> bool:
    bare = CATEGORY_SUFFIX_RE.sub("", re.sub(r"\.pdf$", "", name or "", flags=re.I))
    return bool(RULED_OUT_RE.search(bare)) and not RELEASE_RE.search(bare)


def _title_of(name: str) -> str:
    base = re.sub(r"\.pdf$", "", name or "", flags=re.I)
    base = CATEGORY_SUFFIX_RE.sub("", base)
    # drop the leading "<number>_" and the company part before the first "-"
    base = re.sub(r"^\d{3,6}_", "", base)
    if "-" in base:
        base = base.split("-", 1)[1]
    return base.strip("_ -")


def says_nothing(name: str, title: str) -> bool:
    """A notice in the corporate-actions category whose title is empty or only repeats the company's own name ("X PLC-X PLC"). Nothing in it rules a dividend out, so the paper has to be opened."""
    if not CATEGORY_SUFFIX_RE.search(re.sub(r"\.pdf$", "", name or "", flags=re.I)):
        return False
    company = re.sub(r"^\d{3,6}_", "", name).split("-", 1)[0]
    words = lambda s: set(re.findall(r"[A-Z0-9]+", s.upper())) - {"PLC", "LIMITED", "LTD", "NIGERIA"}
    flat = lambda s: "".join(sorted(words(s)))
    return not words(title) - words(company) or SequenceMatcher(None, flat(title), flat(company)).ratio() >= 0.85      # also when the name is misspelt


def _tier(name: str):
    """0 = dividend title, 1 = may hold the decision, 2 = the title says nothing either way: opened last, None = a kind of paper that never announces one."""
    title = _title_of(name)
    hay = title if title else name
    if NEGATIVE_RE.search(hay) and not re.search(r"DIVIDEND|DISTRIBUTION", hay, re.I):
        return None if _ruled_out(name) else 2
    if TIER1_RE.search(hay):
        return 0
    if TIER2_RE.search(hay) or TIER3_RE.search(hay) or says_nothing(name, title):
        return 1
    return None if _ruled_out(name) else 2


def _since_iso() -> str:
    """1 January of the previous year — catches late declarations paying in the new year."""
    return f"{date.today().year - 1}-01-01T00:00:00Z"


def _to_url(server_relative: str) -> str:
    """
    Build the public URL from ServerRelativeUrl. Only spaces are encoded so
    the result matches the URL form already used across the archive
    (aggregators leave parentheses and commas unencoded).
    """
    path = (server_relative or "").strip()
    if not path.startswith("/"):
        path = "/" + path
    return BASE + path.replace(" ", "%20")


def _doc_number(name: str) -> int:
    m = NUM_RE.match(name or "")
    return int(m.group(1)) if m else -1  # unnumbered files sort last (descending order)


# NGX keeps some fund distribution announcements (for example NIDF) in a second library on a sub-site. It is readable the same way,
# but only through the sub-site's own API root. Titles there follow no pattern, so the same rule applies: everything is opened except the kinds that never announce one.
ALT_WEB = "/Listings-site/corporate-disclosure-site"
ALT_FOLDER = ALT_WEB + "/Documents"
SOURCES = ((FOLDER, "", False), (ALT_FOLDER, ALT_WEB, True))


def _fetch_page(session: requests.Session, since: str, skip: int, folder: str = FOLDER, web: str = ""):
    api = f"{BASE}{web}/_api/web/GetFolderByServerRelativeUrl('{folder}')/Files"
    url = (
        f"{api}?$select=Name,ServerRelativeUrl,TimeCreated"
        f"&$filter=TimeCreated ge datetime'{since}'"
        f"&$top={PAGE}&$skip={skip}"
    )
    r = session.get(url, headers=HEADERS, timeout=TIMEOUT)
    if r.status_code != 200:
        return None, r.status_code
    try:
        return r.json().get("d", {}).get("results", []), 200
    except Exception:
        return None, r.status_code


def discover_from_sharepoint(known: set, debug: dict, started: float) -> list:
    """
    Patch 51 — enumerate NGX's document library directly.
    Returns [{"url","title","source"}] for new dividend-looking files.
    """
    dbg = {
        "since": _since_iso(),
        "pages": 0,
        "files_seen": 0,
        "dividend_like": 0,
        "already_known": 0,
        "irrelevant": 0,
        "new_pdfs": 0,
        "errors": [],
    }
    print(f"[SharePoint] Enumerating {FOLDER} since {dbg['since']}", flush=True)

    # Local import to avoid a circular import at module load.
    from .discover import _looks_strongly_irrelevant, _title_from_url

    candidates = []
    try:
        for folder, web, only_dedicated in SOURCES:
          with requests.Session() as s:
            skip = 0
            for _ in range(MAX_PAGES):
                if time.monotonic() - started > 150:
                    dbg["errors"].append("time budget reached during paging")
                    break
                rows, status = _fetch_page(s, "2024-01-01T00:00:00Z" if only_dedicated else dbg["since"], skip, folder, web)
                if rows is None:
                    dbg["errors"].append(f"HTTP {status} at skip={skip} in {folder}")
                    break
                dbg["pages"] += 1
                dbg["files_seen"] += len(rows)

                for row in rows:
                    name = row.get("Name") or ""
                    if not name.lower().endswith(".pdf"):
                        continue
                    tier = _tier(name)
                    if tier is None:
                        continue
                    dbg["dividend_like"] += 1

                    url = _to_url(row.get("ServerRelativeUrl") or f"{FOLDER}/{name}")
                    if url in known:
                        dbg["already_known"] += 1
                        continue
                    title = _title_from_url(url)
                    if _looks_strongly_irrelevant(title, url):
                        dbg["irrelevant"] += 1
                        continue
                    candidates.append((name, url, title, row.get("TimeCreated") or "", tier))

                if len(rows) < PAGE:
                    break
                skip += PAGE
    except Exception as exc:
        dbg["errors"].append(repr(exc))

    # Tier-1 names first, then newest upload first (TimeCreated, ISO string),
    # so unnumbered filings such as NIDF_Q1_2026_... are ordered correctly.
    candidates.sort(key=lambda c: c[3], reverse=True)   # newest upload first
    candidates.sort(key=lambda c: c[4])                 # stable: dividend titles before resolutions

    found = []
    for name, url, title, _created, _tier_no in candidates:
        found.append({"url": url, "title": title, "source": "sharepoint_index"})
        known.add(url)

    dbg["new_pdfs"] = len(found)
    debug["sharepoint_index"] = dbg
    print(
        f"[SharePoint] files_seen={dbg['files_seen']} dividend_like={dbg['dividend_like']} "
        f"known={dbg['already_known']} irrelevant={dbg['irrelevant']} new={len(found)}",
        flush=True,
    )
    for name, _, _, _, _ in candidates[:8]:
        print(f"[SharePoint]   {name[:85]}", flush=True)
    return found
