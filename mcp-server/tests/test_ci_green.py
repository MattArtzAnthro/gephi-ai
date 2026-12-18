"""scripts/ci-green.sh: nothing is published from a commit until CI has passed on it.

v1.26.0 reached PyPI and its GitHub release from a commit whose CI was red. The script runs CI
on the pushed release branch and fails unless every job passed. These tests stand fake `gh` and
`git` commands in for the real ones and prove each way the gate can refuse.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SHA = "0123456789abcdef0123456789abcdef01234567"

FAKE_GH = r"""#!/usr/bin/env bash
# Answers in JSON and applies the script's own --jq filter with real jq, as gh does, so a wrong
# field name or column order in the script fails here as it would against GitHub.
echo "$*" >> "$FAKE_LOG"
filter=""
prev=""
for arg in "$@"; do [ "$prev" = "--jq" ] && filter=$arg; prev=$arg; done
case "$1 $2" in
  "workflow run") exit 0 ;;
  "run list") printf '[{"databaseId": 41, "headSha": "%s"}, {"databaseId": 42, "headSha": "%s"}]' \
                "$(printf 'e%.0s' {1..40})" "$FAKE_RUN_SHA" | jq -r "$filter" ;;
  "run watch") exit 1 ;;
  "run view") [ -n "${FAKE_VIEW_FAILS:-}" ] && exit 1; printf '%s' "$FAKE_JOBS" | jq -r "$filter" ;;
esac
"""

FAKE_GIT = r"""#!/usr/bin/env bash
[ "$1" = ls-remote ] && [ -n "$FAKE_BRANCH_SHA" ] && printf '%s\trefs/heads/x\n' "$FAKE_BRANCH_SHA"
exit 0
"""


def _gate(tmp_path, jobs, *args, run_sha=SHA, branch_sha=SHA, view_fails=False):
    if os.name == "nt" or shutil.which("bash") is None:
        pytest.skip("the release scripts run on macOS and Linux")
    if shutil.which("jq") is None:
        pytest.skip("the stand-in for gh applies the script's --jq filters with jq")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, body in (("gh", FAKE_GH), ("git", FAKE_GIT)):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    log = tmp_path / "gh.log"
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
           "FAKE_LOG": str(log), "FAKE_JOBS": json.dumps({"jobs": [{"conclusion": c, "name": n} for c, n in jobs]}),
           "FAKE_RUN_SHA": run_sha, "FAKE_BRANCH_SHA": branch_sha,
           "CI_GREEN_POLL_SECONDS": "0", "CI_GREEN_TRIES": "2"}
    if view_fails:
        env["FAKE_VIEW_FAILS"] = "1"
    run = subprocess.run(["bash", str(REPO / "scripts/ci-green.sh"), *args], env=env,
                         capture_output=True, text=True, timeout=30)
    return run, log.read_text() if log.exists() else ""


GREEN = [("success", "Gephi plugin (JUnit + checkstyle, Java 17)"),
         ("skipped", "Fix commits carry tests"),
         ("success", "Desktop bundle entry point (ubuntu-latest)")]


def test_a_green_run_passes_and_ci_ran_on_the_branch(tmp_path):
    run, log = _gate(tmp_path, GREEN, "release/v9.9.9")
    assert run.returncode == 0, run.stderr
    assert "CI passed on 0123456" in run.stdout
    assert "workflow run ci.yml --ref release/v9.9.9" in log


def test_a_failed_job_fails_the_gate_and_is_named(tmp_path):
    jobs = [*GREEN, ("failure", "MCP server (pytest, ruff, mypy, Python 3.11)")]
    run, _ = _gate(tmp_path, jobs, "release/v9.9.9")
    assert run.returncode == 1
    assert "FAILED: MCP server (pytest, ruff, mypy, Python 3.11) (failure)" in run.stderr
    assert "publish nothing" in run.stderr


def test_an_allowed_job_may_fail(tmp_path):
    jobs = [*GREEN[:2], ("failure", "Desktop bundle entry point (ubuntu-latest)")]
    run, _ = _gate(tmp_path, jobs, "release/v9.9.9",
                   "--allow-job", "Desktop bundle entry point (ubuntu-latest)")
    assert run.returncode == 0, run.stderr
    assert "allowed: Desktop bundle entry point (ubuntu-latest) (failure)" in run.stdout


def test_allowing_one_job_excuses_no_other(tmp_path):
    jobs = [*GREEN, ("failure", "Gephi plugin (JUnit + checkstyle, Java 21)")]
    run, _ = _gate(tmp_path, jobs, "release/v9.9.9",
                   "--allow-job", "Desktop bundle entry point (ubuntu-latest)")
    assert run.returncode == 1
    assert "Java 21" in run.stderr


@pytest.mark.parametrize("conclusion", ["", "cancelled", "timed_out"])
def test_a_job_that_did_not_succeed_fails_the_gate(tmp_path, conclusion):
    run, _ = _gate(tmp_path, [*GREEN, (conclusion, "Codex plugin (manifest + parity)")], "b")
    assert run.returncode == 1
    assert "FAILED: Codex plugin" in run.stderr


def test_a_run_with_no_jobs_is_not_a_pass(tmp_path):
    run, _ = _gate(tmp_path, [], "b")
    assert run.returncode == 1
    assert "lists no jobs" in run.stderr


def test_a_failed_read_of_the_run_is_not_a_pass(tmp_path):
    run, log = _gate(tmp_path, GREEN, "b", view_fails=True)
    # The gate got as far as reading the run, and refused there: any nonzero code would also
    # come from a script that is missing or broken (127), which proves nothing.
    assert run.returncode == 1
    assert "waiting for CI run 42" in run.stdout
    assert "run view 42" in log
    assert "CI passed" not in run.stdout


def test_a_run_on_another_commit_does_not_count(tmp_path):
    run, _ = _gate(tmp_path, GREEN, "b", run_sha="f" * 40)
    assert run.returncode == 1
    assert "CI did not start on b (0123456789abcdef" in run.stderr


def test_a_branch_that_was_not_pushed_fails(tmp_path):
    run, log = _gate(tmp_path, GREEN, "b", branch_sha="")
    assert run.returncode == 1
    assert "no branch 'b' on origin" in run.stderr
    assert log == ""  # CI was not started for nothing


@pytest.mark.parametrize("args", [[], ["b", "--allow-job"], ["b", "--other"]])
def test_a_usage_error_exits_2(tmp_path, args):
    run, _ = _gate(tmp_path, GREEN, *args)
    assert run.returncode == 2
    assert "usage:" in run.stderr
