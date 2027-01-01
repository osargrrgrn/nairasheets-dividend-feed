"""The dividend release, step by step, as commands. The rehearsal and the real release run the same code.

    python release/release.py backup   <production checkout> <backup folder>
    python release/release.py apply    <draft checkout> <production checkout>
    python release/release.py verify   <production checkout> <backup folder>
    python release/release.py rollback <production checkout> <backup folder>

Only dividend files are touched. Every other file of the repository, all price files and price code included, must be identical before and after, and `verify` proves it.
It never commits and never pushes: the person releasing does that.
"""
import ast
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = ("run", "daily_check", "notify_check", "accounts_evidence")
PRICE_ENTRY = ("publish_prices", "price_history", "price_manifest")
RECORDS = ("data/official/identity_changes.json", "data/official/official_names.json", "data/official/list_dates.json", "data/ngx_calendar.json")
WORKFLOW = ".github/workflows/update-dividends.yml"
SKIP = {".git", "__pycache__", ".pdf_text_cache", ".pytest_cache"}


def modules(root, entry):
    seen = set()
    def add(m):
        p = root / "collector" / f"{m}.py"
        if m in seen or not p.exists(): return
        seen.add(m)
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.ImportFrom) and n.level == 1:
                for x in ([n.module] if n.module else [a.name for a in n.names]): add(x.split(".")[0])
    for m in entry: add(m)
    return seen


def digest(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file() and not SKIP & set(p.relative_to(root).parts)}


def plan(draft):
    """{path in production: path in the draft}"""
    code = modules(draft, ENTRY); clash = code & modules(draft, PRICE_ENTRY)
    if clash: sys.exit(f"stop: dividend code shares modules with price collection: {sorted(clash)}")
    out = {f"collector/{m}.py": f"collector/{m}.py" for m in sorted(code)}
    for f in (*(l for l in (HERE / "published_files.txt").read_text().split()), *RECORDS):
        if (draft / f).exists(): out[f] = f
    out[WORKFLOW] = "release/update-dividends.yml"; out["release/published_files.txt"] = "release/published_files.txt"
    return out


def backup(prod, folder):
    d = digest(prod); (folder / "files").mkdir(parents=True, exist_ok=True)
    for f in d: t = folder / "files" / f; t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(prod / f, t)
    (folder / "sha256.json").write_text(json.dumps(d, indent=1)); again = digest(folder / "files")
    if again != d: sys.exit("stop: the backup does not match production")
    print("BACKUP", len(d), "files; every checksum matches")


def apply(draft, prod):
    p = plan(draft)
    for t, s in p.items(): (prod / t).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(draft / s, prod / t)
    print("APPLIED", len(p), "files")


def verify(prod, folder, draft=HERE.parent):
    before = json.loads((folder / "sha256.json").read_text()); now = digest(prod); allowed = set(plan(draft))
    outside = sorted(f for f in before.keys() | now.keys() if before.get(f) != now.get(f) and f not in allowed)
    print("CHANGED OUTSIDE THE RELEASE", outside); return outside


def rollback(prod, folder):
    d = json.loads((folder / "sha256.json").read_text())
    allowed = set(plan(HERE.parent)); n = 0
    for f in allowed:      # price files keep whatever they have become since: only the release's own files go back
        if f in d: shutil.copy2(folder / "files" / f, prod / f); n += 1
        elif (prod / f).exists(): (prod / f).unlink(); n += 1
    print("ROLLED BACK", n, "files")


def unpack(archive, draft):
    """The rehearsed files (release_files.tar.xz) into a checkout of the draft, after checking that they are the ones that were rehearsed."""
    import tarfile
    want = (HERE / "release_files.sha256").read_text().split()[0]; got = hashlib.sha256(archive.read_bytes()).hexdigest()
    if want != got: sys.exit("the archive is not the rehearsed one")
    with tarfile.open(archive) as t: names = set(t.getnames()); t.extractall(draft, filter="data")
    for f in (draft / "release/published_files.txt").read_text().split():      # a leftover that was not part of the rehearsal is not part of the release
        if f not in names and (draft / f).exists(): (draft / f).unlink(); print("left out", f)
    print("UNPACKED", len(list(tarfile.open(archive))), "files; checksum matches")


if __name__ == "__main__":
    cmd, a, b = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    if cmd == "verify": sys.exit(1 if verify(a, b) else 0)
    {"backup": backup, "apply": apply, "rollback": rollback, "unpack": unpack}[cmd](a, b)
