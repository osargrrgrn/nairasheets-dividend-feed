"""Draft: dividends from NGX's own weekly market reports, July 2014 to today. Nothing here is read by the live collector or feed.

    python3 -m collector.historic_weekly PASSAGES OUTFOLDER     (PASSAGES: folder with the logs of the read-only job "Share actions"; writes weekly_dividends.csv)

Each report names the shares whose price was marked down for a dividend that week:
    to early 2018    COMPANY  CLOSURE DATE  DIVIDEND  BONUS  PAYMENT DATE  AGM DATE  EX-DIV PRICE
    since then       S/N  Security  Closure Date (or Ex-Div Date)  Last Close Price  Dividend  [Bonus]  Ex-div Price
The closure day is the first day without the dividend, so the day that counted is the trading day before it: worked out, and marked "derived". The exchange marks a price down only when the shares really go
ex-dividend, so an entry shows that it happened. The two day columns before 2018 are taken by their heading; some reports swapped them, so a payment day is kept only when it is not before the meeting.
Amounts are printed in full ("N0.075"), unlike in the daily lists. Prices are not kept."""
import csv
import glob
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from .historic_forms import before

DAY = r"\d{1,2}\s?/\s?\d{1,2}\s?/?\s?(?:20)?\d\d\b"
MONEY = r"(?:=?[Nn]=?|₦)?\s?\d+(?:,\d{3})*(?:\.\d+)?"
NONE = r"(?:[Nn][Ii][Ll]|N/A|-)"
BONUS = rf"(?:{NONE}|\d+\s*(?:FOR|for|For|:)\s*\d+)"
NAME = r"[A-Z0-9][A-Za-z0-9&.,'’():/ -]{1,70}?"
OLD = re.compile(rf"(?P<name>{NAME})\s+(?P<day>{DAY})\s+(?P<div>(?:{MONEY})(?:\s*(?:kobo|k)\b)?|{NONE})\s*(?P<word>\([^)]{{0,40}}\))?\s+(?P<bonus>{BONUS})\s+(?P<a>{DAY}|N/A|NIL|TBA|-)\s+(?P<b>{DAY}|N/A|NIL|TBA|-)")
NEW = re.compile(rf"\s*(?:\d{{1,2}}\.?\s+)?(?P<name>{NAME})\s+(?:(?P<day>{DAY})\s+)?(?P<close>{MONEY})\s+(?P<div>{MONEY}|{NONE})(?P<word>\s*\([^)]{{0,40}}\))?\s+(?:(?P<bonus>{BONUS})\s+)?(?P<ex>{MONEY})")
OLD_HEAD = re.compile(r"(?i)company\s+closure\s+date\s+dividend\s+bonus\s+(payment|agm)\s+date\s+(?:payment|agm)\s+date\s+ex-?\s?(?:div|scrip)[^N\d]{0,12}price")
NEW_HEAD = re.compile(r"(?i)(?:closure|ex-?\s?div(?:idend)?)\s+date\s+last\s+close\s+price\s+dividend\s+(?:bonus\s+)?ex-?\s?div[a-z/ -]*price")
NO_DAY_HEAD = re.compile(r"(?i)s\s?/\s?n\s+security\s+(last\s+close\s+price\s+dividend|dividend\s+last\s+close\s+price)\s+ex-?\s?div[a-z/ -]*price")
SAID = re.compile(rf"price of (?P<name>{NAME}) was adjusted on the (?P<d>\d\s?\d?)\s?(?:st|nd|rd|th) of (?P<m>[A-Z][a-z]+),? (?P<y>20\d\d),? for (?:a|an) (?P<word>[a-z ]{{0,20}})dividend of (?P<div>{MONEY}) as .{{0,60}}?last close price was (?P<close>{MONEY})\s?,? hence the ex-div price (?P<ex>{MONEY})")
MONTHS = "january february march april may june july august september october november december".split()
num = lambda s: float(re.sub(r"[^\d.]", "", s))


def iso(s, week=""):
    """Day first. Some reports print the month first; the week of the report settles it, and a day that fits neither way is no day."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/?(20\d\d|\d\d)", re.sub(r"\s", "", s or "")); got = []
    for d, mo in ((m[1], m[2]), (m[2], m[1])) if m else ():
        try: got.append(date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(mo), int(d)).isoformat())
        except ValueError: pass
    if not week: return got[0] if got and m[2] and int(m[2]) <= 12 else ""
    return next((g for g in got if near(g, week)), "")


def near(day, week): return not week or -3 <= (date.fromisoformat(week) - date.fromisoformat(day)).days <= 12


def week_end(name):
    m = re.search(r"(\d{1,2})[-_. ](\d{1,2})[-_. ](20\d\d)", name); return iso("/".join(m.groups())) if m else ""


def adds_up(close, div, ex): return abs(close - div - ex) <= max(0.011, 0.001 * close)


def entries(text, week):
    """The marked-down shares of one report. Where the prices are printed, close less dividend must be the new price, or a column was lost and the row is left out.
    A day cell shared by several rows is printed once: the rows below it have the same day. A table without days gives the week only."""
    out = []; text = re.sub(r"\s+", " ", text); word = lambda w: (w or "").strip("() ").lower()
    for m in OLD_HEAD.finditer(text):
        at = m.end()
        while True:
            r = OLD.match(text, at + (len(text[at:]) - len(text[at:].lstrip())))
            if not r: break
            ex = iso(r["day"], week); pay, agm = (r["a"], r["b"]) if m[1].lower() == "payment" else (r["b"], r["a"]); pay, agm = iso(pay), iso(agm); k = bool(re.search(r"(?i)\d\s*(?:kobo|k)\b", r["div"]))
            if re.search(r"\d", r["div"]) and ex: out.append(dict(name=r["name"].strip(" :"), ex=ex, amount=round(num(r["div"]) / (100 if k else 1), 6), payment=pay if pay and pay >= ex and not (agm and pay < agm) else "", word=word(r["word"])))
            at = r.end(); tail = re.match(rf"\s*(?:{MONEY})", text[at:]); at += tail.end() if tail else 0
    for head, dated in ((NEW_HEAD, True), (NO_DAY_HEAD, False)):
        for m in head.finditer(text):
            at, day = m.end(), ""; swap = not dated and m[1].lower().startswith("dividend")
            while True:
                r = NEW.match(text, at)
                if not r or (dated and not r["day"] and not day): break
                at = r.end(); day = iso(r["day"], week) if r["day"] else day
                if not re.search(r"\d", r["div"]): continue
                close, div = (num(r["div"]), num(r["close"])) if swap else (num(r["close"]), num(r["div"]))
                if not adds_up(close, div, num(r["ex"])) and not re.search(r"\d", r["bonus"] or ""): continue
                if day or not dated: out.append(dict(name=r["name"].strip(" :"), ex=day, amount=div, payment="", word=word(r["word"])))
    for r in SAID.finditer(text):
        if r["m"].lower() not in MONTHS or not adds_up(num(r["close"]), num(r["div"]), num(r["ex"])): continue
        ex = iso(f"{re.sub(' ', '', r['d'])}/{MONTHS.index(r['m'].lower()) + 1}/{r['y']}", week)
        if ex: out.append(dict(name=r["name"].strip(), ex=ex, amount=num(r["div"]), payment="", word=word(r["word"])))
    return [e for e in out if e["amount"] > 0]


def main():
    from .share_actions import issuer
    out = Path(sys.argv[2]); rows, lost, reports = {}, Counter(), 0
    for f in sorted(glob.glob(str(Path(sys.argv[1]) / "*.log"))):
        for l in open(f, encoding="utf-8", errors="ignore"):
            i = l.find("PASSAGE {")
            if i < 0: continue
            d = json.loads(l[i + 8:])
            if not d["weekly"]: continue
            reports += 1
            for part in d["text"]:
                for e in entries(part, week_end(d["name"])):
                    t = issuer(e["name"])[0]
                    if not t: lost[e["name"]] += 1; continue
                    if not e["ex"] and any(k[0] == t and k[2] == e["amount"] and k[1][:4] == week_end(d["name"])[:4] for k in rows): continue
                    rows.setdefault((t, e["ex"], e["amount"]), dict(ticker=t, dividend_per_share=e["amount"], dividend_type="special" if "special" in e["word"] else "interim" if "interim" in e["word"] else "final" if "final" in e["word"] else "dividend", ex_date=e["ex"], qualification_date=before(e["ex"]) if e["ex"] else "", payment_date=e["payment"], first_seen=week_end(d["name"]), source_url=d["url"]))
    rows = [rows[k] for k in sorted(rows)]
    with open(out / "weekly_dividends.csv", "w", newline="") as f: w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    print("weekly reports", reports, "dividends", len(rows), "with payment day", sum(bool(r["payment_date"]) for r in rows), sorted(Counter((r["ex_date"] or r["first_seen"])[:4] for r in rows).items())); print("company not known", lost.most_common(40))


if __name__ == "__main__": main()
