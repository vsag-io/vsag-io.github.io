#!/usr/bin/env bash
# Use a shallow worktree so builds never need the archive's full commit history.
set -euo pipefail
archive=$1
remote=$(git ls-remote --heads origin refs/heads/status-data)
if [[ -n "$remote" ]]; then
  git fetch --depth=1 origin refs/heads/status-data
  git worktree add --detach "$archive" FETCH_HEAD
else
  git worktree add --orphan -b status-data "$archive"
  cp -R status/history "$archive/history"
fi
