"""
Tests for gephi_claim_record: the structured, graph-checked receipt behind a
verified claim. The tool re-reads every cited node from Gephi and confirms the
cited numbers match the live values, so a record cannot restate numbers the
graph does not hold.
"""

import json

import pytest
from mcp.types import CallToolResult

import gephi_mcp

NODES = {
    "maria": {"id": "maria", "label": "Maria", "attributes": {"Betweenness Centrality": 0.41}},
    "tom": {"id": "tom", "label": "Tom", "attributes": {"Betweenness Centrality": 0.12}},
}


@pytest.fixture
def graph(monkeypatch):
    async def fake_request(method, endpoint, params=None, json_data=None, timeout=None):
        assert method == "GET" and endpoint.startswith("/graph/node/get/")
        nid = endpoint.rsplit("/", 1)[1]
        if nid in NODES:
            return {"success": True, "node": NODES[nid]}
        return {"success": False, "error": f"node {nid} not found"}
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake_request)


async def test_record_verifies_nodes_and_values(graph):
    result = await gephi_mcp.gephi_claim_record(
        claim="Maria is more central than Tom",
        classification="comparison",
        verdict="confirmed",
        metric="Betweenness Centrality",
        nodes=["maria", "tom"],
        values={"maria": 0.41, "tom": 0.12},
        caveat="Betweenness on the full graph; the network is small.",
    )
    assert isinstance(result, CallToolResult)
    assert result.is_error is False
    rec = result.structured_content
    assert rec["verified"] is True
    assert rec["verdict"] == "confirmed"
    assert rec["checks"]["nodes_missing"] == []
    assert rec["checks"]["value_mismatches"] == []
    assert {n["id"]: n["label"] for n in rec["evidence"]["nodes"]} == {"maria": "Maria", "tom": "Tom"}
    assert "confirmed" in rec["caption"] and "0.41" in rec["caption"] and "0.12" in rec["caption"]
    assert ".." not in rec["caption"]
    assert "confirmed" in result.content[0].text


async def test_record_flags_missing_node(graph):
    result = await gephi_mcp.gephi_claim_record(
        claim="Maria is more central than Zed",
        classification="comparison",
        verdict="confirmed",
        metric="Betweenness Centrality",
        nodes=["maria", "zed"],
        values={"maria": 0.41, "zed": 0.05},
        caveat="",
    )
    rec = result.structured_content
    assert result.is_error is False
    assert rec["verified"] is False
    assert rec["checks"]["nodes_missing"] == ["zed"]
    assert "zed" in result.content[0].text


async def test_record_flags_value_mismatch(graph):
    result = await gephi_mcp.gephi_claim_record(
        claim="Maria is more central than Tom",
        classification="comparison",
        verdict="confirmed",
        metric="Betweenness Centrality",
        nodes=["maria", "tom"],
        values={"maria": 0.9, "tom": 0.12},
        caveat="",
    )
    rec = result.structured_content
    assert rec["verified"] is False
    mm = rec["checks"]["value_mismatches"]
    assert len(mm) == 1
    assert mm[0]["id"] == "maria" and mm[0]["cited"] == 0.9 and mm[0]["live"] == 0.41


async def test_record_rejects_unknown_verdict(graph):
    result = await gephi_mcp.gephi_claim_record(
        claim="x", classification="comparison", verdict="probably",
        metric=None, nodes=[], values=None, caveat="",
    )
    assert result.is_error is True
    assert "verdict" in result.content[0].text


async def test_a_record_with_no_cited_value_is_not_verified(graph):
    result = await gephi_mcp.gephi_claim_record(
        claim="Maria and Tom are in different communities",
        classification="connectivity",
        verdict="cant_tell",
        metric=None,
        nodes=["maria", "tom"],
        values=None,
        numbers={"within_fraction": 0.34, "random_baseline": 0.31},
        caveat="No community column computed; grouping came from a label prefix.",
    )
    rec = result.structured_content
    # The nodes exist, but nothing the verdict rests on was compared with the graph.
    assert rec["verified"] is False
    assert rec["checks"]["status"] == "nothing_checked"
    assert rec["checks"]["nodes_missing"] == [] and rec["checks"]["values_matched"] == 0
    assert rec["numbers"] == {"within_fraction": 0.34, "random_baseline": 0.31}
    assert "cannot tell" in rec["caption"]
    # Unchecked is not the same as contradicted.
    assert "no cited value was checked against the live graph" in rec["caption"]
    assert "did not match" not in rec["caption"] + result.content[0].text
    assert "Given, not re-read: within_fraction = 0.34, random_baseline = 0.31" in rec["caption"]


async def test_record_exports_bundle(graph, tmp_path):
    path = tmp_path / "claim.json"
    result = await gephi_mcp.gephi_claim_record(
        claim="Maria is more central than Tom",
        classification="comparison",
        verdict="confirmed",
        metric="Betweenness Centrality",
        nodes=["maria", "tom"],
        values={"maria": 0.41, "tom": 0.12},
        caveat="",
        export=str(path),
    )
    assert result.structured_content["export"] == str(path)
    saved = json.loads(path.read_text())
    assert saved["claim"] == "Maria is more central than Tom"
    assert saved["verified"] is True
    assert saved["caption"] == result.structured_content["caption"]


async def test_claim_record_annotation_admits_the_file_write():
    """It never changes the graph, but `export` writes a file, so it must not
    advertise itself as read-only (a host may skip confirmation on that hint).
    Same classification as the export tools."""
    from gephi_mcp import _annotations_for
    ann = _annotations_for("gephi_claim_record")
    assert ann.read_only_hint is False and ann.destructive_hint is False


@pytest.mark.parametrize("receipts", [
    {},
    {"numbers": {"holds_in": 5}},
    {"nodes": ["maria"]},
    {"metric": "Betweenness Centrality", "nodes": ["maria"]},
    {"metric": "Nonsense", "nodes": ["maria"]},
])
async def test_a_claim_that_cites_no_value_is_never_verified(graph, receipts):
    result = await gephi_mcp.gephi_claim_record(
        claim="Maria leads", classification="centrality", verdict="confirmed", **receipts)
    rec = result.structured_content
    assert rec["verified"] is False and rec["checks"]["status"] == "nothing_checked"
    assert "None" not in rec["caption"]


async def test_no_value_cited_for_a_metric_the_graph_lacks_is_not_a_match(graph):
    result = await gephi_mcp.gephi_claim_record(
        claim="Maria leads", classification="centrality", verdict="confirmed",
        metric="Nonsense", nodes=["maria"], values={"maria": None})
    rec = result.structured_content
    assert rec["verified"] is False and rec["checks"]["status"] == "mismatch"


async def test_one_matching_value_verifies_and_the_other_figures_are_marked_as_given(graph):
    result = await gephi_mcp.gephi_claim_record(
        claim="Maria leads", classification="centrality", verdict="confirmed",
        metric="Betweenness Centrality", nodes=["maria", "tom"], values={"maria": 0.41},
        numbers={"holds_in": 5})
    rec = result.structured_content
    assert rec["verified"] is True and rec["checks"]["status"] == "matched"
    assert rec["checks"]["values_matched"] == 1
    assert "Given, not re-read: holds_in = 5" in rec["caption"]
