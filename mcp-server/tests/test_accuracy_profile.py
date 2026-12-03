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


def test_a_star_s_hub_touches_every_tie():
    # 20 nodes, so the best-connected 5% is the hub, and all 19 ties touch it. Its share of
    # tie ends is one half, which is what this read before.
    profile = structural_profile(parsed(nx.star_graph(19)))
    assert profile["degree"]["top_5pct_edge_share"] == 1.0
    assert "hub-dominated: the top 5% of nodes touch 100% of all ties" in profile["flags"]


@pytest.mark.parametrize("seed", range(20))
def test_the_top_share_counts_the_ties_that_touch_the_best_connected_nodes(seed):
    g = nx.barabasi_albert_graph(40 + 20 * seed, 2, seed=seed)
    graph = parsed(g)
    graph["edges"] += graph["edges"][:2] + [{"source": "0", "target": "0"}]
    multi = nx.MultiGraph()
    multi.add_edges_from((e["source"], e["target"]) for e in graph["edges"])
    ranked = sorted(multi, key=lambda n: (-multi.degree(n), n))
    best = set(ranked[: len(ranked) // 20])
    touching = sum(1 for u, v in multi.edges() if u in best or v in best)
    assert structural_profile(graph)["degree"]["top_5pct_edge_share"] == round(
        touching / multi.number_of_edges(), 3)


def test_the_hub_flag_fires_on_the_same_graphs_as_before():
    """The flag's threshold is on the top nodes' share of tie ends (above 40%), unchanged."""
    spread = structural_profile(parsed(nx.barabasi_albert_graph(1000, 2, seed=1)))
    assert spread["degree"]["top_5pct_edge_share"] > 0.4
    assert not [f for f in spread["flags"] if f.startswith("hub-dominated")]


@pytest.mark.parametrize("seed", range(40))
def test_the_median_degree_is_the_statistics_median(seed):
    g = nx.gnp_random_graph(2 + seed, 0.2, seed=seed)
    degrees = [d for _, d in g.degree()]
    assert structural_profile(parsed(g))["degree"]["median"] == statistics.median(degrees)


# ── Against networkx and the definitions written out ─────────────────────────


def random_graphs():
    """Seeded graphs: sparse and dense, with isolates, in one piece and in several."""
    for seed in range(30):
        n = 3 + 2 * seed
        yield seed, nx.gnp_random_graph(n, [0.05, 0.2, 0.6][seed % 3], seed=seed)


@pytest.mark.parametrize("seed, g", list(random_graphs()))
def test_an_undirected_profile_matches_networkx(seed, g):
    profile = structural_profile(parsed(g))
    degrees = sorted(d for _, d in g.degree())
    n, m = g.number_of_nodes(), g.number_of_edges()

    assert (profile["nodes"], profile["edges"]) == (n, m)
    assert profile["density"] == pytest.approx(nx.density(g))
    assert (profile["degree"]["min"], profile["degree"]["max"]) == (degrees[0], degrees[-1])
    assert profile["isolates"] == nx.number_of_isolates(g)
    sizes = sorted((len(c) for c in nx.connected_components(g)), reverse=True)
    assert profile["components"] == {"count": len(sizes), "giant_share": round(sizes[0] / n, 3)}

    # Gini as half the mean absolute difference between two nodes' degrees, over the mean.
    if m:
        gini = sum(abs(a - b) for a in degrees for b in degrees) / (2 * n * sum(degrees))
        assert profile["degree"]["gini"] == pytest.approx(gini, abs=6e-4)
    else:
        assert profile["degree"]["gini"] == 0.0

    # Degree assortativity is undefined when every tie joins nodes of one degree.
    if len({g.degree(u) for u, v in g.edges() for u in (u, v)}) > 1:
        assert profile["degree"]["assortativity"] == pytest.approx(
            nx.degree_assortativity_coefficient(g), abs=6e-4)
    else:
        assert profile["degree"]["assortativity"] is None

    # Newman's expected clustering for a random graph with these degrees:
    # (<k^2> - <k>)^2 / (n <k>^3).
    if m:
        k1 = sum(degrees) / n
        k2 = sum(d * d for d in degrees) / n
        assert profile["clustering_expected_random"] == pytest.approx(
            (k2 - k1) ** 2 / (n * k1 ** 3), abs=6e-7)


@pytest.mark.parametrize("seed", range(15))
def test_a_directed_profile_matches_networkx(seed):
    g = nx.gnp_random_graph(5 + 3 * seed, 0.15, seed=seed, directed=True)
    profile = structural_profile(parsed(g, directed=True))

    assert profile["density"] == pytest.approx(nx.density(g))
    # Degree is ties in plus ties out.
    totals = sorted(g.in_degree(n) + g.out_degree(n) for n in g)
    assert (profile["degree"]["min"], profile["degree"]["max"]) == (totals[0], totals[-1])
    assert profile["components"]["count"] == nx.number_weakly_connected_components(g)
    if g.number_of_edges():
        assert profile["reciprocity"] == round(nx.overall_reciprocity(g), 3)


def test_krackhardt_s_kite_has_its_textbook_profile():
    kite = nx.krackhardt_kite_graph()
    profile = structural_profile(parsed(kite))
    # Ten people, 18 ties, Diane with six of them.
    assert (profile["nodes"], profile["edges"], profile["degree"]["max"]) == (10, 18, 6)
    assert profile["density"] == pytest.approx(0.4)
    # Freeman's degree centralization: sum of (6 - degree) = 24, over (n - 1)(n - 2) = 72.
    assert profile["centralization"]["degree"] == round(24 / 72, 3)
    assert profile["degree"]["median"] == 3.5


def test_a_weighted_profile_reports_the_weights_as_they_are():
    g = nx.path_graph(6)
    for (u, v), weight in zip(g.edges(), [0.0, -2.0, 4.0, 4.0, 10.0], strict=True):
        g[u][v]["weight"] = weight
    profile = structural_profile(parsed(g))
    assert profile["weights"] == {"min": -2.0, "median": 4.0, "max": 10.0, "heavy_tailed": False}
    negative = next(s for s in profile["type_signals"] if s["type"] == "negative_weights")
    assert negative["evidence"] == {"negative": 1, "edges": 5, "min": -2.0}


def test_one_node_and_no_ties_profile_without_dividing_by_zero():
    alone = structural_profile(parsed(nx.empty_graph(1)))
    assert (alone["density"], alone["degree"]["median"], alone["degree"]["gini"]) == (0.0, 0, 0.0)
    assert alone["centralization"]["degree"] is None
    assert alone["components"] == {"count": 1, "giant_share": 1.0}

    untied = structural_profile(parsed(nx.empty_graph(5)))
    assert (untied["density"], untied["isolates"]) == (0.0, 5)
    assert untied["components"] == {"count": 5, "giant_share": 0.2}
    assert untied["degree"]["assortativity"] is None
    assert untied["clustering_expected_random"] == 0.0


def test_ids_with_commas_and_other_alphabets_profile_like_plain_ones():
    g = nx.gnp_random_graph(12, 0.4, seed=8)
    names = ["São Paulo, BR", "a,b", "线", " x ", "0", "0.0", "", "ñ", "é", "\t", "'", '"']
    plain = structural_profile(parsed(g))
    named = structural_profile(parsed(nx.relabel_nodes(g, dict(enumerate(names)))))
    for key in ("density", "degree", "components", "centralization", "isolates"):
        assert named[key] == plain[key]


# ── The clustering a random graph with these degrees would have ──────────────

def newman_expected_clustering(simple: nx.Graph) -> float:
    """(<k^2> - <k>)^2 / (n <k>^3) over each node's number of neighbours (Newman 2003)."""
    degrees = [d for _, d in simple.degree()]
    n = len(degrees)
    k1, k2 = sum(degrees) / n, sum(d * d for d in degrees) / n
    return (k2 - k1) ** 2 / (n * k1 ** 3)


def test_the_expected_clustering_is_the_same_however_the_ties_are_stored():
    # Gephi measures clustering among each node's neighbours, so the expectation it is divided
    # by has to count neighbours too. The karate club written once each way is the same club:
    # counting every stored tie doubled each degree and put the expectation at 0.677 where it
    # is 0.294, which turned "twice as clustered as chance" into "less clustered than chance".
    club = nx.karate_club_graph()
    once = structural_profile(parsed(club))["clustering_expected_random"]
    each_way = nx.DiGraph(list(club.edges()) + [(v, u) for u, v in club.edges()])
    each_way.add_nodes_from(club)
    twice = structural_profile(parsed(each_way, directed=True))["clustering_expected_random"]

    assert once == pytest.approx(newman_expected_clustering(club), abs=6e-7)
    assert once == pytest.approx(0.293734, abs=1e-6)
    assert twice == once


def test_the_expected_clustering_sets_repeated_ties_and_self_loops_aside():
    club = nx.karate_club_graph()
    graph = parsed(club)
    graph["edges"] += graph["edges"][:10] + [{"source": str(n), "target": str(n)} for n in club]

    assert structural_profile(graph)["clustering_expected_random"] == pytest.approx(
        newman_expected_clustering(club), abs=6e-7)


@pytest.mark.parametrize("seed", range(10))
def test_a_directed_graph_s_expected_clustering_counts_each_node_s_neighbours(seed):
    g = nx.gnp_random_graph(8 + 3 * seed, 0.2, seed=seed, directed=True)
    g.add_edge(0, 1)
    measured = structural_profile(parsed(g, directed=True))["clustering_expected_random"]

    assert measured == pytest.approx(newman_expected_clustering(nx.Graph(g.to_undirected())),
                                     abs=6e-7)
