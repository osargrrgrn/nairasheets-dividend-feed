"""Step 3 of the share-action collector: from the readings of a run to a draft list of actions and a coverage table. Writes review files only; nothing the
app or the feed uses.

    python -m collector.share_action_build <run log> <output folder>
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from .share_action_record import apply, from_history, name_by_count, stage, with_accounts
from .share_actions import OFFICIAL, build, file_issuer, issuer, official_names, year_of


def weeks(docs):
    """Week-ending days of the exchange's reports, from the file names. A file filed more than half a year away from the day in its name was named wrongly
    (NGX has a few: "03-06-2021" holds June 2022) and is not counted as cover for the day it claims."""
    named = {(date(int(m[3]), int(m[2]), int(m[1])), d[1]) for d in docs if d[2] for m in [re.search(r"(\d\d)-(\d\d)-(20\d\d)", d[0])] if m}
    return sorted({d for d, filed in named if abs((date.fromisoformat(filed) - d).days) <= 183})


def gaps(days, most=11):
    return [(a, b) for a, b in zip(days, days[1:]) if (b - a).days > most]


RESULT = ["UNRESOLVED", "LEAD, NO DOCUMENT FOUND", "LISTED_NOT_YET_APPROVED", "ESTIMATED", "CONFIRMED", "APPROVED_NOT_LISTED", "PROPOSED", "NO_RECORD_OF_COMPLETION", "SHARES_UNCHANGED", "SAME_EVENT", "NEVER_LISTED", "SUPERSEDED", "CANCELLED"]
WORDS = {"UNRESOLVED": "Unresolved", "LEAD, NO DOCUMENT FOUND": "Missing Document", "LISTED_NOT_YET_APPROVED": "Officially Listed, Approval Not Yet Seen", "ESTIMATED": "Estimated", "CONFIRMED": "Confirmed", "APPROVED_NOT_LISTED": "Approved, Not Listed",
         "PROPOSED": "Proposed", "NEVER_LISTED": "Never Carried Out", "NO_RECORD_OF_COMPLETION": "Announced, No Record It Was Carried Out", "SHARES_UNCHANGED": "Completed, Number Of Shares Unchanged", "SAME_EVENT": "Earlier Notice Of An Event Listed Separately", "SUPERSEDED": "Replaced By Another Offer", "CANCELLED": "Cancelled"}


def describe(a):
    r = "%d for %d" % tuple(a["ratio"]) if a["ratio"] else "ratio not stated"
    return f"{'Bonus' if a['kind'] == 'BONUS' else 'Reconstruction'} {r}, {a['qualificationDate'] or a['exDate'] or a['effectiveDate'] or 'no date'}: {WORDS[a["stage"]]}" + (f" ({', '.join(a['hold'])})" if a["hold"] else "")


def main():
    log, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    rows, docs, empty = [], [], []
    for l in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if l.startswith("READING "): rows.append(json.loads(l[8:]))
        elif l.startswith("DOC "): docs.append((json.loads(l[4:]) + ["", ""])[:6])
        elif l.startswith(("FAILED ", "EMPTY ")): empty.append(l)
    names = official_names(); load = lambda f: json.loads((OFFICIAL / f).read_text(encoding="utf-8")); counts, marks = load("share_counts.json"), load("list_dates.json")
    last = max(v["last"] for v in names.values()); first = min(v["first"] for v in names.values())
    for r in rows: r["ticker"] = issuer(r["key"])[0] if r["key"] else ""
    acts, unreadable = build(name_by_count(rows, counts, set(names)))
    acts, leads = apply(acts, counts, marks, last)
    past, leads = from_history(leads, load("capital_history.json")); acts = with_accounts(acts, load("audited_accounts.json")) + past
    for a in acts: a["stage"] = stage(a, last)
    note = ("DRAFT for review. Not used by the app or the feed. CONFIRMED means every holder's shares changed (a reconstruction) or a document says holders were credited. ESTIMATED means the exchange listed the "
            "bonus shares and nothing speaks against it; it is never proof that one investor received them. A price adjustment is never proof of anything but a price.")
    (out / "share_actions_draft.json").write_text(json.dumps({"note": note, "recordTo": last, "actions": acts, "leads": leads, "unreadable": [dict(name=r["name"], url=r["url"], quote=r["quote"][:300]) for r in unreadable]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    wk = weeks(docs); by_week = Counter(d.year for d in wk)
    filings = defaultdict(set); insider = other = 0; lost = []
    for name, day, weekly, _, who, form in docs:
        if weekly: continue
        t = issuer(file_issuer(name))[0] or (who if who in names else "")
        if t: filings[(t, day[:4])].add(name)
        elif form == "insider": insider += 1
        elif who and re.search(r"(?i)\bplc\b|fund|bond|trust", who): other += 1
        else: lost.append((name, day, who))
    events = defaultdict(list)
    for a in acts: events[(a["issuer"], int(year_of(a)))].append(a)
    for l in leads: events[(l["issuer"], int(l["day"][:4]))].append(l)
    count_from = min(s[0][0] for s in counts.values())
    with (out / "share_action_coverage.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(["company", "name", "year", "result", "confirmed", "estimated", "cancelled_or_not_carried_out", "unresolved", "missing_document", "company_filings_read", "weekly_reports_read", "daily_share_count", "official_list", "detail"])
        for who, v in sorted(names.items()):
            for y in range(max(int(v["first"][:4]), int(first[:4])), int(v["last"][:4]) + 1):
                e = events.get((who, y), []); st = [a["stage"] if "status" in a else "LEAD, NO DOCUMENT FOUND" for a in e]; n = Counter(st)
                daily = who in counts and y >= int(count_from[:4]); listed = who in marks
                res = WORDS[min(st, key=RESULT.index)] if st else "No Event In The Exchange's Record" if daily and y > int(count_from[:4]) else "No Event Found, Part Of The Year Checked" if daily else "No Bonus On The Exchange's Month-End List" if listed else "Not Checked, No Official Source"
                w.writerow([who, v["names"][-1], y, res, n["CONFIRMED"], n["ESTIMATED"], sum(n[k] for k in ("CANCELLED", "NEVER_LISTED", "SUPERSEDED", "SHARES_UNCHANGED", "SAME_EVENT")), n["UNRESOLVED"] + n["LISTED_NOT_YET_APPROVED"] + n["APPROVED_NOT_LISTED"] + n["PROPOSED"] + n["NO_RECORD_OF_COMPLETION"], n["LEAD, NO DOCUMENT FOUND"],
                            len(filings.get((who, str(y)), ())), by_week.get(y, 0), "yes" if daily else "", "yes" if listed else "", "; ".join(describe(a) if "status" in a else f"{'Bonus' if a['kind'] == 'BONUS' else 'Reconstruction'} shown by the exchange on {a['day']}" + (f", shares x{a['factor']}" if a["factor"] else ", ratio unknown") + ": no notice found" for a in e)])
    print("actions", len(acts), dict(Counter(a["kind"] for a in acts)), "stages", dict(Counter((a["kind"] + " " + a["stage"]) for a in acts)), "leads", len(leads), "since the daily count", sum(l["day"] >= count_from for l in leads), "unreadable", len(unreadable), "documents", len(docs))
    print("audited accounts confirm", sum(bool(a["auditedAccounts"]) for a in acts), "from share capital history", len(past), [(a["issuer"], a["exDate"], a["ratio"]) for a in past])
    print("filings: with a listed company", sum(len(v) for v in filings.values()), "share dealing forms, company not named", insider, "other named issuers", other, "still unknown", len(lost), lost[:40])
    print("empty", len(empty), empty)
    print("weekly reports", len(wk), wk[0], "to", wk[-1], "gaps", [(str(a), str(b)) for a, b in gaps(wk)])
    odd = sorted({a["issuer"] for a in acts if a["issuer"] not in names}); print("actions of issuers the exchange never listed", odd)
    for a in acts:
        if a["stage"] not in ("CONFIRMED", "ESTIMATED"): print(a["stage"], a["issuer"], describe(a), a["record"])
    for l in leads:
        if l["day"] >= "2013": print("LEAD", l)


if __name__ == "__main__":
    main()
