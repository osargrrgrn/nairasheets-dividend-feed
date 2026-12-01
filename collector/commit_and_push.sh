#!/usr/bin/env bash
# Commit generated files and publish them without ever ignoring a failed rebase.
#
# usage: REBUILD='command that regenerates the files' bash collector/commit_and_push.sh "message" file...
#
# If main moved or the rebase conflicts, our commit is discarded, the checkout is reset to the latest main and
# REBUILD regenerates the files on top of it (the recorder is repeat-safe), then it tries again. After four
# failed attempts the job fails loudly instead of leaving the archive half-updated.
set -uo pipefail
msg="$1"; shift
git config user.name "github-actions[bot]"
git config user.email "github-actions[bot]@users.noreply.github.com"

for attempt in 1 2 3 4; do
  git add "$@"
  if git diff --cached --quiet; then echo "nothing to commit"; exit 0; fi
  git commit -q -m "$msg"
  if git fetch -q origin main && git rebase -q origin/main && git push -q origin HEAD:main; then
    echo "published (attempt $attempt)"; exit 0
  fi
  echo "::warning::publish attempt $attempt failed (main moved or a conflict); rebuilding on the latest main"
  git rebase --abort 2>/dev/null || true
  git fetch -q origin main || true
  git reset -q --hard origin/main
  if [ -n "${REBUILD:-}" ]; then
    bash -c "$REBUILD" || { echo "::error::rebuild failed"; exit 1; }
  fi
done
echo "::error::could not publish after 4 attempts"
exit 1
