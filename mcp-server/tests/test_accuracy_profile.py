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


@pytest.mark.parametrize("seed", range(40))
def test_the_median_degree_is_the_statistics_median(seed):
    g = nx.gnp_random_graph(2 + seed, 0.2, seed=seed)
    degrees = [d for _, d in g.degree()]
    assert structural_profile(parsed(g))["degree"]["median"] == statistics.median(degrees)
