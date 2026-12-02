"""Community layout on the partitions a real statistic hands it.

A detected community is not always one connected piece, a partition usually has a tail of tiny
groups, some nodes carry no group at all, and a trimmed export can name a tie whose other end is
not in the graph. Each still has to come out as a finite position that reads the way the tool's
docstring says: big groups as discs, tiny groups on the rim, ungrouped nodes beyond it.
"""

from __future__ import annotations

import math

from gephi_mcp_viewer.community_layout import compute_community_positions, separation_score


def _node(key, group=None, size=10):
    return {"key": key, "x": 0.0, "y": 0.0, "size": size,
            "attributes": {} if group is None else {"circle": group}}


def _star(prefix, group, arms):
    nodes = [_node(f"{prefix}0", group, size=20)] + [_node(f"{prefix}{i}", group) for i in range(1, arms + 1)]
    edges = [{"source": f"{prefix}0", "target": f"{prefix}{i}"} for i in range(1, arms + 1)]
    return nodes, edges


def _graph(nodes, edges):
    return {"nodes": nodes, "edges": edges, "directed": False}


def test_a_community_in_two_unconnected_pieces_is_laid_out_whole():
    """Modularity can put two pieces with no tie between them in one class. Every member is
    placed, at a finite position of its own."""
    one, one_edges = _star("a", "A", 4)
    two, two_edges = _star("b", "A", 3)
    other, other_edges = _star("c", "B", 6)
    graph = _graph(one + two + other, one_edges + two_edges + other_edges)

    positions, info = compute_community_positions(graph, partition="circle", min_disc=2)

    placed = {p["id"]: (p["x"], p["y"]) for p in positions}
    assert set(placed) == {n["key"] for n in graph["nodes"]}
    assert all(math.isfinite(x) and math.isfinite(y) for x, y in placed.values())
    members = [placed[n["key"]] for n in one + two]
    assert len(set(members)) == len(members), "no two members share a spot"
    assert info == {"communities": 2, "discs": 2, "rim_communities": 0, "unassigned_nodes": 0}


def test_a_tie_to_a_node_that_is_not_in_the_graph_does_not_make_a_hub():
    """The hub of a disc is the member with the most ties to nodes that are there. Ties whose
    other end was trimmed from the export count for nothing."""
    nodes, edges = _star("h", "A", 3)
    edges += [{"source": "h1", "target": f"gone{i}"} for i in range(6)]

    positions, _ = compute_community_positions(_graph(nodes, edges), partition="circle", min_disc=2)

    placed = {p["id"]: (p["x"], p["y"]) for p in positions}
    assert set(placed) == {"h0", "h1", "h2", "h3"}
    assert placed["h0"] == (0.0, 0.0), "the real hub sits at the centre of the disc"


def test_tiny_communities_go_to_the_rim_and_ungrouped_nodes_beyond_it():
    big, big_edges = _star("big", "A", 9)
    tiny_one = [_node("t1", "B"), _node("t2", "B")]
    tiny_two = [_node("u1", "C"), _node("u2", "C")]
    loose = [_node("loose")]
    edges = big_edges + [{"source": "t1", "target": "t2"}, {"source": "u1", "target": "u2"}]
    graph = _graph(big + tiny_one + tiny_two + loose, edges)

    positions, info = compute_community_positions(graph, partition="circle", min_disc=6)

    assert info == {"communities": 3, "discs": 1, "rim_communities": 2, "unassigned_nodes": 1}
    far = {p["id"]: math.hypot(p["x"], p["y"]) for p in positions}
    assert len(far) == len(graph["nodes"])
    disc_edge = max(far[n["key"]] for n in big)
    for node in tiny_one + tiny_two:
        assert far[node["key"]] > disc_edge + 100, "a tiny community sits clear of the disc"
    rim = max(far[n["key"]] for n in tiny_one + tiny_two)
    assert far["loose"] > rim, "a node with no community sits outside the rim"
    where = {p["id"]: (p["x"], p["y"]) for p in positions}
    assert math.dist(where["t1"], where["u1"]) > 200, "two tiny communities are not stacked"


def test_a_layout_with_every_node_on_one_point_has_no_separation_score():
    """Separation is a ratio to the typical distance between nodes. With no distance at all
    there is no ratio to report, and no division by zero."""
    nodes = [_node(f"a{i}", "A") for i in range(12)] + [_node(f"b{i}", "B") for i in range(12)]
    positions = {n["key"]: (5.0, 5.0) for n in nodes}

    assert separation_score(_graph(nodes, []), positions, partition="circle") is None
