"""gephi_edge_sensitivity: the tool around edge_sensitivity.run.

The module answers the question; these tests hold the tool to reading the whole graph, never
writing to Gephi, refusing a partial read, and reporting refusals as errors rather than results.
"""

import json

import pytest

import gephi_mcp
from session_ledger import Ledger

NODES = {"success": True, "nodes": [{"id": n, "label": n.upper()} for n in "abcdefx"]}


def edge(s, t, w=3.0, certainty="high", directed=False):
    return {"source": s, "target": t, "weight": w, "directed": directed,
            "attributes": {"certainty": certainty}}


EDGES = [edge("a", "b"), edge("b", "c"), edge("a", "c"), edge("d", "e"), edge("e", "f"),
         edge("d", "f"), edge("c", "x", 1.0, "low"), edge("x", "d", 1.0, "low")]


class Recorder:
    def __init__(self, nodes=NODES, edges=None, total=None):
        self.calls = []
        self.nodes = nodes
        edges = EDGES if edges is None else edges
        self.edges = {"success": True, "edges": edges,
                      "total": len(edges) if total is None else total, "count": len(edges)}

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        self.calls.append({"method": method, "endpoint": endpoint, "params": params})
        # Page like the plugin does: its default limit is 100, and `total` counts the graph.
        limit = int((params or {}).get("limit", 100))
        if method == "GET" and endpoint == "/graph/nodes":
            listed = self.nodes.get("nodes", [])
            return {**self.nodes, "nodes": listed[:limit],
                    "total": self.nodes.get("total", len(listed))}
        if method == "GET" and endpoint == "/graph/edges":
            return {**self.edges, "edges": self.edges["edges"][:limit]}
        raise AssertionError(f"unexpected call {method} {endpoint}")


@pytest.fixture
def recorder(monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    monkeypatch.setattr(gephi_mcp, "LEDGER", Ledger())
    return rec


async def call(**kwargs):
    return json.loads(await gephi_mcp.gephi_edge_sensitivity(**kwargs))


async def test_it_reports_where_a_broker_claim_breaks(recorder):
    out = await call(claim={"kind": "cut_node", "node": "x"}, drop_weight_below=[2])
    assert out["success"] is True
    assert out["summary"]["holds_in"] == 1 and out["summary"]["out_of"] == 2
    assert out["summary"]["breaks_in"] == ["weight >= 2"]


async def test_it_only_reads(recorder):
    await call(claim={"kind": "cut_node", "node": "x"},
               uncertain={"column": "certainty", "values": ["low"]})
    assert {c["method"] for c in recorder.calls} == {"GET"}
    # The full graph, not the filtered view: no visible flag is sent.
    assert all("visible" not in (c["params"] or {}) for c in recorder.calls)


async def test_it_refuses_to_measure_part_of_the_graph(monkeypatch):
    rec = Recorder(total=len(EDGES) + 5)
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    out = await call(claim={"kind": "cut_node", "node": "x"})
    assert out["success"] is False
    assert "13 edges" in out["error"]


async def test_a_refusal_from_the_module_is_an_error(recorder):
    out = await call(claim={"kind": "cut_node", "node": "nobody"})
    assert out["success"] is False
    assert "nobody" in out["error"]


@pytest.mark.parametrize("failing", ["/graph/nodes", "/graph/edges"])
async def test_a_failed_read_is_passed_on(monkeypatch, failing):
    rec = Recorder()

    async def request(method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == failing:
            return {"success": False, "error": "Gephi is not responding"}
        return await rec(method, endpoint, params, json_data, timeout)

    monkeypatch.setattr(gephi_mcp.gephi, "request", request)
    out = await call(claim={"kind": "cut_node", "node": "x"})
    assert out == {"success": False, "error": "Gephi is not responding"}


async def test_a_directed_graph_is_measured_as_directed(monkeypatch):
    edges = [edge("a", "b", directed=True), edge("c", "b", directed=True)]
    rec = Recorder(nodes={"success": True, "nodes": [{"id": n} for n in "abc"]}, edges=edges)
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    out = await call(claim={"kind": "top_rank", "metric": "betweenness", "node": "b", "top": 1})
    assert out["graph"]["directed"] is True
    assert out["variants"][0]["value"] == 0


async def test_a_mixed_graph_is_measured_undirected_and_says_so(monkeypatch):
    edges = [edge("a", "b", directed=True), edge("c", "b")]
    rec = Recorder(nodes={"success": True, "nodes": [{"id": n} for n in "abc"]}, edges=edges)
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    out = await call(claim={"kind": "connected", "a": "a", "b": "c"})
    assert out["graph"]["directed"] is False
    assert any("mixes directed and undirected" in n for n in out["notes"])


async def test_the_check_is_recorded_in_the_session_receipt(recorder):
    await call(claim={"kind": "cut_node", "node": "x"}, drop_weight_below=[2])
    entries = [e for e in gephi_mcp.LEDGER.entries if e["operation"] == "edge_sensitivity"]
    assert len(entries) == 1
    assert entries[0]["holds_in"] == 1 and entries[0]["out_of"] == 2
    assert entries[0]["definitions"] == ["all ties", "weight >= 2"]


def test_it_is_annotated_read_only():
    tool = next(t for t in gephi_mcp.mcp._tool_manager.list_tools()
                if t.name == "gephi_edge_sensitivity")
    assert tool.annotations is not None
    assert tool.annotations.read_only_hint is True
    assert tool.annotations.destructive_hint is False


async def test_every_node_is_read_on_a_graph_past_the_default_page(monkeypatch):
    # 150 nodes: past the plugin's default page of 100. Isolated nodes would vanish otherwise.
    nodes = {"success": True, "nodes": [{"id": f"n{i}"} for i in range(150)]}
    rec = Recorder(nodes=nodes, edges=[edge("n0", "n1")])
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    out = await call(claim={"kind": "connected", "a": "n0", "b": "n149"})
    assert out["success"] is True
    assert out["graph"]["nodes"] == 150


async def test_it_refuses_when_the_node_read_comes_back_short(monkeypatch):
    rec = Recorder(nodes={**NODES, "total": 9})
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    out = await call(claim={"kind": "cut_node", "node": "x"})
    assert out["success"] is False
    assert "9 nodes" in out["error"]


async def test_gephis_own_edge_type_reaches_the_check(monkeypatch):
    # Plugin 1.8.0 sends each edge's type label as `type`, beside its attributes.
    typed = [{**e, "type": "kin" if e["weight"] < 2 else "work"} for e in EDGES]
    rec = Recorder(edges=typed)
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    out = await call(claim={"kind": "cut_node", "node": "x"}, type_column="type")
    assert out["success"] is True
    assert "only type = kin" in [v["name"] for v in out["variants"]]


# Spec: specs/brokerage

SIDES = {"a": "L", "b": "L", "c": "L", "d": "R", "e": "R", "f": "R", "x": "M"}


async def test_r4_3_a_role_claim_reads_its_group_column_and_ranks_by_it(monkeypatch):
    grouped = {"success": True, "nodes": [{"id": n, "label": n.upper(),
                                           "attributes": {"Side": g}} for n, g in SIDES.items()]}
    rec = Recorder(nodes=grouped)
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    monkeypatch.setattr(gephi_mcp, "LEDGER", Ledger())
    out = await call(claim={"kind": "top_rank", "metric": "brokerage", "role": "liaison",
                            "group_column": "side", "node": "x", "top": 1},
                     drop_weight_below=[2])
    node_read = next(c for c in rec.calls if c["endpoint"] == "/graph/nodes")
    assert node_read["params"]["columns"] == "side"
    by = {v["name"]: v for v in out["variants"]}
    assert by["all ties"]["value"] == 1 and by["all ties"]["holds"] is True
    assert by["weight >= 2"]["holds"] is False
    assert all(c["method"] == "GET" for c in rec.calls)


async def test_r4_2_a_constraint_claim_reads_only_labels(recorder):
    out = await call(claim={"kind": "top_rank", "metric": "constraint", "node": "x", "top": 1})
    assert out["success"] is True and out["variants"][0]["value"] == pytest.approx(0.5)
    node_read = next(c for c in recorder.calls if c["endpoint"] == "/graph/nodes")
    assert node_read["params"]["columns"] == "label"


async def test_a_role_claim_with_no_group_column_is_refused_as_an_error(recorder):
    out = await call(claim={"kind": "top_rank", "metric": "brokerage", "role": "liaison",
                            "node": "x", "top": 1})
    assert out == {"success": False, "error": "A brokerage claim needs group_column and role."}
