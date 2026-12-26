#!/usr/bin/env python3
"""Independent checks of the 23/24 Dec 2026 session correction. Standard library only; read-only.

  python3 audit/verify_2026_12_25_correction.py [--main-ref origin/main]

Compares the working tree with the given main ref and with the preserved raw downloads. Exit code 1 if any check fails."""
import csv, hashlib, json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ref = sys.argv[sys.argv.index('--main-ref') + 1] if '--main-ref' in sys.argv else 'origin/main'
fails = []
def ok(c, m):
    print(('PASS ' if c else 'FAIL ') + m)
    if not c: fails.append(m)
def rd(p):  return list(csv.DictReader(open(p, newline='')))
def git(*a): return subprocess.run(['git', *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout

def by_date(rows):
    out = {}
    for r in rows: out.setdefault(r['date'], {})[r['ticker']] = r['close']
    return out
H = by_date(rd(ROOT / 'docs/price_history.csv'))
M = by_date(list(csv.DictReader(git('show', f'{ref}:docs/price_history.csv').splitlines())))
raw = {f.name: {r['ticker']: r['price'] for r in rd(f)} for f in sorted((ROOT / 'audit/raw-downloads').glob('prices-*.csv'))}
orig = {r['ticker']: r['close'] for r in rd(next((ROOT / 'audit/corrections').glob('*.csv')))}
d22, d23, d24 = (H.get(x, {}) for x in ('2026-12-22', '2026-12-23', '2026-12-24'))

ok(all(len(H[d]) == 146 for d in ('2026-12-22', '2026-12-23', '2026-12-24')), '22, 23 and 24 Dec each hold 146 tickers')
ok(set(d23) == set(d24) == set(d22), 'the three sessions hold the same 146 tickers')
ok(len(raw) == 3 and all(len(v) == 146 for v in raw.values()), f'three raw downloads preserved, 146 prices each ({", ".join(raw)})')
first = next(iter(raw.values())); ok(all(v == first for v in raw.values()), 'all three raw downloads (12:37, 13:51, 15:04 UTC on 25 Dec) hold identical prices')
ok(d24 == first, '24 Dec in the history equals the 25 Dec 12:37 UTC download for all 146 tickers')
ok(d23 == orig and len(orig) == 146, '23 Dec equals the archived original filing (the prices that had been filed as 24 Dec) for all 146 tickers')
ok(d23 != d24, '23 Dec and 24 Dec prices differ')
ok({d: v for d, v in H.items() if d < '2026-12-23'} == {d: v for d, v in M.items() if d < '2026-12-23'}, f'every session before 23 Dec is identical to {ref}')
extra = [d for d in M if d >= '2026-12-23' and d not in H]; ok(not extra, f'no session on {ref} after 22 Dec has been dropped ({extra})')
def breadth(a, b):
    up = sum(1 for t in b if float(b[t]) > float(a[t])); dn = sum(1 for t in b if float(b[t]) < float(a[t])); return up, dn, len(b) - up - dn
b24 = breadth(d23, d24); b23 = breadth(d22, d23)
ok(b24 == (36, 8, 102), f'24 Dec breadth vs 23 Dec is {b24[0]} up, {b24[1]} down, {b24[2]} unchanged (published: 36 gainers, 8 losers)')
ok(b23[0] == 33 and b23[1] == 15, f'23 Dec breadth vs 22 Dec is {b23[0]} up, {b23[1]} down (corroborated: 33/15)')
S = {r['session']: r for r in rd(ROOT / 'docs/price_sessions.csv')}; SM = {r['session']: r for r in csv.DictReader(git('show', f'{ref}:docs/price_sessions.csv').splitlines())}
ok(S['2026-12-23']['status'] == 'DELAYED' and S['2026-12-24']['status'] == 'CORRECTED', 'sessions: 23 Dec is DELAYED, 24 Dec is CORRECTED')
ok(S['2026-12-24']['downloaded_at_utc'] == '2026-12-25 12:37' and S['2026-12-23']['downloaded_at_utc'] == '2026-12-24 16:24', 'sessions: download times are the real ones (12:37 on 25 Dec; 16:24 on 24 Dec)')
ok(all(S[k] == SM[k] for k in SM if k < '2026-12-23'), 'sessions before 23 Dec are identical to main')
mf = json.load(open(ROOT / 'docs/price_manifest.json'))
for name, key in (('docs/price_history.csv', 'history'), ('docs/price_sessions.csv', 'sessions')):
    b = (ROOT / name).read_bytes(); ok(hashlib.sha256(b).hexdigest() == mf[f'{key}_sha256'] and len(b) == mf[f'{key}_bytes'], f'manifest {key} hash and size match the file')
ok(mf['session'] == '2026-12-24' and mf['downloaded_at_utc'].startswith('2026-12-25 12:37'), f'manifest points at session 2026-12-24, downloaded {mf["downloaded_at_utc"]}')
sp = list(csv.reader(open(ROOT / 'docs/price_sparkline.csv'))); hdr = sp[0]
ok(hdr[-2:] == ['2026-12-23', '2026-12-24'] and len(sp) - 1 >= 146, 'sparkline carries both 23 and 24 Dec')
gt = next(r for r in sp if r[0] == 'GTCO'); ok(gt[-1] == '115.50' and gt[-2] == '106.30', f'sparkline GTCO: {gt[-2]} on 23 Dec, {gt[-1]} on 24 Dec')
ic = rd(ROOT / 'data/independent_checks.csv')
for s in ('2026-12-23', '2026-12-24'):
    n = sum(1 for r in ic if r['session'] == s and r['kind'] in ('CLOSE', 'MOVE')); ok(n >= 5, f'{s}: {n} named independent anchors (needs 5)')
    ok(all(r['source'].strip() for r in ic if r['session'] == s), f'{s}: every anchor names a source')
cal = json.load(open(ROOT / 'data/ngx_calendar.json'))['closed']; cc = {c['date']: c for c in cal}
ok(all(cc[d]['confirmed'] and 'ngxgroup.com' in cc[d]['source'] for d in ('2026-12-25', '2026-12-28')), '25 and 28 Dec are confirmed closed against the official NGX page')
import datetime as dt
d = dt.date(2026, 12, 25)
while d.weekday() >= 5 or d.isoformat() in cc: d += dt.timedelta(days=1)
ok(d.isoformat() == '2026-12-29', f'the next scheduled session after 24 Dec is {d.isoformat()}')
changed = [l for l in git('diff', '--name-only', ref, '--', '.').splitlines()]
print('\nfiles changed against', ref, ':', len(changed))
print('FAILS', len(fails)); sys.exit(1 if fails else 0)
