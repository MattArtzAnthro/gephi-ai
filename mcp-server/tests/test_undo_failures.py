"""Snapshot and undo when Gephi stops answering, or a workspace goes away, part way through.

Undo is several workspace calls in a row, and each one can be refused or find the workspaces
changed since the last listing. Each step that fails has to end the tool with what went wrong,
and must not go on to delete or rename a workspace it can no longer identify.
"""

import pytest
from test_undo import Recorder, endpoints, out_of, ws, ws_list
from test_workspace_and_layout_guards import deleted, take_snapshot

import gephi_mcp

SNAP = "[undo] A (before snapshot)"
UNAVAILABLE = {"success": False, "error": "Request timed out"}


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    monkeypatch.setattr(gephi_mcp, "_undo_source", None)
    gephi_mcp.LEDGER.reset()
    return r


def renamed(rec):
    return [c["json"] for c in rec.calls if c["endpoint"] == "/workspace/rename"]


# ── gephi_snapshot ───────────────────────────────────────────────────────

async def test_snapshot_with_no_workspace_on_screen_says_so_and_copies_nothing(rec):
    rec.responses = [ws_list(ws(1, "A"), ws(2, "B"))]

    out = await out_of(gephi_mcp.gephi_snapshot)

    assert out == {"success": False, "error": "no current workspace"}
    assert endpoints(rec) == ["/workspace/list"]


async def test_snapshot_stops_when_the_workspaces_cannot_be_listed_after_the_old_one_went(rec):
    """The old snapshot is deleted first, which shifts every index. Without a fresh list the
    index of the workspace to copy is unknown, so nothing may be duplicated."""
    rec.responses = [
        ws_list(ws(9, "[undo] A (before clear_graph)"), ws(1, "A", current=True)),
        {"success": True},                       # the old snapshot is deleted
        dict(UNAVAILABLE),
    ]

    out = await out_of(gephi_mcp.gephi_snapshot)

    assert out == {"success": False, "error": "workspace list unavailable"}
    assert "/workspace/duplicate" not in endpoints(rec)


async def test_snapshot_stops_when_the_workspace_on_screen_was_closed_meanwhile(rec):
    rec.responses = [
        ws_list(ws(9, "[undo] A (before clear_graph)"), ws(1, "A", current=True)),
        {"success": True},
        ws_list(ws(2, "B", current=True)),       # A was closed by hand in between
    ]

    out = await out_of(gephi_mcp.gephi_snapshot)

    assert out == {"success": False, "error": "current workspace disappeared mid-snapshot"}
    assert "/workspace/duplicate" not in endpoints(rec), "another workspace was copied instead"


# ── gephi_undo ───────────────────────────────────────────────────────────

async def test_undo_when_the_workspaces_cannot_be_listed_changes_nothing(rec):
    rec.responses = [dict(UNAVAILABLE)]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out == {"success": False, "error": "workspace list unavailable"}
    assert endpoints(rec) == ["/workspace/list"]


async def test_undo_restores_the_name_of_a_snapshot_that_names_no_operation(rec):
    """A snapshot renamed by hand to '[undo] Alpha' still goes back to 'Alpha'."""
    rec.responses = [ws_list(ws(9, "[undo] Alpha", current=True)), {"success": True}]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out["restored"] == "Alpha"
    assert renamed(rec) == [{"index": 0, "name": "Alpha"}]


async def test_undo_keeps_brackets_that_belong_to_the_workspace_name(rec):
    rec.responses = [
        ws_list(ws(9, "[undo] Survey (before 2020) (before merge_nodes)", current=True)),
        {"success": True},
    ]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out["restored"] == "Survey (before 2020)"


async def test_undo_on_the_snapshot_passes_on_a_refused_rename_and_deletes_nothing(rec):
    await take_snapshot(rec)
    refusal = {"success": False, "error": "A workspace named A already exists"}
    rec.responses = [ws_list(ws(1, "A"), ws(2, "B"), ws(3, SNAP, current=True)), dict(refusal)]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out == refusal
    assert deleted(rec) == [], "the changed workspace went although the snapshot kept its undo name"


async def test_undo_on_the_snapshot_succeeds_when_its_source_is_already_closed(rec):
    await take_snapshot(rec)
    listed = ws_list(ws(2, "B"), ws(3, SNAP, current=True))
    rec.responses = [listed, {"success": True}, listed]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out["success"] is True and out["restored"] == "A"
    assert renamed(rec) == [{"index": 1, "name": "A"}]
    assert deleted(rec) == [], "B is not the workspace the snapshot was copied from"


async def test_undo_succeeds_when_the_source_was_closed_after_the_switch(rec):
    await take_snapshot(rec)
    before = ws_list(ws(1, "A", current=True), ws(2, "B"), ws(3, SNAP))
    after = ws_list(ws(2, "B"), ws(3, SNAP, current=True))
    rec.responses = [before, {"success": True}, after, after, {"success": True}]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out["success"] is True and out["restored"] == "A"
    assert deleted(rec) == []
    assert renamed(rec) == [{"index": 1, "name": "A"}]


async def test_undo_reports_when_the_workspaces_cannot_be_listed_after_the_switch(rec):
    """Without a list there is no index for the changed workspace or for the snapshot, so neither
    is deleted or renamed on a guess."""
    await take_snapshot(rec)
    rec.responses = [ws_list(ws(1, "A", current=True), ws(2, "B"), ws(3, SNAP)),
                     {"success": True}, dict(UNAVAILABLE), dict(UNAVAILABLE)]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out == {"success": False, "error": "workspace list unavailable after undo"}
    assert deleted(rec) == [] and renamed(rec) == []


async def test_undo_reports_a_snapshot_that_vanished_and_renames_nothing(rec):
    await take_snapshot(rec)
    rec.responses = [
        ws_list(ws(1, "A", current=True), ws(2, "B"), ws(3, SNAP)),
        {"success": True},                                          # switch to the snapshot
        ws_list(ws(1, "A"), ws(2, "B"), ws(3, SNAP, current=True)),
        {"success": True},                                          # the changed workspace goes
        ws_list(ws(2, "B", current=True)),                          # and the snapshot is gone too
    ]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out == {"success": False, "error": "snapshot workspace lost during undo"}
    assert renamed(rec) == [], "another workspace was given the snapshot's name"


async def test_undo_passes_on_a_refused_rename_after_the_switch(rec):
    await take_snapshot(rec)
    refusal = {"success": False, "error": "Rename failed"}
    after = ws_list(ws(2, "B"), ws(3, SNAP, current=True))
    rec.responses = [
        ws_list(ws(1, "A", current=True), ws(2, "B"), ws(3, SNAP)),
        {"success": True},
        ws_list(ws(1, "A"), ws(2, "B"), ws(3, SNAP, current=True)),
        {"success": True},
        after,
        dict(refusal),
    ]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out == refusal


async def test_undo_passes_on_a_refused_switch_and_deletes_nothing(rec):
    await take_snapshot(rec)
    refusal = {"success": False, "error": "Invalid workspace index"}
    rec.responses = [ws_list(ws(1, "A", current=True), ws(2, "B"), ws(3, SNAP)), dict(refusal)]

    out = await out_of(gephi_mcp.gephi_undo)

    assert out == refusal
    assert deleted(rec) == [] and renamed(rec) == []
