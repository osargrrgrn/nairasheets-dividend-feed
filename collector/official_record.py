"""From a run of official_lists to three small files: who every listed company is, how many shares it had and when, and its dividend and bonus dates.

    python -m collector.official_record <run log> <output folder>

A renamed company is recognised by its shares, not by a list of names kept by hand: one symbol leaves the exchange's list, another enters within days, and the number
of shares is the same.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SOON = 12        # trading days between one symbol leaving the list and the next entering
BONDS = re.compile(r"^F?G[S0-9B]|%|\bFGN\b|\bFGS|\bBOND\b|\bSUKUK\b")


def words(name):
    from .share_actions import _tokens
    return set(_tokens(name))


def read(log):
    raw = {"S": defaultdict(dict), "L": defaultdict(dict)}; last = {"S": {}, "L": {}}; days = {"S": set(), "L": set()}; month = []
    for l in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
        if l.startswith("CHG ["): k, s, was, d, v = json.loads(l[4:]); raw[k][s][d] = (was, v)
        elif l.startswith("END ["):
            k, s, d, v = json.loads(l[4:])
            if d > last[k].get(s, ("",))[0]: last[k][s] = (d, v)
        elif l.startswith("DAYS "): days[l[5]].update(json.loads(l[7:]))
        elif l.startswith("ME ["): month.append(json.loads(l[3:]))
    out = {}
    for k in "SL":
        out[k] = {}
        for s, m in raw[k].items():
            if BONDS.search(s): continue
            seq = []
            for d in sorted(m):
                v = m[d][1]
                if not seq or seq[-1][1] != v: seq.append([d, v])
            out[k][s] = seq
    return out["S"], out["L"], {k: v for k, v in last["S"].items()}, sorted(days["S"]), sorted(days["L"]), month


def successors(shares, last, days, lists=None):
    """{old symbol: new symbol}. The share count must match to within one in a million; a round number shared by many needs the names to agree as well."""
    at = {d: i for i, d in enumerate(days)}; end = days[-1]; out = {}
    for a in sorted(shares):
        if a not in last or last[a][0] >= end: continue
        d, (n, name) = last[a]
        fits = []
        for b, seq in shares.items():
            if b == a or seq[0][0] <= d or at.get(seq[0][0], 10 ** 6) - at.get(d, 0) > SOON: continue
            m, other = seq[0][1]
            if abs(m - n) > n * 1e-6:
                # a holding company can take over with a different number of shares. The exchange then carries the old company's dividend and bonus days over to the new name
                kept = lambda s: next(((v["exDiv"], v["exScrip"]) for _, v in (reversed(lists.get(s, [])) if s == a else lists.get(s, [])) if v["exDiv"] and v["exScrip"]), None) if lists else None
                if kept(a) and kept(a) == kept(b) and len(words(name) & words(other)) >= 2: fits.append((seq[0][0], b))
                continue
            if n % 1_000_000 == 0 and not (words(name) & words(other)): continue
            fits.append((seq[0][0], b))
        if fits and (len(fits) == 1 or len({f[0] for f in fits}) == len(fits)): out[a] = min(fits)[1]
    return out


def chain(symbol, nxt):
    seen = []
    while symbol in nxt and symbol not in seen: seen.append(symbol); symbol = nxt[symbol]
    return symbol


def build(log):
    shares, lists, last, days, ldays, month = read(log)
    nxt = successors(shares, last, days, lists)
    who = defaultdict(lambda: {"symbols": set(), "names": set(), "first": "9999", "last": ""})
    for s, seq in shares.items():
        w = who[chain(s, nxt)]; w["symbols"].add(s); w["names"] |= {v[1] for _, v in seq if v[1]}; w["first"] = min(w["first"], seq[0][0]); w["last"] = max(w["last"], last.get(s, (seq[-1][0],))[0])
    for s, name, a, b, _ in month:
        if BONDS.search(s): continue
        w = who[chain(s, nxt)]; w["symbols"].add(s); w["names"].add(name)
        if a: w["first"] = min(w["first"], a)
        w["last"] = max(w["last"], b)
    names = {i: {"symbols": sorted(w["symbols"]), "names": sorted(w["names"]), "first": w["first"], "last": w["last"], "listed": w["last"] >= days[-1]} for i, w in sorted(who.items())}
    counts = defaultdict(list)
    for s, seq in sorted(shares.items(), key=lambda q: q[1][0][0]):
        i = chain(s, nxt)
        for d, v in seq:
            if not counts[i] or counts[i][-1][1] != v[0]: counts[i].append([d, v[0]])
    marks = defaultdict(list)          # what the exchange's list showed as the last dividend and bonus, one line per change
    for s, name, a, b, v in month:
        if not BONDS.search(s): marks[chain(s, nxt)].append([a, {k: x for k, x in v.items() if x}, "month_end"])
    for s, seq in lists.items():
        for d, v in seq:
            if v["exDiv"] or v["exScrip"]: marks[chain(s, nxt)].append([d, {k: x for k, x in v.items() if x}, "daily"])
    marks = {k: sorted(v, key=lambda q: (q[0], q[2])) for k, v in sorted(marks.items())}
    renames = [dict(old=a, new=b, day=shares[b][0][0], lastDay=last[a][0], sameShares=abs(shares[b][0][1][0] - last[a][1][0]) <= last[a][1][0] * 1e-6, name=shares[b][0][1][1]) for a, b in sorted(nxt.items())]
    return names, dict(sorted(counts.items())), marks, renames, {"share_count_days": [days[0], days[-1], len(days)], "list_days": [ldays[0], ldays[-1], len(ldays)]}


def main():
    names, counts, marks, renames, info = build(sys.argv[1]); out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    line = lambda d: "{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in d.items()) + "\n}\n"
    (out / "official_names.json").write_text(line(names), encoding="utf-8"); (out / "share_counts.json").write_text(line(counts), encoding="utf-8"); (out / "list_dates.json").write_text(line(marks), encoding="utf-8")
    (out / "symbol_changes.json").write_text(json.dumps(renames, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(info, "companies", len(names), "listed now", sum(v["listed"] for v in names.values()), "with several symbols", sum(len(v["symbols"]) > 1 for v in names.values()))


if __name__ == "__main__": main()
