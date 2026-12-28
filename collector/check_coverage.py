"""Fail a local audit when the 54 reference schedules drift. No feed writes."""
import csv
from decimal import Decimal
from pathlib import Path
from collections import Counter
import argparse
import sys

ROOT=Path(__file__).resolve().parents[1]


def load(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def compare(ref,feed):
    # Reserve exact matches globally before looking for likely pairings.
    remaining=set(range(len(feed)))
    results={}
    for strict in (True,False):
        for i,b in enumerate(ref):
            if i in results:
                continue
            candidates=[]
            for j in sorted(remaining):
                r=feed[j]
                if b["ticker"]!=r["ticker"]:
                    continue
                flags=[k for k,ok in [
                    ("amount",r["currency"]=="NGN" and Decimal(b["amount"])==Decimal(r["dividend_per_share"])),
                    ("qualification",b["qual"]==r["qualification_date"]),
                    ("payment",b["pay"]==r["payment_date"])] if not ok]
                if (strict and flags) or {"qualification","payment"}<=set(flags):
                    continue
                candidates.append((len(flags),j,flags))
            if candidates:
                _,j,flags=min(candidates)
                results[i]=("+".join(flags) or "exact",j)
                remaining.remove(j)
    for i,b in enumerate(ref):
        status,j=results.get(i,("missing",None))
        yield [b["ticker"],b["amount"],b["qual"],b["pay"],status,
               feed[j]["event_id"] if j is not None else "",b["url"],b["corroboration"]]


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("feed",type=Path)
    args=ap.parse_args()
    ref=load(ROOT/"audit/proposals/benchmark.csv")
    if len(ref)!=54:
        raise ValueError("expected 54 reference rows")
    out=csv.writer(sys.stdout)
    out.writerow(["ticker","NGN","qualification","payment","result","matched_id","source","second_source"])
    counts=Counter()
    for row in compare(ref,load(args.feed)):
        out.writerow(row)
        counts[row[4]]+=1
    print(dict(counts),file=sys.stderr)
    return int(counts["exact"]!=len(ref))


if __name__=="__main__":
    sys.exit(main())
