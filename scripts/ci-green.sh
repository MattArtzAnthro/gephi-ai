#!/usr/bin/env bash
# Run CI on a pushed branch and wait for it, so nothing from a commit is published until CI has
# passed on that exact commit. A PyPI version cannot be unpublished, and latest.json tells users
# to update the moment it reaches main, so this runs before either (RELEASING.md, step 6).
#
#   scripts/ci-green.sh <branch> [--allow-job "<job name>"]...
#
# --allow-job names a job whose failure is expected and does not count: before the server is on
# PyPI, "Desktop bundle entry point (ubuntu-latest)" cannot build the bundle. Every other job
# must succeed or be skipped. Exits 0 when CI passed, 1 when it did not, 2 on a usage error.
set -euo pipefail

usage() { echo "usage: scripts/ci-green.sh <branch> [--allow-job \"<job name>\"]..." >&2; exit 2; }
[ $# -ge 1 ] || usage
branch=$1
shift
allowed=()
while [ $# -gt 0 ]; do
  case $1 in
    --allow-job) [ $# -ge 2 ] || usage; allowed+=("$2"); shift 2 ;;
    *) usage ;;
  esac
done
POLL=${CI_GREEN_POLL_SECONDS:-5}
TRIES=${CI_GREEN_TRIES:-60}

sha=$(git ls-remote origin "refs/heads/$branch" | cut -f1)
[ -n "$sha" ] || { echo "ci-green: no branch '$branch' on origin; push it first" >&2; exit 1; }

gh workflow run ci.yml --ref "$branch" >/dev/null
run=""
for _ in $(seq "$TRIES"); do
  run=$(gh run list --workflow ci.yml --branch "$branch" --event workflow_dispatch --limit 20 \
          --json databaseId,headSha --jq ".[] | select(.headSha == \"$sha\") | .databaseId" | head -n1)
  [ -n "$run" ] && break
  sleep "$POLL"
done
[ -n "$run" ] || { echo "ci-green: CI did not start on $branch ($sha)" >&2; exit 1; }
echo "ci-green: waiting for CI run $run on $branch (${sha:0:7})"
gh run watch "$run" --interval 30 >/dev/null 2>&1 || true

# Read into a variable first: a failed `gh` then stops the script, and a run that lists no jobs
# is a failure rather than a pass with nothing checked. The name comes first: an unfinished job
# has an empty conclusion, and read would shift the name into its place.
jobs=$(gh run view "$run" --json jobs --jq '.jobs[] | [.name, .conclusion] | @tsv')
[ -n "$jobs" ] || { echo "ci-green: CI run $run lists no jobs" >&2; exit 1; }
failed=0
while IFS=$'\t' read -r name conclusion; do
  [ -n "$name" ] || continue
  case $conclusion in
    success|skipped) continue ;;
  esac
  for job in ${allowed[@]+"${allowed[@]}"}; do
    if [ "$job" = "$name" ]; then
      echo "ci-green: allowed: $name ($conclusion)"
      continue 2
    fi
  done
  echo "ci-green: FAILED: $name (${conclusion:-not finished})" >&2
  failed=1
done <<< "$jobs"

if [ "$failed" -ne 0 ]; then
  echo "ci-green: CI did not pass on ${sha:0:7}; publish nothing from it" >&2
  exit 1
fi
echo "ci-green: CI passed on ${sha:0:7}"
