"""The profile's numbers against textbook definitions and networkx.

`gephi_profile_graph` hands these to the person as measurements of their network, so each one is
held to an independent reference: a definition written out as a plain loop, networkx, or a
published figure for a well-known graph.
"""

import statistics

import networkx as nx
import pytest

from gephi_mcp_viewer.profile import structural_profile


def parsed(g: nx.Graph, directed: bool = False) -> dict:
    """A networkx graph in parse_gexf's shape."""
    return {"nodes": [{"key": str(n)} for n in g],
            "edges": [{"source": str(u), "target": str(v), "size": float(d.get("weight", 1.0))}
                      for u, v, d in g.edges(data=True)],
            "directed": directed}


def test_the_median_degree_of_an_even_number_of_nodes_is_the_mean_of_the_middle_two():
    # A path of four: degrees 1, 2, 2, 1, whose median is 1.5. Taking one of the middle values
    # reported 1, a node with one tie as the typical node, when half the nodes have two.
    assert structural_profile(parsed(nx.path_graph(4)))["degree"]["median"] == 1.5


def test_a_star_stored_as_ties_in_both_directions_has_centralization_one():
    # Undirected data is often written once each way. It is the same star, and Freeman's
    # measure tops out at 1; counting each tie twice gave 2.0.
    star = nx.DiGraph([(hub, leaf) for hub, leaf in (("hub", "a"), ("hub", "b"), ("hub", "c"))])
    star.add_edges_from([(leaf, hub) for hub, leaf in star.edges()])
    profile = structural_profile(parsed(star, directed=True))
    assert profile["centralization"]["degree"] == 1.0


def test_centralization_counts_contacts_not_repeated_ties_or_self_loops():
    graph = parsed(nx.star_graph(4))
    graph["edges"] += [{"source": "0", "target": "0"}, {"source": "0", "target": "1"},
                       {"source": "1", "target": "0"}]
    assert structural_profile(graph)["centralization"]["degree"] == 1.0


@pytest.mark.parametrize("seed", range(20))
def test_centralization_is_freeman_s_formula_on_distinct_neighbours(seed):
    directed = seed % 2 == 0
    g = nx.gnp_random_graph(4 + seed, 0.3, seed=seed, directed=directed)
    graph = parsed(g, directed=directed)
    graph["edges"] += graph["edges"][:3] + [{"source": "0", "target": "0"}]
    simple = nx.Graph(g.to_undirected())
    degrees = [d for _, d in simple.degree()]
    n = len(degrees)
    expected = sum(max(degrees) - d for d in degrees) / ((n - 1) * (n - 2))
    measured = structural_profile(graph)["centralization"]["degree"]
    assert measured == round(expected, 3)
    assert 0.0 <= measured <= 1.0


@pytest.mark.parametrize("seed", range(40))
def test_the_median_degree_is_the_statistics_median(seed):
    g = nx.gnp_random_graph(2 + seed, 0.2, seed=seed)
    degrees = [d for _, d in g.degree()]
    assert structural_profile(parsed(g))["degree"]["median"] == statistics.median(degrees)
