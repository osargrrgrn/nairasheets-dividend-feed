#!/usr/bin/env bash
# Commit generated files and publish them without ever ignoring a failed git step.
#
# usage: REBUILD='command that regenerates the files' bash collector/commit_and_push.sh "message" file...
#
# Every git command is checked. If main moved or the rebase conflicts, our commit is discarded, the checkout is
# reset to the latest main and REBUILD regenerates the files on top of it (the recorder is repeat-safe), then it
# tries again. After four failed attempts, or if anything that must succeed fails, the job fails loudly instead of
# leaving the archive half-updated.
set -uo pipefail
msg="$1"; shift

die() { echo "::error::$*"; exit 1; }

git config user.name "github-actions[bot]"  || die "git config user.name failed"
git config user.email "github-actions[bot]@users.noreply.github.com" || die "git config user.email failed"

for attempt in 1 2 3 4; do
  git add -- "$@" || die "git add failed"
  if git diff --cached --quiet; then echo "nothing to commit"; exit 0; fi
  git commit -q -m "$msg" || die "git commit failed"

  if git fetch -q origin main && git rebase -q origin/main && git push -q origin HEAD:main; then
    echo "published (attempt $attempt)"; exit 0
  fi

  echo "::warning::publish attempt $attempt failed (main moved, a conflict, or a network error); rebuilding on the latest main"
  git rebase --abort 2>/dev/null || true                 # nothing to abort if the rebase never started
  git fetch -q origin main || die "git fetch failed; cannot rebuild on the latest main"
  git reset -q --hard origin/main || die "git reset failed"
  if [ -n "${REBUILD:-}" ]; then
    bash -c "$REBUILD" || die "rebuild failed"
  fi
done
die "could not publish after 4 attempts"
