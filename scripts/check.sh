#!/usr/bin/env bash
# The repo quality gate: offline tests, the coverage floor, and lint. The global
# pre-commit hook runs this before every commit, so keep it offline and quick.
# Live tests stay opt-in and never run here. Bypass one commit with --no-verify.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
cd "$(git rev-parse --show-toplevel)"
# Its own folder, so two runs at once do not write one coverage file.
COV_DIR=$(mktemp -d "${TMPDIR:-/tmp}/gephi-check.XXXXXX")
finished=0
cleanup() {
  rm -rf "$COV_DIR"
  # bash 3.2 can exit 0 when an error stops a set -u script after a trap is set.
  [[ $finished == 1 ]] || exit 1
}
trap cleanup EXIT
export COVERAGE_FILE="$COV_DIR/.coverage"

# The environment is untracked, so a checkout made for one run (the pre-push gate's worktree) has
# none. It then uses the main checkout's: the tools come from there, the code from here.
VENV="$PWD/mcp-server/.venv"
if [ ! -x "$VENV/bin/python" ]; then
  VENV="$(cd "$(git rev-parse --git-common-dir)/.." && pwd -P)/mcp-server/.venv"
fi
[ -x "$VENV/bin/python" ] || { echo "check.sh: no environment at mcp-server/.venv (cd mcp-server && uv sync)" >&2; exit 1; }
RUFF=ruff
[ -x "$VENV/bin/ruff" ] && RUFF="$VENV/bin/ruff"
(cd mcp-server && "$RUFF" check . ../plugins/gephi-network-analysis/tests)
# Incremental, so a second run takes well under a second. The viewer is named for the reason
# given in ci.yml.
(cd mcp-server && "$VENV/bin/mypy" ./*.py gephi_mcp_viewer)
# The provers need tools this gate does not; the stamp says whether they passed on these models.
"$VENV/bin/python" -B formal/stamp.py --check
(cd mcp-server && "$VENV/bin/bandit" -q -c pyproject.toml -r .)
(cd mcp-server && PYTHONPATH=. "$VENV/bin/python" -m pytest -q -p no:cacheprovider --cov)
bash plugins/claude-code/scripts/test-check-gephi.sh >/dev/null
# The same script and workflow lint CI runs, so a push does not go red on a lint
# that never ran here. Skipped with a warning on a Mac without the tool.
if command -v shellcheck >/dev/null; then
  shellcheck install.sh scripts/*.sh plugins/claude-code/scripts/*.sh
else
  echo "check.sh: shellcheck not installed; CI will run it" >&2
fi
if command -v actionlint >/dev/null; then actionlint; else echo "check.sh: actionlint not installed; CI will run it" >&2; fi
"$VENV/bin/python" -m unittest discover -s plugins/gephi-network-analysis/tests >/dev/null 2>&1 \
  || "$VENV/bin/python" -m unittest discover -s plugins/gephi-network-analysis/tests
# The Java build takes a minute, so it runs only when plugin sources are staged
# (CI runs it on every push regardless).
if grep -q '^gephi-ai-plugin/' <<<"$(git diff --cached --name-only)"; then
  (cd gephi-ai-plugin && JAVA_HOME=$(/usr/libexec/java_home -v 21) \
     mvn -B -q -o -Dmaven.antrun.skip=true verify)
fi
finished=1
