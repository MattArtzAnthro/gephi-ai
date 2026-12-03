"""The last reachable lines and branches no test ran.

Each is a small decision: what a version too long to read compares as, what an undo snapshot's
name gives back when it is not a snapshot's name, what happens to a reply that is not a
dictionary, a workspace that is gone when the scratch copy is cleaned up, a failed switch back
that nobody asked to hear about, where the probe overlay lives, a corpus of no documents, and
attribute declarations with pieces missing.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import conftest

import gephi_mcp
import stats_integrity
import text_network
from gephi_mcp_viewer import parse_gexf

SERVER = Path(gephi_mcp.__file__).resolve().parent


# ── versions ──────────────────────────────────────────────────────────────

def test_a_version_too_long_to_read_as_a_number_is_not_behind():
    # Python refuses to turn more than 4,300 digits into an int; that refusal must not escape
    # the health check, and "cannot tell" is not "behind".
    endless = "9" * 5000
    assert gephi_mcp._is_behind(endless, "1.0.0") is False
    assert gephi_mcp._is_behind("1.0.0", endless) is False


def test_the_server_starts_from_source_with_no_installed_version():
    # Run from a checkout that was never installed, there is no distribution to ask for a
    # version. The server must import, and report no version instead of failing.
    program = (
        "import importlib.metadata as m\n"
        "real = m.version\n"
        "def missing(name):\n"
        "    if name == 'gephi-ai':\n"
        "        raise m.PackageNotFoundError(name)\n"
        "    return real(name)\n"
        "m.version = missing\n"
        "import gephi_mcp\n"
        "print(repr(gephi_mcp.__version__), gephi_mcp._is_behind(gephi_mcp.__version__, '99.0.0'))\n")
    done = subprocess.run([sys.executable, "-c", program], cwd=SERVER, capture_output=True,  # noqa: S603
                          text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "None False"


# ── undo bookkeeping ──────────────────────────────────────────────────────

def test_the_original_name_of_a_snapshot_and_of_a_workspace_that_is_not_one():
    assert gephi_mcp._original_name("[undo] Field notes (before merge_nodes)") == "Field notes"
    assert gephi_mcp._original_name("Field notes (before merge_nodes)") == "Field notes"
    assert gephi_mcp._original_name("Field notes") == "Field notes"
    assert gephi_mcp._original_name("[undo] Field notes") == "Field notes"


def test_undo_availability_is_added_to_a_reply_and_a_non_reply_is_passed_on():
    assert gephi_mcp._with_undo({"success": True}, True) == {"success": True, "undo_available": True}
    assert gephi_mcp._with_undo({"success": True}, False)["undo_available"] is False
    assert gephi_mcp._with_undo("Gephi sent text", True) == "Gephi sent text"
    assert gephi_mcp._with_undo(None, True) is None


# ── the scratch copy of gephi_whatif ──────────────────────────────────────

async def test_cleanup_keeps_the_copy_when_the_original_is_gone(monkeypatch):
    """With the original workspace no longer listed there is nowhere to switch back to, and the
    copy may be the last copy of the graph: no switch is sent, nothing is deleted, and the reply
    claims neither a return nor a deletion. (A copy with what-if edits is also renamed; see
    test_whatif_original_gone.py.)"""
    calls = []

    async def request(method, endpoint, params=None, json_data=None, timeout=None):
        calls.append((method, endpoint, params, json_data))
        if endpoint == "/workspace/list":
            return {"success": True, "workspaces": [{"id": 5}, {"id": 9}]}
        return {"success": True}

    monkeypatch.setattr(gephi_mcp.gephi, "request", request)

    info = await gephi_mcp._cleanup_scratch(scratch_id=9, orig_id=3)

    assert info == {"scratch_deleted": False, "returned_to_workspace_id": None}
    assert [c[1] for c in calls] == ["/workspace/list", "/workspace/list"]


async def test_cleanup_returns_to_the_original_before_deleting_the_copy(monkeypatch):
    calls = []

    async def request(method, endpoint, params=None, json_data=None, timeout=None):
        calls.append((method, endpoint, params, json_data))
        if endpoint == "/workspace/list":
            return {"success": True, "workspaces": [{"id": 3}, {"id": 9}]}
        return {"success": True}

    monkeypatch.setattr(gephi_mcp.gephi, "request", request)

    info = await gephi_mcp._cleanup_scratch(scratch_id=9, orig_id=3)

    assert info == {"scratch_deleted": True, "returned_to_workspace_id": 3}
    assert [c[1] for c in calls] == ["/workspace/list", "/workspace/switch", "/workspace/list",
                                     "/workspace/delete"]
    assert calls[1][3] == {"index": 0}


# ── reading another workspace ─────────────────────────────────────────────

GEXF = ('<gexf xmlns="http://gexf.net/1.3"><graph><nodes><node id="a"/><node id="b"/></nodes>'
        '<edges><edge source="a" target="b"/></edges></graph></gexf>')


async def test_a_failed_switch_back_ends_the_record_even_when_no_list_was_given(monkeypatch):
    """The caller may not want the list of workspaces left on screen. The methods record still
    has to end, because the graph on screen may no longer be the one it describes."""
    switches = []

    async def request(method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == "/workspace/list":
            return {"success": True, "workspaces": [{"id": 1, "current": True}, {"id": 2}]}
        if endpoint == "/workspace/switch":
            switches.append(json_data["index"])
            return {"success": len(switches) == 1}  # there, but not back
        if endpoint == "/export/gexf":
            return {"success": True, "content": GEXF}
        raise AssertionError(f"unexpected request {method} {endpoint}")

    monkeypatch.setattr(gephi_mcp.gephi, "request", request)
    gephi_mcp.LEDGER.record("statistic", metric="degree")

    graph = await gephi_mcp._read_graph(1)

    assert graph is not None and {n["key"] for n in graph["nodes"]} == {"a", "b"}
    assert switches == [1, 0]
    receipt = gephi_mcp.LEDGER.receipt()
    assert receipt["statistics"] == [] and len(receipt["earlier"]) == 1
    assert receipt["earlier"][0]["statistics"] == [{"metric": "degree", "params": {}}]

    stranded: list[int] = []
    switches.clear()
    await gephi_mcp._read_graph(1, stranded)
    assert stranded == [1]


# ── the probe overlay ─────────────────────────────────────────────────────

def test_probe_verdicts_are_kept_beside_the_register_under_their_own_name():
    # Every test runs with this lookup pointed elsewhere, so the real one is kept by conftest.
    path = conftest.REAL_LOCAL_OVERLAY_PATH()
    assert path == stats_integrity.REGISTER_PATH.parent / "caveats.local.json"
    assert path != stats_integrity.REGISTER_PATH
    assert stats_integrity.local_overlay_path() != path, "tests must not read this machine's verdicts"


# ── a corpus with nothing in it ───────────────────────────────────────────

def test_no_documents_make_an_empty_network_and_no_candidates():
    built = text_network.build_cooccurrence_graph([], min_edge_weight=1)
    assert built["nodes"] == [] and built["edges"] == []
    assert built["stats"]["self_referential_candidates"] == []
    assert built["stats"]["document_count"] == 0 and built["stats"]["unique_words"] == 0
    json.dumps(built)


# ── attribute declarations with pieces missing ────────────────────────────

def test_a_declaration_with_an_empty_default_or_other_children_is_read_without_a_default():
    doc = ('<gexf xmlns="http://gexf.net/1.3"><graph>'
           '<attributes class="node">'
           '<attribute id="role" title="Role" type="string"><default></default></attribute>'
           '<attribute id="rank" title="Rank" type="string"><options>a|b</options>'
           '<default>b</default></attribute>'
           '<attribute id="" title="" type="string"/>'
           '</attributes>'
           '<nodes><node id="n1"><attvalues><attvalue for="role" value="chair"/></attvalues></node>'
           '<node id="n2"/></nodes><edges/></graph></gexf>')

    graph = parse_gexf(doc)

    by_key = {n["key"]: n["attributes"] for n in graph["nodes"]}
    assert by_key["n1"] == {"Role": "chair", "Rank": "b"}
    assert by_key["n2"] == {"Rank": "b"}, "an empty default is no default"
    assert "" not in graph["attr_key"], "a declaration with no id and no title names no column"
    assert graph["attr_key"]["role"] == "Role" and graph["attr_key"]["rank"] == "Rank"
