"""Server-computed numbers against a second, independent computation.

Each test recomputes a number the server reports another way: networkx, or the textbook
definition as a plain loop over nodes, pairs or ties. The server's own code is optimised (sparse
matrices, counters, one pass); the reference here is written to be read, not to be fast. Graphs
are seeded, and include directed and undirected ties, isolates, repeated ties and self-loops.
"""

import itertools
import math
import random
from collections import Counter

import networkx as nx
import pytest

import edge_sensitivity
import gephi_mcp_viewer
import graph_diff
import partition_match
import text_network
from gephi_mcp_viewer.community_layout import separation_score

# ── Partition comparison: adjusted Rand and normalized mutual information ────


def adjusted_rand_by_pairs(pairs: list[tuple[str, str]]) -> float:
    """Hubert and Arabie's index from a count over every pair of nodes."""
    both = first_only = second_only = neither = 0
    for (a1, b1), (a2, b2) in itertools.combinations(pairs, 2):
        same_first, same_second = a1 == a2, b1 == b2
        both += same_first and same_second
        first_only += same_first and not same_second
        second_only += same_second and not same_first
        neither += not same_first and not same_second
    total = both + first_only + second_only + neither
    if total == 0:
        return 1.0
    expected = (both + first_only) * (both + second_only) / total
    maximum = ((both + first_only) + (both + second_only)) / 2
    return 1.0 if maximum == expected else (both - expected) / (maximum - expected)


def nmi_from_probabilities(pairs: list[tuple[str, str]]) -> float:
    """2 I(X; Y) / (H(X) + H(Y)), from the joint distribution (Danon et al. 2005)."""
    n = len(pairs)
    joint = {cell: count / n for cell, count in Counter(pairs).items()}
    first = {a: count / n for a, count in Counter(a for a, _ in pairs).items()}
    second = {b: count / n for b, count in Counter(b for _, b in pairs).items()}
    entropy = sum(-p * math.log(p) for dist in (first, second) for p in dist.values())
    if entropy == 0:
        return 1.0
    information = sum(p * math.log(p / (first[a] * second[b])) for (a, b), p in joint.items())
    return max(0.0, 2 * information / entropy)


@pytest.mark.parametrize("seed", range(60))
def test_partition_scores_match_a_count_over_every_pair_of_nodes(seed):
    rng = random.Random(seed)
    groups_a, groups_b = rng.randint(1, 6), rng.randint(1, 6)
    pairs = [(f"a{rng.randrange(groups_a)}", f"b{rng.randrange(groups_b)}")
             for _ in range(rng.randint(1, 60))]
    result = partition_match.compare_partitions(pairs)
    assert result["adjusted_rand"] == pytest.approx(adjusted_rand_by_pairs(pairs), abs=1e-9)
    assert result["normalized_mutual_information"] == pytest.approx(
        nmi_from_probabilities(pairs), abs=1e-9)


def test_partition_scores_on_a_worked_example():
    # Six nodes; the first grouping is {1,2,3}{4,5,6}, the second {1,2}{3,4}{5,6}.
    pairs = list(zip("aaabbb", "xxyyzz", strict=True))
    result = partition_match.compare_partitions(pairs)
    # Pairs together in both: (1,2) and (5,6). Together in the first: 6. In the second: 3.
    # ARI = (2 - 6*3/15) / ((6 + 3)/2 - 6*3/15) = 0.8 / 3.3.
    assert result["adjusted_rand"] == pytest.approx(0.8 / 3.3)
    # I = log 2 - (1/3) log 2... by the definition: H(X) = log 2, H(Y) = log 3, H(X|Y) = (1/3) log 2.
    information = math.log(2) - math.log(2) / 3
    assert result["normalized_mutual_information"] == pytest.approx(
        2 * information / (math.log(2) + math.log(3)))


def test_partition_scores_do_not_depend_on_group_names_or_node_order():
    rng = random.Random(9)
    pairs = [(rng.choice("abc"), rng.choice("xyz")) for _ in range(40)]
    renamed = [({"a": "Zürich, CH", "b": "", "c": "3"}[a], {"x": 7, "y": 7.5, "z": "x"}[b])
               for a, b in pairs]
    rng.shuffle(renamed)
    one, two = (partition_match.compare_partitions(p) for p in (pairs, renamed))
    assert two["adjusted_rand"] == pytest.approx(one["adjusted_rand"])
    assert two["normalized_mutual_information"] == pytest.approx(
        one["normalized_mutual_information"])


def test_a_partition_compared_with_one_big_group_carries_no_information():
    pairs = [(g, "all") for g in "aabbcc"]
    result = partition_match.compare_partitions(pairs)
    assert result["adjusted_rand"] == 0.0
    assert result["normalized_mutual_information"] == 0.0


# ── Text networks: window weights, phrases, the disparity filter ─────────────


@pytest.mark.parametrize("window", [2, 3, 4, 7])
def test_text_network_weights_match_a_loop_over_every_pair_of_positions(window, monkeypatch):
    monkeypatch.setattr(text_network, "LEMMATIZATION_AVAILABLE", False, raising=False)
    rng = random.Random(window)
    words = ["kin", "land", "debt", "gift", "market", "ritual"]
    documents = [" ".join(rng.choice(words) for _ in range(rng.randint(0, 25))) for _ in range(6)]

    expected: Counter = Counter()
    for document in documents:
        tokens = document.split()
        for i, j in itertools.combinations(range(len(tokens)), 2):
            if j - i < window and tokens[i] != tokens[j]:
                expected[tuple(sorted((tokens[i], tokens[j])))] += window - (j - i)

    graph = text_network.build_cooccurrence_graph(documents, window_size=window)
    measured = {tuple(sorted((e["source"], e["target"]))): e["weight"] for e in graph["edges"]}
    assert measured == {pair: float(weight) for pair, weight in expected.items()}
    counts = Counter(word for document in documents for word in document.split())
    assert {n["id"]: n["attributes"]["frequency"] for n in graph["nodes"]} == dict(counts)
    assert {n["id"]: n["attributes"]["document_frequency"] for n in graph["nodes"]} == {
        word: sum(word in document.split() for document in documents) for word in counts}


def test_a_phrase_s_pointwise_mutual_information_is_the_textbook_value():
    # 20 tokens: "social" 4 times, "network" 5, the pair in that order 4 times.
    filler = [(f"w{i}", "other") for i in range(11)]
    tagged = [("social", "adj"), ("network", "noun")] * 4 + [("network", "noun")] + filler
    pmi = math.log2((4 / 20) / ((4 / 20) * (5 / 20)))
    assert pmi == pytest.approx(2.0)
    assert text_network.extract_phrases([tagged], min_count=3, min_pmi=pmi) == {
        ("social", "network"): "social_network"}
    assert text_network.extract_phrases([tagged], min_count=3, min_pmi=pmi + 1e-9) == {}


def disparity_by_hand(edges: list[dict], alpha: float) -> set[tuple[str, str]]:
    """Serrano, Boguna and Vespignani's filter, one tie and one end at a time."""
    kept = set()
    for e in edges:
        significant = False
        for end in (e["source"], e["target"]):
            mine = [x for x in edges if end in (x["source"], x["target"])]
            if len(mine) == 1:
                significant = True  # a node's only tie is kept
                continue
            share = e["weight"] / sum(x["weight"] for x in mine)
            if (1 - share) ** (len(mine) - 1) <= alpha:
                significant = True
        if significant:
            kept.add((e["source"], e["target"]))
    return kept


@pytest.mark.parametrize("seed", range(25))
def test_the_backbone_keeps_the_ties_the_disparity_filter_keeps(seed):
    rng = random.Random(seed)
    g = nx.gnp_random_graph(rng.randint(2, 25), rng.uniform(0.1, 0.7), seed=seed)
    edges = [{"source": str(u), "target": str(v),
              "weight": rng.choice([1.0, 1.0, 2.0, 5.0, 40.0, 0.25])} for u, v in g.edges()]
    for alpha in (0.01, 0.05, 0.3):
        result = text_network.extract_backbone(edges, alpha=alpha)
        assert {(e["source"], e["target"]) for e in result["edges"]} == disparity_by_hand(
            edges, alpha)
        assert result["stats"]["edges_kept"] + result["stats"]["edges_removed"] == len(edges)


def test_the_backbone_significance_of_one_tie_is_the_published_formula():
    # A hub with four ties, one carrying 85 of its 100 units of weight: (1 - 0.85)^3 = 0.003375,
    # kept at 0.01; each of the others, (1 - 0.05)^3 = 0.857, is not, except as a leaf's only tie.
    hub = [{"source": "hub", "target": t, "weight": w}
           for t, w in (("a", 85.0), ("b", 5.0), ("c", 5.0), ("d", 5.0))]
    ring = [{"source": s, "target": t, "weight": 1.0} for s, t in ("ab", "bc", "cd", "da")]
    kept = {(e["source"], e["target"])
            for e in text_network.extract_backbone(hub + ring, alpha=0.01)["edges"]}
    assert kept == {("hub", "a")}


# ── Edge sensitivity: the measures behind each claim ─────────────────────────


def _listing(g: nx.Graph, rng: random.Random) -> tuple[list[dict], list[dict]]:
    """Gephi's node and edge listings for a graph, with repeated ties and self-loops added."""
    nodes = [{"id": str(n)} for n in g]
    edges = [{"source": str(u), "target": str(v), "weight": float(rng.choice([1, 2, 3]))}
             for u, v in g.edges()]
    edges += [dict(rng.choice(edges)) for _ in range(3)] if edges else []
    edges.append({"source": nodes[0]["id"], "target": nodes[0]["id"], "weight": 1.0})
    return nodes, edges


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("seed", range(6))
def test_edge_sensitivity_ranks_by_the_measure_networkx_gives(directed, seed):
    rng = random.Random(seed)
    g = nx.gnp_random_graph(12, 0.3, seed=seed, directed=directed)
    nodes, edges = _listing(g, rng)
    ids = [n["id"] for n in nodes]

    multi = nx.MultiDiGraph() if directed else nx.MultiGraph()
    multi.add_nodes_from(ids)
    for e in edges:
        multi.add_edge(e["source"], e["target"], weight=e["weight"])
    simple = nx.DiGraph() if directed else nx.Graph()
    simple.add_nodes_from(ids)
    simple.add_edges_from((e["source"], e["target"]) for e in edges if e["source"] != e["target"])
    references = {
        # A self-loop adds two to a node's degree, as in Gephi.
        "degree": dict(multi.degree()),
        "weighted_degree": dict(multi.degree(weight="weight")),
        "betweenness": nx.betweenness_centrality(simple, normalized=False),
    }
    for metric, reference in references.items():
        for node in ids[:5]:
            result = edge_sensitivity.run(
                nodes, edges, {"kind": "top_rank", "metric": metric, "node": node, "top": 3},
                directed=directed, drop_weight_below=[2])
            full = result["variants"][0]
            assert full["value"] == pytest.approx(reference[node])
            higher = sum(1 for v in reference.values() if v > reference[node] + 1e-9)
            at_least = sum(1 for v in reference.values() if v >= reference[node] - 1e-9)
            assert full["rank"] == higher + 1
            assert full["holds"] is (at_least <= 3)


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("seed", range(6))
def test_edge_sensitivity_connection_and_cut_node_match_the_undirected_graph(directed, seed):
    rng = random.Random(100 + seed)
    g = nx.gnp_random_graph(14, 0.12, seed=seed, directed=directed)
    nodes, edges = _listing(g, rng)
    undirected = nx.Graph()
    undirected.add_nodes_from(n["id"] for n in nodes)
    undirected.add_edges_from((e["source"], e["target"]) for e in edges)
    cut_nodes = set(nx.articulation_points(undirected))
    for a, b in itertools.combinations([n["id"] for n in nodes][:6], 2):
        joined = edge_sensitivity.run(nodes, edges, {"kind": "connected", "a": a, "b": b},
                                      directed=directed)
        assert joined["variants"][0]["holds"] is nx.has_path(undirected, a, b)
    for node in [n["id"] for n in nodes]:
        cut = edge_sensitivity.run(nodes, edges, {"kind": "cut_node", "node": node},
                                   directed=directed)
        assert cut["variants"][0]["holds"] is (node in cut_nodes)


def test_a_weight_cut_keeps_exactly_the_ties_at_or_above_it():
    rng = random.Random(3)
    g = nx.gnp_random_graph(15, 0.4, seed=3)
    nodes = [{"id": str(n)} for n in g]
    edges = [{"source": str(u), "target": str(v), "weight": rng.choice([0.5, 1.0, 2.0, 2.5, 9.0])}
             for u, v in g.edges()]
    result = edge_sensitivity.run(nodes, edges, {"kind": "connected", "a": "0", "b": "1"},
                                  directed=False, drop_weight_below=[1.0, 2.5, 9.0])
    for variant in result["variants"][1:]:
        cut = float(variant["name"].removeprefix("weight >= "))
        assert variant["edges_kept"] == sum(1 for e in edges if e["weight"] >= cut)
        assert variant["edges_kept"] + variant["edges_dropped"] == len(edges)


# ── gephi_visual_qa: does a grouping match the ties? ─────────────────────────


def _styled(g: nx.Graph, groups: dict, positions: dict) -> dict:
    return {"nodes": [{"key": str(n), "size": 10.0, "color": "#336699",
                       "x": positions[n][0], "y": positions[n][1],
                       "attributes": {} if groups[n] is None else {"group": groups[n]}}
                      for n in g],
            "edges": [{"source": str(u), "target": str(v)} for u, v in g.edges()]}


@pytest.mark.parametrize("seed", range(12))
def test_the_within_group_share_and_its_baseline_match_a_count_over_ties_and_nodes(seed):
    rng = random.Random(seed)
    g = nx.gnp_random_graph(30, 0.2, seed=seed)
    groups = {n: rng.choice(["a", "b", "c", None]) for n in g}
    positions = {n: (rng.uniform(0, 100), rng.uniform(0, 100)) for n in g}
    if not any(groups[u] and groups[v] for u, v in g.edges()):
        pytest.skip("no tie between two grouped nodes")

    partition = gephi_mcp_viewer.analyze_graph(
        _styled(g, groups, positions), partition_column="group")["partition"]

    judged = [(u, v) for u, v in g.edges() if groups[u] and groups[v]]
    within = sum(groups[u] == groups[v] for u, v in judged) / len(judged)
    grouped = [n for n in g if groups[n]]
    # The chance that two nodes drawn at random (the same node allowed twice) share a group.
    baseline = sum(groups[a] == groups[b] for a in grouped for b in grouped) / len(grouped) ** 2
    assert partition["within_fraction"] == round(within, 3)
    assert partition["random_baseline"] == round(baseline, 3)
    assert partition["ratio_vs_random"] == round(within / baseline, 2)
    assert partition["edges_left_out"] == g.number_of_edges() - len(judged)


def test_the_separation_score_estimates_the_ratio_of_mean_pair_distances():
    """Sampled, so held to the exact ratio within a few percent."""
    rng = random.Random(5)
    centres = {"a": (0, 0), "b": (400, 0), "c": (0, 400)}
    g = nx.empty_graph(150)
    groups = {n: "abc"[n % 3] for n in g}
    positions = {n: (centres[groups[n]][0] + rng.gauss(0, 30),
                     centres[groups[n]][1] + rng.gauss(0, 30)) for n in g}
    graph = _styled(g, groups, positions)

    def mean_distance(pairs):
        distances = [math.dist(positions[a], positions[b]) for a, b in pairs]
        return sum(distances) / len(distances)

    inside = [mean_distance(itertools.combinations([n for n in g if groups[n] == name], 2))
              for name in "abc"]
    exact = (sum(inside) / 3) / mean_distance(itertools.combinations(g, 2))
    score = separation_score(graph, {str(n): positions[n] for n in g}, "group")
    assert score == pytest.approx(exact, rel=0.06)
    assert score < 0.2


# ── gephi_compare_workspaces ─────────────────────────────────────────────────


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("seed", range(8))
def test_a_comparison_of_two_graphs_matches_set_arithmetic_on_networkx_graphs(directed, seed):
    kind = nx.DiGraph if directed else nx.Graph
    before = nx.gnp_random_graph(20, 0.2, seed=seed, directed=directed)
    after = nx.gnp_random_graph(24, 0.2, seed=seed + 50, directed=directed)
    after.remove_nodes_from([0, 1, 2])

    def export(g):
        return {"nodes": [{"key": str(n), "attributes": {"Degree": g.degree(n)}} for n in g],
                "edges": [{"source": str(u), "target": str(v)} for u, v in g.edges()]}

    result = graph_diff.diff_graphs(export(before), export(after), compare="Degree",
                                    directed=directed)

    def ties(g):
        edges = kind(g).edges()
        return {(str(u), str(v)) if directed else tuple(sorted((str(u), str(v))))
                for u, v in edges}

    assert result["nodes"]["added"] == sorted(str(n) for n in set(after) - set(before))
    assert result["nodes"]["removed"] == sorted(str(n) for n in set(before) - set(after))
    assert result["nodes"]["shared"] == len(set(before) & set(after))
    assert {tuple(e) for e in result["edges"]["added"]} == ties(after) - ties(before)
    assert {tuple(e) for e in result["edges"]["removed"]} == ties(before) - ties(after)
    assert result["edges"]["shared"] == len(ties(before) & ties(after))
    shared = set(before) & set(after)
    assert {row["node"] for row in result["changed"]["grew"]} == {
        str(n) for n in shared if after.degree(n) > before.degree(n)}
    assert {row["node"] for row in result["changed"]["shrank"]} == {
        str(n) for n in shared if after.degree(n) < before.degree(n)}
    assert set(result["changed"]["unchanged"]) == {
        str(n) for n in shared if after.degree(n) == before.degree(n)}
