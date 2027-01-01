"""Full rehearsal of the dividend release, in a throwaway folder. "Production" here is a local copy of the main branch with its own local remote; nothing is ever sent to GitHub.

    python release/rehearse.py <folder>       run in the draft checkout, after the rebuild
"""
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import yaml

DRAFT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DRAFT / "release")); sys.path.insert(0, str(DRAFT))
import release as rel  # noqa: E402

BOX = Path(sys.argv[1]).resolve(); REMOTE = BOX / "production.git"; RESULTS = []
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
def sh(cmd, cwd=None, env=None, quiet=False, timeout=3600):
    r = subprocess.run(cmd, shell=True, cwd=cwd, env=env, text=True, capture_output=True, timeout=timeout, executable="/bin/bash"); out = (r.stdout + r.stderr).strip()
    if not quiet and out: print("\n".join("   " + l for l in out.splitlines()[-14:]), flush=True)
    return r.returncode, out
def check(name, ok, words=""): RESULTS.append((name, bool(ok), words)); print("PASS" if ok else "FAIL", "|", name, "|", words, flush=True); return ok
def rows(root): return list(csv.DictReader((root / "docs/dividends.csv").open(encoding="utf-8-sig")))
def clone(name): sh(f"rm -rf {BOX/name} && git clone -q {REMOTE} {BOX/name} -b main && cd {BOX/name} && git config user.name rehearsal && git config user.email r@example.com", quiet=True); return BOX / name
key = lambda r: (r["ticker"], r["currency"], round(float(r["dividend_per_share"]), 6), r["qualification_date"], r["payment_date"])


def workflow_steps(root, path, job):
    """The commands the real workflow would run, taken from the file itself. Installing tools is skipped: they are already here."""
    y = yaml.safe_load((root / path).read_text()); j = y["jobs"][job]; env = {**os.environ, "GITHUB_REPOSITORY": "rehearsal/none", **{k: str(v) for k, v in (j.get("env") or {}).items()}}
    for k in ("REBUILD_ISOLATED", "REBUILD_FROZEN", "PDF_TEXT_CACHE_DIR", "GH_TOKEN"): env.pop(k, None)
    for s in j["steps"]:
        if s.get("run") and not re.search(r"apt-get|pip install", s["run"]): yield s.get("name") or s["run"][:40], s["run"], {**env, **{k: str(v) for k, v in (s.get("env") or {}).items() if "${{" not in str(v)}}, bool(s.get("continue-on-error"))


def run_workflow(name, path, job, quiet=False):
    root = clone(name); t = time.time(); ok = True; failed = []; notes = BOX / f"{name}.env"; notes.write_text("")
    for step, cmd, env, soft in workflow_steps(root, path, job):
        env = {**env, "GITHUB_ENV": str(notes), **dict(l.split("=", 1) for l in notes.read_text().splitlines() if "=" in l)}      # what one step notes for the next, as on GitHub
        print(f"  step: {step}", flush=True); code, _ = sh(cmd, cwd=root, env=env, quiet=quiet)
        if code: failed.append(step + (" (allowed to fail)" if soft else "")); ok = ok and soft
        if code and not soft: break
    return root, ok, failed, time.time() - t


def verify_feed(root, label, errors, first=None):
    from collector.symbol_changes import canonical_ticker
    f = rows(root); dated = [r for r in f if r["payment_date"]]; waiting = [r for r in f if not r["payment_date"]]
    left = []
    for e in errors:
        t = canonical_ticker(e["ticker"]); mine = [r for r in f if r["ticker"] == t]; same = lambda r, a, c: abs(float(r["dividend_per_share"]) - float(a)) < 1e-6 and r["currency"] == c
        if any(same(r, e["wrong_amount"], e["wrong_currency"]) and r["qualification_date"] in (e["live_qualification"], e["right_qualification"]) for r in mine) or not any(same(r, e["right_amount"], e["right_currency"]) and r["qualification_date"] == e["right_qualification"] for r in mine): left.append((t, e["wrong_amount"], e["right_amount"]))
    check(f"{label}: all {len(errors)} live errors are corrected", not left, str(left) if left else "")
    check(f"{label}: undated dividends are kept, marked and carry no date", waiting and all(r["payment_date_status"] == "unconfirmed" and r["payment_note"] and r["qualification_date"] for r in waiting), f"{len(dated)} dated, {len(waiting)} undated")
    check(f"{label}: no dated row is marked unconfirmed", all(r["payment_date_status"] == "confirmed" for r in dated))
    check(f"{label}: no repeated dividend", len({key(r) for r in f}) == len(f) and len({r["event_id"] for r in f}) == len(f))
    usd = [r for r in f if r["currency"] != "NGN"]; check(f"{label}: foreign-currency rows are marked as such", len(usd) >= 20 and not any(r["ticker"] in {u["ticker"] for u in usd} and r["currency"] == "NGN" and float(r["dividend_per_share"]) < 1 for r in f), f"{len(usd)} rows")
    pairs = {}
    for r in f: pairs.setdefault((r["ticker"], r["qualification_date"]), []).append(float(r["dividend_per_share"]))
    twice = {k: v for k, v in pairs.items() if len(v) > 1}; check(f"{label}: genuine second dividends are kept", ("PRESCO", "2025-11-07") in twice, str(twice))
    old = {r["old_symbol"] for r in csv.DictReader((root / "docs/symbol_changes.csv").open(encoding="utf-8-sig"))}; check(f"{label}: no dividend sits under a replaced symbol", not old & {r["ticker"] for r in f}, f"{len(old)} old symbols known")
    from collector.entitlements import _says
    papers = json.loads((root / "data/document_readings.json").read_text()); says = [(r, _says(papers.get(r["source_url"], {}), r)) for r in f]; wrong = [(r["ticker"], r["dividend_per_share"], r["qualification_date"], k) for r, x in says for k, v in x.items() if v is False]
    agreed = {tuple(l.split(",")[:3]) for l in (DRAFT / "release/expected_source_differences.csv").read_text().splitlines()[1:]}; check(f"{label}: no linked paper contradicts the dividend shown", not [w for w in wrong if w[:3] not in agreed], str(wrong))
    silent = [(r["ticker"], r["payment_date"]) for r, x in says if r["payment_date"] and not x.get("payment_date")]; check(f"{label}: the linked paper states the payment day shown", len(silent) <= 0.03 * len(dated), f"{len(dated) - len(silent)} of {len(dated)}; not: {silent}")
    if first is not None:
        a, b = {key(r) for r in first}, {key(r) for r in f}; check(f"{label}: nothing already released was lost or altered", not a - b, f"gone {sorted(a - b)[:8]}; new {sorted(b - a)[:8]}")
    return f


def main():
    BOX.mkdir(parents=True, exist_ok=True); errors = list(csv.DictReader((DRAFT / "audit/dividends-3.8.12/live_errors.csv").open()))
    sh(f"git clone -q --bare --single-branch -b main https://github.com/osargrrgrn/nairasheets-dividend-feed.git {REMOTE} && cd {REMOTE} && git remote remove origin", quiet=True)
    print("## 1 BACKUP"); prod = clone("release"); start = sh("git rev-parse HEAD", prod, quiet=True)[1]; back = BOX / "backup"; rel.backup(prod, back); before = rel.digest(prod); live = rows(prod)
    check("Backup matches production", rel.digest(back / "files") == before, f"{len(before)} files, commit {start[:7]}, live feed {len(live)} rows")

    print("## 2 RELEASE"); rel.apply(DRAFT, prod); outside = rel.verify(prod, back); check("Only dividend files changed; price files and price code untouched", not outside, str(outside[:5]))
    code, out = sh("git add -A && git commit -q -m 'Dividend release' && git push -q origin HEAD:main", prod); check("Release goes in as one commit", code == 0 and sh(f"git rev-list --count {start}..HEAD", prod, quiet=True)[1] == "1")
    first = verify_feed(clone("released"), "After release", errors); head = sh("git rev-parse HEAD", prod, quiet=True)[1]
    day = lambda f: {(r["ticker"], r["currency"], float(r["dividend_per_share"]), r["qualification_date"]): r["payment_date"] for r in f}; was, now = day(live), day(first); known = {(t, c, float(a), q) for t, c, a, q, _ in (l.split(",", 4) for l in (DRAFT / "release/expected_removals.csv").read_text().splitlines()[1:] if l.strip())}
    gone = sorted(k for k in was if k not in now and k not in known); check("No released dividend disappears unless it is on the list of agreed removals", not gone, str(gone)); lost = sorted(k for k in was if k in now and was[k] and now[k] != was[k] and k not in known)
    check("No released payment day is lost or changed unless it is on that list", not lost, str([(k, was[k], now[k]) for k in lost])); print("NEW DIVIDENDS", sorted(k for k in now if k not in was)); print("NEW PAYMENT DAYS", sorted((k, now[k]) for k in now if k in was and now[k] and not was[k]))
    released = clone("released"); check("Released files match the draft", all(sha(released / t) == sha(DRAFT / s) for t, s in rel.plan(DRAFT).items()))

    for n in (1, 2):
        print(f"## 3.{n} AUTOMATIC CYCLE {n}"); root, ok, failed, took = run_workflow(f"cycle{n}", rel.WORKFLOW, "update"); check(f"Cycle {n}: the workflow finishes", ok, f"{took/60:.0f} min; failed steps: {failed or 'none'}")
        root = clone(f"after{n}"); verify_feed(root, f"Cycle {n}", errors, first); drift = rel.verify(root, back); check(f"Cycle {n}: price files untouched by the dividend job", not drift, str(drift[:5])) if n == 1 else None
        check(f"Cycle {n}: the collector keeps its readings", len(json.loads((root / "data/document_readings.json").read_text())) >= 1000, f"{len(json.loads((root / 'data/document_readings.json').read_text()))} readings")
        if n == 1:
            print("## 4 PRICE COLLECTION BETWEEN THE CYCLES"); feed0 = sha(root / "docs/dividends.csv"); r2, ok, failed, took = run_workflow("prices", ".github/workflows/update-prices.yml", "prices", quiet=True); after = clone("after_prices")
            changed = sh(f"git diff --name-only {sh('git rev-parse HEAD', root, quiet=True)[1]} HEAD", after, quiet=True)[1].split(); check("Price collection still works after the release", ok, f"failed steps: {failed or 'none'}; files it wrote: {len(changed)}")
            check("Price collection does not touch dividends", sha(after / "docs/dividends.csv") == feed0 and not set(changed) & set(rel.plan(DRAFT)))

    print("## 5 DAILY CHECK, REPORT ONLY"); root = clone("check"); base = rel.digest(root)
    for step, cmd, env, soft in workflow_steps(root, rel.WORKFLOW, "check"): sh(cmd + (" --dry-run" if "notify" in cmd else ""), root, env)
    rep = json.loads((root / "report.json").read_text()); (root / "report.json").unlink(); check("The check runs on NGX's real list", rep["state"] in ("SOUND", "STALE"), f"{rep['state']} {rep['why']} list of {rep['listDay']}; {rep.get('counts')}"); check("The check changes no file", rel.digest(root) == base)
    drills(rep)

    print("## 6 ROLLBACK"); root = clone("rollback"); rel.rollback(root, back); now = rel.digest(root); prices = {f for f in now.keys() | before.keys() if now.get(f) != before.get(f)}
    check("Every dividend file is back as it was", not prices & set(rel.plan(DRAFT)), f"other files changed since by the price job: {sorted(prices)}"); check("The old feed is back, row for row", rows(root) == live, f"{len(live)} rows")
    code, _ = sh("git add -A && git commit -q -m 'Roll back dividend release' && git push -q origin HEAD:main", root); check("Rollback goes in as one commit", code == 0)
    root, ok, failed, took = run_workflow("old_cycle", rel.WORKFLOW, "update"); check("The old collector runs again after the rollback", ok, f"{took/60:.0f} min; {len(rows(root))} rows; failed steps: {failed or 'none'}")
    bad = [n for n, ok, _ in RESULTS if not ok]; print("## RESULT", len(RESULTS) - len(bad), "of", len(RESULTS), "passed"); [print("NOT PASSED:", b) for b in bad]
    export()
    if bad: sys.exit(f"{len(bad)} checks did not pass: this draft may not be released")      # the job must not look green


def drills(rep):
    from collector import daily_check as dc, notify_check as nc
    from collector.share_actions import _current
    marks, feed, closed = dc.load(); cur = _current(); feed = rows(DRAFT); got = {s: {"exDiv": "2026-01-02"} for s in list(marks)[:150]}; day = "2026-12-29"; j = lambda *a, **k: dc.judge(*a, **k)[0]
    check("Drill: list missing", j(day, None, "2026-12-30", 150) == "FAILED"); check("Drill: list incomplete", j(day, dict(list(got.items())[:60]), "2026-12-30", 150) == "INCOMPLETE")
    check("Drill: list out of date", j(day, got, (date.fromisoformat(day) + timedelta(14)).isoformat(), 150) == "STALE"); check("Drill: list dated in the future", j(day, got, "2026-12-20", 150) == "FAILED")
    for s in ("FAILED", "INCOMPLETE", "STALE", "FROZEN"): r = dc.report(s, "drill", day, feed, marks, cur); check(f"Drill: {s.lower()} list is never 'verified' and accuses no dividend", not r["verified"] and not r["findings"])
    who, seq = next((s, v) for s, v in marks.items() if any(k == "daily" and x.get("final") for _, x, k in v) and any(r["ticker"] == s and r["currency"] == "NGN" for r in feed)); r0 = next(r for r in feed if r["ticker"] == who and r["currency"] == "NGN" and dc.findings([r], {who: seq}, cur, since="9999") == [])
    kinds = lambda f, m=None: {k for k, t, *_ in dc.findings(f, m or marks, cur) if t in (who, r0["ticker"])}
    check("Drill: wrong amount is flagged", "amount" in kinds([dict(r0, dividend_per_share=str(float(r0["dividend_per_share"]) * 3))])); check("Drill: dollar amount shown as naira is flagged", "currency" in kinds([dict(r0, dividend_per_share=str(float(r0["dividend_per_share"]) / 1500))]))
    check("Drill: repeat is flagged", "duplicate" in kinds([r0, dict(r0, event_id="x", payment_date="2026-12-31")])); check("Drill: missing dividend is flagged", "missing" in kinds([r for r in feed if r["ticker"] != who]))
    q = date.fromisoformat(r0["qualification_date"]); check("Drill: suspicious date is flagged", "date" in kinds([dict(r0, qualification_date=(q - timedelta(25)).isoformat())]))
    ex = next(x["exDiv"] for d, x, k in seq if k == "daily" and x.get("exDiv", "") > r0["qualification_date"]); twice = {**marks, who: [*seq, ["2026-12-30", {"exDiv": ex, "final": "99"}, "daily"]]}; check("Drill: list that contradicts itself is flagged", "list" in kinds([r0], twice))
    a = dict(rep); clear = dict(state="SOUND", findings=[], fingerprint="0", title="t", body="b"); note = lambda r, i: nc.decide(r, i)[0]
    check("Drill: one notice, repeated only when something changes", [note(a, None), note(a, dict(number=1, body=f"<!-- check:{a['fingerprint']} -->")), note(a, dict(number=1, body="old")), note(clear, dict(number=1, body="old")), note(clear, None)] == (["open", "none", "update", "close", "none"] if a["findings"] or a["state"] != "SOUND" else ["none", "none", "close", "close", "none"]), str(nc.decide(a, None)[:2]))


def export():
    """The release files, printed so that they can be reviewed and kept with the draft. They hold only what official public documents say; no prices."""
    import base64, io, tarfile
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:xz") as t:
        for f in (HERE_FILES := [l for l in (DRAFT / "release/published_files.txt").read_text().split() if (DRAFT / l).exists()]): t.add(DRAFT / f, f)
    s = base64.b64encode(b.getvalue()).decode(); print("PAYLOAD", len(HERE_FILES), len(s), hashlib.sha256(b.getvalue()).hexdigest())
    for i in range(0, len(s), 4000): print("PAY", s[i:i + 4000])


if __name__ == "__main__": main()
