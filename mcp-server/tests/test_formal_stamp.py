"""scripts/check.sh and CI pass only on models the provers have passed on: formal/stamp.py compares
the files under formal/ with formal/stamp.json, which formal/check.sh writes. These tests hold the
gate to that, and show it can fail. They need no prover."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def project(tmp_path):
    """The models and the files they describe, on their own."""
    shutil.copytree(ROOT / "formal", tmp_path / "formal",
                    ignore=shutil.ignore_patterns(".lake", "__pycache__"))
    for line in (ROOT / "formal" / "modeled.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            (tmp_path / line).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / line).write_text("", encoding="utf-8")
    return tmp_path


def check(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(ROOT / "formal" / "stamp.py"), "--root",
                           str(root), "--check"], capture_output=True, text=True)


def test_the_provers_passed_on_the_models_as_they_are():
    done = check(ROOT)
    assert done.returncode == 0, done.stderr


def test_an_edited_model_fails_until_it_is_proved(project):
    assert check(project).returncode == 0
    model = project / "formal" / "GephiModel" / "Ledger.lean"
    text = model.read_text(encoding="utf-8")
    model.write_text(text.replace("earlierKept : Nat := 20", "earlierKept : Nat := 21"),
                     encoding="utf-8")
    done = check(project)
    assert done.returncode == 1 and "changed: formal/GephiModel/Ledger.lean" in done.stderr


def test_a_missing_stamp_fails(project):
    (project / "formal" / "stamp.json").unlink()
    assert check(project).returncode == 1


def test_a_renamed_code_file_fails(project):
    (project / "mcp-server" / "session_ledger.py").unlink()
    done = check(project)
    assert done.returncode == 1 and "session_ledger.py matches no file" in done.stderr


@pytest.mark.parametrize("gate", ["scripts/check.sh", ".github/workflows/ci.yml"])
def test_the_gate_and_ci_run_the_check(gate):
    lines = (ROOT / gate).read_text(encoding="utf-8").splitlines()
    ran = [line for line in lines if "formal/stamp.py --check" in line
           and not line.lstrip().startswith("#")]
    assert len(ran) == 1 and "||" not in ran[0]


@pytest.mark.parametrize("put_back", [False, True])
def test_a_model_edited_while_the_provers_run_is_not_stamped(project, tmp_path, put_back):
    stamp, snap = project / "formal" / "stamp.json", tmp_path / "snap.json"
    before = stamp.read_bytes()

    def run(*args):
        return subprocess.run([sys.executable, "-B", str(ROOT / "formal" / "stamp.py"), "--root",
                               str(project), *args, "--snapshot", str(snap)],
                              capture_output=True, text=True)

    assert run().returncode == 0
    model = project / "formal" / "GephiModel" / "Ledger.lean"
    text = model.read_text(encoding="utf-8")
    model.write_text(text + "\n-- edited\n", encoding="utf-8")
    if put_back:
        model.write_text(text, encoding="utf-8")
    done = run("--write")
    assert done.returncode == 1 and "changed while the provers ran" in done.stderr
    assert stamp.read_bytes() == before
