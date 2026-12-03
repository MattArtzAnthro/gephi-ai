"""Projection weights against networkx's bipartite projections, and what counts as a partner.

A projected tie's weight is reported as a count of shared partners (or Jaccard's or Newman's
weighting of it), so only nodes of the other mode may be counted.
"""

import json
import random

import networkx as nx
import pytest
from networkx.algorithms import bipartite as nx_bipartite
from test_group_c_tools import Recorder

import gephi_mcp
from bipartite import project_bipartite


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    gephi_mcp.LEDGER.reset()
    return r


def two_mode(kinds, edges):
    """A parsed graph whose `kind` column names each node's mode; None leaves it empty."""
    return {"nodes": [{"key": k, "attributes": {} if v is None else {"kind": v}}
                      for k, v in kinds.items()],
            "edges": [{"source": s, "target": t} for s, t in edges]}


def weights(projected):
    return {frozenset((e["source"], e["target"])): e["weight"] for e in projected["edges"]}


@pytest.mark.parametrize("seed", range(25))
def test_each_weighting_matches_networkx_s_projection(seed):
    rng = random.Random(seed)
    people = [f"p{i}" for i in range(rng.randint(1, 6))]
    events = [f"e{i}" for i in range(rng.randint(1, 6))]
    reference = nx.Graph()
    reference.add_nodes_from(people + events)
    edges = []
    for p in people:
        for e in events:
            if rng.random() < 0.5:
                reference.add_edge(p, e)
                # A tie may be stored from either end, and more than once.
                edges += [rng.choice([(p, e), (e, p)]) for _ in range(rng.choice([1, 1, 2]))]
    graph = two_mode({**dict.fromkeys(people, "person"), **dict.fromkeys(events, "event")}, edges)

    for weighting, project in (
            ("shared", nx_bipartite.weighted_projected_graph),
            ("jaccard", nx_bipartite.overlap_weighted_projected_graph),
            ("newman", nx_bipartite.collaboration_weighted_projected_graph)):
        expected = {frozenset((u, v)): w
                    for u, v, w in project(reference, people).edges(data="weight")}
        assert weights(project_bipartite(graph, "kind", "person", weighting)) == pytest.approx(
            expected), weighting


# Ann and Bo both attended e1. Both are also tied to "x", a node with no value in the mode
# column: it is not known to be an event, so it is not an event they share.
WITH_A_MODELESS_NODE = two_mode(
    {"ann": "person", "bo": "person", "cy": "person", "e1": "event", "x": None, "y": None},
    [("ann", "e1"), ("bo", "e1"), ("ann", "x"), ("bo", "x"), ("cy", "x"), ("x", "y")])


def test_a_node_with_no_mode_is_not_counted_as_a_shared_partner():
    projected = project_bipartite(WITH_A_MODELESS_NODE, "kind", keep="person")

    # One shared event, not two; and Cy shares no event with anyone.
    assert weights(projected) == {frozenset(("ann", "bo")): 1}


def test_a_node_with_no_mode_does_not_enter_jaccard_s_or_newman_s_weights():
    jaccard = project_bipartite(WITH_A_MODELESS_NODE, "kind", keep="person", weighting="jaccard")
    newman = project_bipartite(WITH_A_MODELESS_NODE, "kind", keep="person", weighting="newman")

    # Each attended one event, the same one: 1 shared of 1 attended by either.
    assert weights(jaccard) == {frozenset(("ann", "bo")): 1.0}
    assert weights(newman) == {frozenset(("ann", "bo")): 1.0}


def test_ties_to_a_node_with_no_mode_are_counted_and_not_called_ties_inside_a_mode():
    projected = project_bipartite(WITH_A_MODELESS_NODE, "kind", keep="person")

    assert projected["edges_without_mode"] == 4
    # x to y joins two nodes of no mode, which is not a tie inside one.
    assert projected["within_mode_edges"] == 0
    assert "4 edge(s) touch a node with no value in 'kind'" in projected["warning"]
    assert "not bipartite" not in projected["warning"]


def test_a_graph_with_both_kinds_of_stray_tie_reports_each():
    graph = two_mode({"ann": "person", "bo": "person", "e1": "event", "x": None},
                     [("ann", "e1"), ("bo", "e1"), ("ann", "bo"), ("ann", "x")])

    projected = project_bipartite(graph, "kind", keep="person")

    assert (projected["within_mode_edges"], projected["edges_without_mode"]) == (1, 1)
    assert "not bipartite" in projected["warning"]
    assert "1 edge(s) touch a node with no value in 'kind'" in projected["warning"]


async def test_the_tool_reports_the_ties_it_set_aside_for_want_of_a_mode(rec):
    content = (
        '<gexf xmlns="http://gexf.net/1.3" version="1.3"><graph defaultedgetype="undirected">'
        '<attributes class="node"><attribute id="0" title="kind" type="string"/></attributes>'
        '<nodes>'
        '<node id="ann"><attvalues><attvalue for="0" value="person"/></attvalues></node>'
        '<node id="bo"><attvalues><attvalue for="0" value="person"/></attvalues></node>'
        '<node id="e1"><attvalues><attvalue for="0" value="event"/></attvalues></node>'
        '<node id="x"/>'
        '</nodes><edges>'
        '<edge source="ann" target="e1"/><edge source="bo" target="e1"/>'
        '<edge source="ann" target="x"/><edge source="bo" target="x"/>'
        '</edges></graph></gexf>')
    rec.responses = [{"success": True, "content": content}]

    out = json.loads(await gephi_mcp.gephi_bipartite_projection(mode_column="kind", keep="person"))

    assert out["success"] is True and out["edges_without_mode"] == 2
    assert "touch a node with no value" in out["warning"]
    assert rec.sent_to("/graph/edges/add") == [
        {"edges": [{"source": "ann", "target": "bo", "weight": 1, "directed": False}]}]
