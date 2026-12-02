"""The what-if, comparison, two-mode and claim tools when a step is refused or the input does
not fit.

These tools read the graph, sometimes from a scratch copy or another workspace, and then compute.
A refusal part way has to come back as the refusal, with nothing computed from half a read,
nothing written to the graph, and the scratch copy gone.
"""

import json
import textwrap

import pytest
from test_group_c_tools import TWO_MODE, Recorder, gexf
from test_tools import RoutingClient, _fake_profiles

import gephi_mcp


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    gephi_mcp.LEDGER.reset()
    return r


def endpoints(fake):
    return [c["endpoint"] for c in fake.calls]


def whatif_client(monkeypatch):
    client = RoutingClient([{"id": 1, "name": "Workspace 1", "current": True}])
    monkeypatch.setattr(gephi_mcp.gephi, "request", client)
    return client


async def whatif(**kwargs):
    return json.loads(await gephi_mcp.gephi_whatif(**kwargs))


UNREADABLE = {"success": False, "error": "No project open"}
ONLY_ORIGINAL = [{"id": 1, "name": "Workspace 1", "current": True}]


# ── gephi_whatif ─────────────────────────────────────────────────────────

async def test_a_metric_measurable_on_one_side_only_is_reported_without_a_delta(monkeypatch):
    """Removing a bridge can leave the graph with no diameter to report. The metric is still
    shown, with the side that has no value, and no delta is made up for it."""
    whatif_client(monkeypatch)
    _fake_profiles(monkeypatch,
                   {"nodes": 10, "distance": {"diameter": 4.0}},
                   {"nodes": 9, "distance": {}})

    out = await whatif(edits=[{"op": "remove_node", "id": "X"}])

    diff = {d["metric"]: d for d in out["diff"]}
    assert diff["diameter"] == {"metric": "diameter", "before": 4.0, "after": None}
    assert diff["nodes"]["delta"] == -1
    assert "density" not in diff, "a metric absent from both profiles was listed"


async def test_an_added_edge_without_weight_or_direction_leaves_them_to_gephi(monkeypatch):
    client = whatif_client(monkeypatch)
    _fake_profiles(monkeypatch, {"nodes": 5}, {"nodes": 5})

    await whatif(edits=[{"op": "add_edge", "source": "a", "target": "b"}])

    sent = [c["json"] for c in client.calls if c["endpoint"] == "/graph/edges/add"]
    assert sent == [{"edges": [{"source": "a", "target": "b"}]}]


async def test_an_edit_missing_a_field_names_it_and_the_copy_is_removed(monkeypatch):
    client = whatif_client(monkeypatch)
    _fake_profiles(monkeypatch, {"nodes": 5}, {"nodes": 5})

    out = await whatif(edits=[{"op": "remove_node", "id": "n1"}, {"op": "remove_edge", "source": "a"}])

    assert out["success"] is False and out["stage"] == "edit" and out["index"] == 1
    assert out["detail"]["error"] == "edit op 'remove_edge' missing field 'target'"
    assert "diff" not in out
    assert "/graph/edge/remove" not in endpoints(client)
    assert client.workspaces == ONLY_ORIGINAL
    assert out["cleanup"] == {"scratch_deleted": True, "returned_to_workspace_id": 1}


async def test_a_baseline_that_cannot_be_profiled_stops_before_any_edit(monkeypatch):
    client = whatif_client(monkeypatch)
    _fake_profiles(monkeypatch, dict(UNREADABLE))

    out = await whatif(edits=[{"op": "remove_node", "id": "X"}])

    assert out["success"] is False and out["stage"] == "baseline_profile"
    assert out["detail"] == UNREADABLE
    assert "/graph/node/X" not in endpoints(client), "an edit ran with nothing to compare it to"
    assert client.workspaces == ONLY_ORIGINAL


async def test_an_edited_copy_that_cannot_be_profiled_gives_no_diff(monkeypatch):
    client = whatif_client(monkeypatch)
    _fake_profiles(monkeypatch, {"nodes": 5}, dict(UNREADABLE))

    out = await whatif(edits=[{"op": "remove_node", "id": "X"}])

    assert out["success"] is False and out["stage"] == "after_profile"
    assert out["detail"] == UNREADABLE and "diff" not in out
    assert client.workspaces == ONLY_ORIGINAL


async def test_a_whatif_that_cannot_list_workspaces_copies_nothing(rec):
    rec.responses = [dict(UNREADABLE)]

    out = await whatif(edits=[{"op": "remove_node", "id": "X"}])

    assert out == UNREADABLE
    assert endpoints(rec) == ["/workspace/list"]


async def test_a_copy_closed_by_hand_is_not_replaced_by_deleting_another_workspace(monkeypatch):
    """Cleanup finds the scratch copy by its id. When it is already gone, no workspace is
    deleted in its place, and the result says the copy was not deleted by this call."""
    client = whatif_client(monkeypatch)
    _fake_profiles(monkeypatch, {"nodes": 5}, {"nodes": 4})
    answer = client.__call__

    async def closes_the_copy(method, endpoint, params=None, json_data=None, timeout=None):
        result = await answer(method, endpoint, params, json_data, timeout)
        if endpoint == "/graph/node/X":
            client.workspaces[:] = [w for w in client.workspaces if w["id"] == 1]
        return result

    monkeypatch.setattr(gephi_mcp.gephi, "request", closes_the_copy)

    out = await whatif(edits=[{"op": "remove_node", "id": "X"}])

    assert out["cleanup"] == {"scratch_deleted": False, "returned_to_workspace_id": 1}
    assert "/workspace/delete" not in endpoints(client)
    assert [w["id"] for w in client.workspaces] == [1]


# ── gephi_compare_nodes ──────────────────────────────────────────────────

async def test_comparing_a_node_that_is_not_there_passes_on_gephis_answer(rec):
    missing = {"success": False, "error": "Node not found: zed"}
    rec.responses = [dict(missing)]

    out = json.loads(await gephi_mcp.gephi_compare_nodes(id_a="zed", id_b="b", metric="degree"))

    assert out == missing
    assert endpoints(rec) == ["/graph/node/get/zed"]


async def test_comparing_with_a_second_node_that_is_not_there_passes_that_on(rec):
    missing = {"success": False, "error": "Node not found: zed"}
    rec.responses = [{"success": True, "node": {"id": "a", "attributes": {"degree": 5}}},
                     dict(missing)]

    out = json.loads(await gephi_mcp.gephi_compare_nodes(id_a="a", id_b="zed", metric="degree"))

    assert out == missing


async def test_comparing_on_a_column_of_text_is_refused_with_the_values(rec):
    rec.responses = [{"success": True, "node": {"id": "a", "attributes": {"team": "red"}}},
                     {"success": True, "node": {"id": "b", "attributes": {"team": "blue"}}}]

    out = json.loads(await gephi_mcp.gephi_compare_nodes(id_a="a", id_b="b", metric="team"))

    assert out["success"] is False
    assert out["error"] == "metric 'team' is not numeric (got 'red', 'blue')."
    assert "higher" not in out


# ── gephi_claim_record ───────────────────────────────────────────────────

NODES = {
    "maria": {"id": "maria", "label": "Maria", "attributes": {"Betweenness Centrality": 0.41}},
    "tom": {"id": "tom", "label": "Tom", "attributes": {}},
}


@pytest.fixture
def people(monkeypatch):
    async def request(method, endpoint, params=None, json_data=None, timeout=None):
        return {"success": True, "node": NODES[endpoint.rsplit("/", 1)[1]]}

    monkeypatch.setattr(gephi_mcp.gephi, "request", request)


async def test_a_value_cited_for_a_node_that_was_not_listed_is_not_verified(people):
    """Only the listed nodes are re-read. A number cited for any other node was checked against
    nothing, so the record must not come back verified."""
    result = await gephi_mcp.gephi_claim_record(
        claim="Maria is a broker", classification="centrality", verdict="confirmed",
        metric="Betweenness Centrality", nodes=["maria"],
        values={"maria": 0.41, "ghost": 0.3})

    record = result.structured_content
    assert record["verified"] is False
    assert record["checks"]["nodes_missing"] == ["ghost"]
    assert "ghost" in result.content[0].text


async def test_a_value_cited_for_a_metric_the_node_does_not_carry_is_a_mismatch(people):
    result = await gephi_mcp.gephi_claim_record(
        claim="Tom is a broker", classification="centrality", verdict="confirmed",
        metric="Betweenness Centrality", nodes=["tom"], values={"tom": 0.12})

    record = result.structured_content
    assert record["verified"] is False
    assert record["checks"]["value_mismatches"] == [{"id": "tom", "cited": 0.12, "live": None}]


# ── gephi_text_to_network and gephi_extract_backbone ─────────────────────

async def test_a_text_network_whose_nodes_were_refused_sends_no_edges(rec):
    refusal = {"success": False, "error": "No project open"}
    rec.responses = [dict(refusal)]

    out = json.loads(await gephi_mcp.gephi_text_to_network(text="alpha beta gamma alpha beta"))

    assert out == refusal
    assert endpoints(rec) == ["/graph/nodes/add"], "edges were sent for nodes that do not exist"


async def test_a_backbone_whose_edges_cannot_be_read_removes_nothing(rec):
    refusal = {"success": False, "error": "No project open"}
    rec.responses = [dict(refusal)]

    out = json.loads(await gephi_mcp.gephi_extract_backbone())

    assert out == refusal
    assert endpoints(rec) == ["/graph/edges"], "a snapshot or removal ran without the edges"


# ── gephi_compare_partitions ─────────────────────────────────────────────

async def test_comparing_partitions_on_a_graph_that_cannot_be_read_says_so(rec):
    rec.responses = [dict(UNREADABLE)]

    out = json.loads(await gephi_mcp.gephi_compare_partitions(column="a", against="b"))

    assert out == {"success": False, "error": "Could not read the current graph."}


async def test_two_groupings_that_share_no_node_are_refused_not_scored(rec):
    """Each column has values, but never on the same node: there is no pair to compare, and a
    score computed from nothing would read as a real one."""
    document = textwrap.dedent("""\
        <?xml version="1.0" encoding="UTF-8"?>
        <gexf xmlns="http://gexf.net/1.3" version="1.3"><graph defaultedgetype="undirected">
        <attributes class="node"><attribute id="0" title="detected" type="integer"/>
        <attribute id="1" title="club" type="string"/></attributes>
        <nodes><node id="a"><attvalues><attvalue for="0" value="1"/></attvalues></node>
        <node id="b"><attvalues><attvalue for="1" value="Mr. Hi"/></attvalues></node></nodes>
        <edges></edges></graph></gexf>
        """)
    rec.responses = [{"success": True, "content": document}]

    out = json.loads(await gephi_mcp.gephi_compare_partitions(column="detected", against="club"))

    assert out["success"] is False
    assert "No node carries a value in both columns" in out["error"]
    assert "adjusted_rand" not in out
    assert gephi_mcp.LEDGER.receipt()["analyses"] == []


# ── gephi_compare_workspaces ─────────────────────────────────────────────

async def test_a_comparison_started_with_no_workspace_on_screen_warns_and_switches_to_no_guess(rec):
    """There is no workspace to switch back to, so none is switched to on a guess, and the result
    says another workspace may be showing."""
    nowhere = {"success": True, "workspaces": [
        {"id": 1, "name": "Workspace 1", "current": False},
        {"id": 2, "name": "Workspace 2", "current": False}]}
    read = {"success": True, "content": gexf({"a": "person"})}
    rec.responses = [nowhere, {"success": True}, read, nowhere, {"success": True}, read]

    out = json.loads(await gephi_mcp.gephi_compare_workspaces(before=0, after=1))

    assert out["success"] is True
    assert "could not be switched back" in out["workspace_warning"]
    assert rec.sent_to("/workspace/switch") == [{"index": 0}, {"index": 1}]


# ── gephi_bipartite_layout and gephi_bipartite_projection ────────────────

THREE_KINDS = gexf({"p1": "person", "e1": "event", "o1": "org"}, [("p1", "e1"), ("p1", "o1")])


@pytest.mark.parametrize("tool,arguments", [
    ("gephi_bipartite_layout", {"mode_column": "kind"}),
    ("gephi_bipartite_projection", {"mode_column": "kind", "keep": "person"}),
])
async def test_a_two_mode_tool_on_a_graph_that_cannot_be_read_says_so(rec, tool, arguments):
    rec.responses = [dict(UNREADABLE)]

    out = json.loads(await getattr(gephi_mcp, tool)(**arguments))

    assert out == {"success": False, "error": "Could not read the current graph."}
    assert endpoints(rec) == ["/export/gexf"]


async def test_a_layout_by_a_column_with_three_kinds_is_refused_and_moves_nothing(rec):
    rec.responses = [{"success": True, "content": THREE_KINDS}]

    out = json.loads(await gephi_mcp.gephi_bipartite_layout(mode_column="kind"))

    assert out["success"] is False
    assert "holds 3 distinct values" in out["error"] and "exactly two modes" in out["error"]
    assert rec.sent_to("/graph/nodes/positions") == []


async def test_a_projection_onto_a_kind_that_is_not_there_names_the_kinds_and_builds_nothing(rec):
    rec.responses = [{"success": True, "content": TWO_MODE}]

    out = json.loads(await gephi_mcp.gephi_bipartite_projection(mode_column="kind", keep="place"))

    assert out["success"] is False
    assert "['event', 'person']" in out["error"]
    assert "/workspace/new" not in endpoints(rec), "an empty workspace was left behind"


async def test_a_projection_whose_workspace_cannot_be_made_adds_no_nodes(rec):
    """Without the new workspace the projection's nodes would be added to the two-mode graph the
    tool promises to leave untouched."""
    refusal = {"success": False, "error": "No project open"}
    rec.responses = [{"success": True, "content": TWO_MODE}, dict(refusal)]

    out = json.loads(await gephi_mcp.gephi_bipartite_projection(mode_column="kind", keep="person"))

    assert out == refusal
    assert rec.sent_to("/graph/nodes/add") == [] and rec.sent_to("/graph/edges/add") == []


@pytest.mark.parametrize("listing", [
    {"success": False, "error": "busy"},
    {"success": True, "workspaces": [{"id": 1, "name": "Workspace 1", "current": False}]},
], ids=["list-refused", "none-current"])
async def test_a_projection_that_cannot_find_its_workspace_is_built_unnamed(rec, listing):
    """Renaming takes an index. With no index for the new workspace, no other workspace is
    renamed in its place; the projection is still built."""
    rec.responses = [{"success": True, "content": TWO_MODE}, {"success": True}, listing]

    out = json.loads(await gephi_mcp.gephi_bipartite_projection(
        mode_column="kind", keep="person", workspace_name="people"))

    assert out["success"] is True and out["nodes"] == 2 and out["edges"] == 1
    assert rec.sent_to("/workspace/rename") == []
    assert rec.sent_to("/graph/nodes/add") == [{"nodes": [{"id": "p1"}, {"id": "p2"}]}]


async def test_a_projection_of_a_graph_with_ties_inside_a_mode_says_how_many_it_ignored(rec):
    mixed = gexf({"p1": "person", "p2": "person", "e1": "event"},
                 [("p1", "e1"), ("p2", "e1"), ("p1", "p2")])
    rec.responses = [{"success": True, "content": mixed}]

    out = json.loads(await gephi_mcp.gephi_bipartite_projection(mode_column="kind", keep="person"))

    assert out["success"] is True
    assert out["within_mode_edges"] == 1
    assert "warning" in out and out["edges"] == 1


async def test_a_clean_two_mode_projection_carries_no_warning(rec):
    rec.responses = [{"success": True, "content": TWO_MODE}]

    out = json.loads(await gephi_mcp.gephi_bipartite_projection(mode_column="kind", keep="person"))

    assert "warning" not in out and "within_mode_edges" not in out
