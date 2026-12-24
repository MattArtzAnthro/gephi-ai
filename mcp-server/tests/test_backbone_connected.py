"""The connected backbone: the disparity filter's ties plus a maximum spanning forest.

The filter keeps a tie for standing out at one of its ends. A node whose ties are about equal has
none that stands out, so the filter leaves it with no tie at all.
"""

import json
import random

import networkx as nx
import pytest

import gephi_mcp
from text_network import extract_backbone


def edge(a, b, w=1.0):
    return {"source": a, "target": b, "weight": w}


def random_edges(seed, nodes=14, chance=0.45, weights=(1, 2, 3, 5, 8, 13)):
    rng = random.Random(seed)
    return [edge(f"n{a}", f"n{b}", rng.choice(weights)) for a in range(nodes)
            for b in range(a + 1, nodes) if rng.random() < chance]


def pairs(edges):
    return {frozenset((e["source"], e["target"])) for e in edges}


def as_graph(edges):
    g = nx.Graph()
    for e in edges:
        g.add_edge(e["source"], e["target"], weight=e["weight"])
    return g


@pytest.mark.parametrize("seed", range(20))
def test_no_node_loses_every_tie_and_no_component_splits(seed):
    edges = random_edges(seed)
    kept = extract_backbone(edges, connected=True)
    assert ({frozenset(c) for c in nx.connected_components(as_graph(edges))}
            == {frozenset(c) for c in nx.connected_components(as_graph(kept["edges"]))})
    assert kept["stats"]["nodes_without_ties"] == 0


@pytest.mark.parametrize("seed", range(20))
def test_it_is_the_filter_and_a_maximum_spanning_forest_and_nothing_else(seed):
    edges = random_edges(seed)
    plain, joined = extract_backbone(edges), extract_backbone(edges, connected=True)
    assert pairs(plain["edges"]) <= pairs(joined["edges"])
    added = pairs(joined["edges"]) - pairs(plain["edges"])
    assert joined["stats"]["edges_kept_to_connect"] == len(added)
    g = as_graph(edges)
    # A tie is in some maximum spanning forest exactly when its ends are not joined by ties all
    # stronger than it.
    for pair in added:
        a, b = pair
        stronger = nx.Graph((u, v) for u, v, w in g.edges(data="weight") if w > g[a][b]["weight"])
        stronger.add_nodes_from(g)
        assert not nx.has_path(stronger, a, b)
    # And no more ties than a forest has.
    assert len(added) <= len(g) - nx.number_connected_components(g)


def test_without_the_option_the_filter_is_unchanged_and_says_how_many_it_stranded():
    ring = [edge(f"n{i}", f"n{(i + 1) % 6}") for i in range(6)]
    result = extract_backbone(ring)
    assert result["edges"] == []
    assert result["stats"] == {"edges_kept": 0, "edges_removed": 6, "alpha": 0.05,
                               "nodes_without_ties": 6}


def test_several_edges_between_two_nodes_are_one_tie_on_their_combined_weight():
    # a-b weighs 2 + 2, more than the single 3s: the forest must keep both of its edges.
    edges = [edge("a", "b", 2), edge("b", "a", 2), edge("b", "c", 3), edge("a", "c", 3)]
    kept = extract_backbone(edges, alpha=0.0001, connected=True)["edges"]
    assert kept.count(edges[0]) == 1 and kept.count(edges[1]) == 1
    assert len(kept) == 3


def test_a_self_loop_connects_nothing():
    edges = [edge("a", "a", 50), edge("a", "b", 1), edge("a", "c", 1), edge("b", "c", 1)]
    kept = extract_backbone(edges, alpha=1e-9, connected=True)
    assert frozenset(("a",)) not in pairs(kept["edges"])
    assert len(pairs(kept["edges"])) == 2


@pytest.mark.parametrize("seed", range(10))
def test_the_order_and_direction_of_the_rows_do_not_matter(seed):
    edges = random_edges(seed, weights=(1, 2))  # many equal weights, so many equal forests
    turned = [edge(e["target"], e["source"], e["weight"]) for e in edges]
    random.Random(seed).shuffle(turned)
    assert (pairs(extract_backbone(edges, connected=True)["edges"])
            == pairs(extract_backbone(turned, connected=True)["edges"]))


def test_a_graph_with_no_edges_has_an_empty_connected_backbone():
    assert extract_backbone([], connected=True)["edges"] == []


async def test_the_tool_keeps_the_graph_in_one_piece(monkeypatch):
    ring = [edge(f"n{i}", f"n{(i + 1) % 6}", 1.0) for i in range(6)]
    sent = []

    async def request(method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == "/graph/edges":
            return {"success": True, "edges": ring, "total": len(ring)}
        if endpoint == "/graph/edges/remove":
            sent.extend(json_data["edges"])
            return {"success": True, "removed": len(json_data["edges"])}
        return {"success": True}

    monkeypatch.setattr(gephi_mcp.gephi, "request", request)
    out = json.loads(await gephi_mcp.gephi_extract_backbone(connected=True))
    assert out["edges_removed_from_graph"] == len(sent) == 1
    assert out["stats"]["edges_kept_to_connect"] == 5
    assert out["stats"]["nodes_without_ties"] == 0
