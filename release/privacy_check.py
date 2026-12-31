"""Nothing personal may enter this public repository. Run before every upload and as part of the tests:

    python release/privacy_check.py [folder] [--private FILE]

It stops on workbooks, pictures and databases, on a sentence that puts a money figure beside somebody's own portfolio, on a list of trades, and on a personal e-mail address in files written for the
project. --private names a file outside the repository with exact values that must never appear, one per line. The values are never printed, only where they stand. Archives are opened and read too."""
import io, re, subprocess, sys, tarfile
from pathlib import Path

BINARY = re.compile(r"(?i)\.(xlsx?|xlsm|ods|numbers|png|jpe?g|webp|gif|heic|pdf|docx?|sqlite3?|db|zip|7z|env|pem|key)$")
MONEY = r"(?:₦|NGN|\bN|\$|USD)\s?\d[\d,]*(?:\.\d+)?"
OWNER = r"(?:\b(?:my|your|his|her|owner'?s?|private|personal|real|live|test)\s+(?:\w+\s+){0,2}(?:portfolio|holdings?|account|dividends received|workbook)\b)"
OWN_FIGURE = re.compile(rf"(?i){OWNER}[^\n]{{0,160}}{MONEY}|{MONEY}[^\n]{{0,80}}{OWNER}")
SOURCE = re.compile(r"(?i)\bcowrywise\b|private-fixtures/|/mnt/user-data/")
TRADE = re.compile(r"(?im)^\W*\d{4}-\d\d-\d\d\W+[A-Z0-9]{2,12}\W+(?:BUY|SELL)\W+\d[\d,.]*\W+\d[\d,.]*")
MAIL = re.compile(r"(?i)\b[a-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook|icloud)\.[a-z.]+\b")
OURS = re.compile(r"\.(?:md|py|ya?ml|toml|sh)$")
SELF = {"release/privacy_check.py", "tests/test_privacy.py"}


def problems(name, text, private=()):
    out = []
    for i, line in enumerate(text.split("\n"), 1):
        line = line[:20000]
        if any(v in line for v in private): out.append((name, i, "a value from the private list"))
        if name in SELF: continue
        if SOURCE.search(line): out.append((name, i, "names a private source"))
        if OURS.search(name) and OWN_FIGURE.search(line): out.append((name, i, "a money figure beside somebody's own portfolio"))
        if OURS.search(name) and MAIL.search(line): out.append((name, i, "a personal e-mail address"))
        if TRADE.search(line): out.append((name, i, "looks like a trade"))
    return out


def scan(files, private=()):
    """files = [(name, bytes)]"""
    out = []
    for name, data in files:
        if BINARY.search(name): out.append((name, 0, "a kind of file that does not belong here")); continue
        if re.search(r"\.tar(\.\w+)?$", name):
            with tarfile.open(fileobj=io.BytesIO(data)) as t: out += scan([(f"{name}>{m.name}", t.extractfile(m).read()) for m in t if m.isfile()], private)
            continue
        out += problems(name, data.decode("utf-8", "ignore"), private)
    return out


def tracked(root):
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True)
    names = [n for n in r.stdout.decode().split("\0") if n] if r.returncode == 0 else [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]
    return [(n, (root / n).read_bytes()) for n in names if (root / n).is_file()]


if __name__ == "__main__":
    a = sys.argv[1:]; private = ()
    if "--private" in a: i = a.index("--private"); private = tuple(v.strip() for v in Path(a[i + 1]).read_text().splitlines() if v.strip()); del a[i:i + 2]
    found = scan(tracked(Path(a[0] if a else ".")), private)
    for f in found[:60]: print("PRIVATE?", *f)
    print("files clean" if not found else f"{len(found)} places to look at"); sys.exit(bool(found))
