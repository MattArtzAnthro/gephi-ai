#!/usr/bin/env bash
# Runs every prover: builds the Lean model and checks every theorem rests only on Lean's three
# standard axioms, then runs the TLA+ models (tla/check.sh). When all of them pass it writes
# stamp.json, which scripts/check.sh and CI compare with the files. Nothing else writes the stamp.
# It is written from a snapshot taken first, and refused when a file changed during the run.
# Exit 1 on any failure. .lake/ is deleted on exit.
# Needs Lean 4.36.0 (LEAN_LAKE, or a release unpacked into ~/.local/lean) and what tla/check.sh needs.
set -euo pipefail
cd "$(dirname "$0")"
finished=0
snap=$(mktemp "${TMPDIR:-/tmp}/formal-snapshot.XXXXXX")
cleanup() {
  rm -rf "$snap" .lake
  # bash 3.2 can exit 0 when an error stops a set -u script after a trap is set.
  [[ $finished == 1 ]] || exit 1
}
trap cleanup EXIT
python3 -B stamp.py --snapshot "$snap"

lake_bin=${LEAN_LAKE:-}
if [[ -z "$lake_bin" ]]; then
  for d in "$HOME"/.local/lean/*/bin; do [[ -x "$d/lake" ]] && lake_bin="$d/lake"; done
fi
if [[ -z "$lake_bin" || ! -x "$lake_bin" ]]; then
  echo "formal: FAILED: no Lean toolchain (set LEAN_LAKE, or unpack a release into ~/.local/lean)" >&2
  exit 1
fi
PATH="$(dirname "$lake_bin"):$PATH"
export PATH
echo "== lean: $(lean --version)"

if grep -rnE '\bsorry\b|native_decide|^\s*axiom\b' GephiModel GephiModel.lean; then
  echo "formal: FAILED: sorry, native_decide or a new axiom in the sources" >&2
  exit 1
fi
if ! build=$("$lake_bin" build 2>&1); then
  echo "$build" | grep -E 'error' | head -20 >&2
  echo "formal: FAILED: lake build" >&2
  exit 1
fi
echo "$build" | tail -1

theorems=$(grep -h '^theorem' GephiModel/*.lean | awk '{print $2}' | sort)
listed=$(grep -oE '#print axioms GephiModel\.[A-Za-z0-9_]+' axioms.lean | sed 's/.*\.//' | sort)
if [[ "$theorems" != "$listed" ]]; then
  echo "formal: FAILED: axioms.lean does not list exactly the theorems in GephiModel/" >&2
  exit 1
fi
axioms=$("$lake_bin" env lean axioms.lean 2>&1)
bad=$(echo "$axioms" | grep -oE "depends on axioms: \[[^]]*\]" | sed 's/.*\[//; s/\]//' | tr ',' '\n' \
  | sed 's/ //g' | grep -vE '^(propext|Classical.choice|Quot.sound)$' || true)
if [[ -n "$bad" ]] || [[ $(echo "$axioms" | grep -c "axioms\|does not depend") -ne $(echo "$theorems" | wc -l) ]]; then
  echo "$axioms" >&2
  echo "formal: FAILED: unexpected axioms or an unchecked theorem: ${bad:-}" >&2
  exit 1
fi
echo "   $(echo "$theorems" | wc -l | tr -d ' ') theorems, standard axioms only"
echo "== tla"
bash tla/check.sh || { echo "formal: FAILED at tla/check.sh" >&2; exit 1; }
python3 -B stamp.py --write --snapshot "$snap"
finished=1
echo "formal: ok"
