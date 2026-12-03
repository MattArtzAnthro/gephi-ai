"""Brokerage, mixing and structure measures on graphs whose figures are published.

Zachary's karate club, Padgett's Florentine families and Krackhardt's kite ship with networkx
and their figures are in every textbook, so a wrong number here is a wrong number anywhere. Each
value is also recomputed by a plain loop of its definition, so the test does not lean on the
implementation it checks.
"""

import itertools
import random

import networkx as nx
import pytest

import brokerage
import chance


def karate() -> tuple[nx.Graph, dict[str, str]]:
    """The 34 members and 78 ties, without weights, and each member's faction."""
    k = nx.karate_club_graph()
    g = nx.Graph()
    g.add_nodes_from(str(n) for n in k)
    g.add_edges_from((str(u), str(v)) for u, v in k.edges())
    return g, {str(n): k.nodes[n]["club"] for n in k}


# ── Zachary's karate club ────────────────────────────────────────────────────

def test_karate_club_mixing_by_faction_is_the_published_figure():
    g, club = karate()
    result = chance.mixing(g, club, numeric=False, permutations=200, seed=1)

    # 78 ties, 11 of them between the factions.
    between = sum(club[u] != club[v] for u, v in g.edges())
    assert (g.number_of_edges(), between) == (78, 11)
    assert result["observed"]["ei"] == pytest.approx((11 - 67) / 78, abs=1e-12)
    # Newman's assortativity by faction, 0.717 in the literature.
    assert result["observed"]["assortativity"] == pytest.approx(0.7175, abs=5e-5)
    assert result["groups"]["Mr. Hi"] == {"size": 17, "internal": 35, "external": 11,
                                          "ei": pytest.approx((11 - 35) / 46)}
    assert result["groups"]["Officer"] == {"size": 17, "internal": 32, "external": 11,
                                           "ei": pytest.approx((11 - 32) / 43)}
    # No shuffle of 200 comes near it: the smallest share there is, 1 / 201.
    assert result["chance"]["ei"]["share"] == pytest.approx(1 / 201)


def test_karate_club_clustering_and_modularity_are_the_published_figures():
    g, _ = karate()
    result = chance.structure(g, rewirings=20, seed=1)

    assert result["observed"]["clustering"] == pytest.approx(0.5706, abs=5e-5)
    # The best partition known has modularity 0.4198 (Brandes et al. 2008); Louvain comes close
    # and can never pass it.
    assert 0.40 <= result["observed"]["modularity"] <= 0.4198 + 1e-9
    # Rewired graphs keep the hubs, so they keep some clustering, but less than the club's.
    assert result["chance"]["clustering"]["high"] < result["observed"]["clustering"]


# ── Padgett's Florentine families ────────────────────────────────────────────

def burt_by_hand(g: nx.Graph, v: str) -> tuple[float, float]:
    """Constraint and effective size of v in an undirected graph without weights, from Burt's
    formulas written out: p is the share of a node's ties that go to one contact, constraint
    sums (p_vj + sum_q p_vq p_qj)^2 over contacts j, and effective size is contacts less the
    mean number of ties each has to the others."""
    contacts = list(g[v])

    def p(i: str, j: str) -> float:
        return 1 / g.degree(i) if g.has_edge(i, j) else 0.0

    constraint = sum((p(v, j) + sum(p(v, q) * p(q, j) for q in contacts if q != j)) ** 2
                     for j in contacts)
    ties_among = sum(1 for a, b in itertools.combinations(contacts, 2) if g.has_edge(a, b))
    return constraint, len(contacts) - 2 * ties_among / len(contacts)


def test_the_medici_have_the_published_constraint_and_effective_size():
    g = nx.florentine_families_graph()
    holes = brokerage.holes(g, weighted=False)

    # UCINET's figures for the marriage network: constraint 0.210, effective size 5.667.
    assert holes["Medici"]["constraint"] == pytest.approx(0.210, abs=5e-4)
    assert holes["Medici"]["effective_size"] == pytest.approx(5.667, abs=5e-4)
    assert brokerage.lowest_constraint(holes, 1)[0]["id"] == "Medici"


@pytest.mark.parametrize("graph", [nx.florentine_families_graph, nx.krackhardt_kite_graph,
                                   nx.karate_club_graph])
def test_every_node_matches_burts_formulas_written_out(graph):
    g = nx.Graph()
    g.add_edges_from((str(u), str(v)) for u, v in graph().edges())
    holes = brokerage.holes(g, weighted=False)
    for v in g:
        constraint, effective_size = burt_by_hand(g, v)
        assert holes[v]["constraint"] == pytest.approx(constraint, abs=1e-9)
        assert holes[v]["effective_size"] == pytest.approx(effective_size, abs=1e-9)


def test_florentine_brokerage_roles_sum_to_each_family_s_open_pairs():
    """Whatever the groups, a node's roles add up to its pairs of contacts that are not tied."""
    g = nx.florentine_families_graph()
    rng = random.Random(4)
    groups = {n: rng.choice("ABC") for n in g}
    counts = brokerage.roles(g, groups)["counts"]
    for v in g:
        open_pairs = sum(1 for a, c in itertools.combinations(g[v], 2) if not g.has_edge(a, c))
        assert counts[v]["total"] == open_pairs


@pytest.mark.parametrize("seed", range(10))
def test_directed_roles_sum_to_the_open_two_step_paths_through_each_node(seed):
    g = nx.gnp_random_graph(14, 0.25, seed=seed, directed=True)
    g = nx.relabel_nodes(g, str)
    rng = random.Random(seed)
    counts = brokerage.roles(g, {n: rng.choice("AB") for n in g})["counts"]
    for v in g:
        paths = sum(1 for a in g.predecessors(v) for c in g.successors(v)
                    if a != c and not g.has_edge(a, c))
        assert counts[v]["total"] == paths


# ── Awkward graphs ───────────────────────────────────────────────────────────

AWKWARD_IDS = ["São Paulo, BR", "a,b", "线", " spaced ", "0", "0.0", ""]


@pytest.mark.parametrize("directed", [False, True])
def test_ids_with_commas_spaces_and_other_alphabets_are_measured_like_plain_ones(directed):
    plain = nx.gnp_random_graph(len(AWKWARD_IDS), 0.6, seed=3, directed=directed)
    named = nx.relabel_nodes(plain, dict(enumerate(AWKWARD_IDS)))
    plain = nx.relabel_nodes(plain, str)
    edges = [{"source": u, "target": v, "weight": 2.0} for u, v in named.edges()]
    built, _ = brokerage.build_graph(AWKWARD_IDS, edges, directed)

    measured = brokerage.holes(built, weighted=True)
    reference = brokerage.holes(plain, weighted=False)
    for i, name in enumerate(AWKWARD_IDS):
        for measure in brokerage.HOLE_MEASURES:
            assert measured[name][measure] == pytest.approx(reference[str(i)][measure])

    groups = dict(zip(AWKWARD_IDS, "ABABABA", strict=True))
    by_name = brokerage.roles(built, groups)["counts"]
    by_number = brokerage.roles(plain, {str(i): g for i, g in enumerate("ABABABA")})["counts"]
    assert [by_name[n] for n in AWKWARD_IDS] == [by_number[str(i)] for i in range(7)]

    values = dict(zip(AWKWARD_IDS, "xyxyxyx", strict=True))
    simple, _ = chance.simple_graph(AWKWARD_IDS, edges, directed)
    mixed = chance.mixing(simple, values, numeric=False, permutations=100, seed=1)
    nx.set_node_attributes(named, values, "v")
    assert mixed["observed"]["assortativity"] == pytest.approx(
        nx.attribute_assortativity_coefficient(named, "v"))


@pytest.mark.parametrize("directed", [False, True])
def test_one_node_and_no_ties_have_no_hole_measures_and_no_roles(directed):
    for nodes in (["only"], ["a", "b", "c"]):
        g, _ = brokerage.build_graph(nodes, [], directed)
        assert brokerage.holes(g, weighted=True) == {
            n: {"constraint": None, "effective_size": None} for n in nodes}
        counts = brokerage.roles(g, dict.fromkeys(nodes, "A"))["counts"]
        assert all(row["total"] == 0 for row in counts.values())


@pytest.mark.parametrize("directed", [False, True])
def test_disconnected_pieces_are_measured_piece_by_piece(directed):
    """A node's measures depend on its own piece only."""
    one = nx.relabel_nodes(nx.gnp_random_graph(8, 0.5, seed=1, directed=directed), lambda n: f"x{n}")
    two = nx.relabel_nodes(nx.gnp_random_graph(9, 0.4, seed=2, directed=directed), lambda n: f"y{n}")
    both = nx.union(one, two)
    both.add_node("isolate")
    whole = brokerage.holes(both, weighted=False)
    for piece in (one, two):
        alone = brokerage.holes(piece, weighted=False)
        for n in piece:
            assert whole[n] == alone[n]
    assert whole["isolate"] == {"constraint": None, "effective_size": None}


@pytest.mark.parametrize("directed", [False, True])
def test_a_large_random_graph_matches_networkx_node_by_node(directed):
    g = nx.gnm_random_graph(400, 2400, seed=11, directed=directed)
    g = nx.relabel_nodes(g, str)
    rng = random.Random(11)
    for u, v in g.edges():
        g[u][v]["weight"] = rng.choice([0.5, 1.0, 2.0, 7.0])
    holes = brokerage.holes(g, weighted=True)
    constraint = nx.constraint(g, weight="weight")
    for n in rng.sample(sorted(g), 60):
        assert holes[n]["constraint"] == pytest.approx(constraint[n], abs=1e-9)
        # networkx gives nan to a node that only receives ties; Burt's definition, on ties in
        # either direction, gives it a value, so those nodes are compared in test_brokerage.
        if not directed or g.out_degree(n):
            assert holes[n]["effective_size"] == pytest.approx(
                nx.effective_size(g, [n], weight="weight")[n], abs=1e-9)


@pytest.mark.parametrize("directed", [False, True])
def test_mixing_on_a_large_random_graph_matches_networkx(directed):
    g = nx.gnm_random_graph(600, 4000, seed=5, directed=directed)
    g = nx.relabel_nodes(g, str)
    rng = random.Random(5)
    groups = {n: rng.choice(["north", "south", "east"]) for n in g}
    ages = {n: rng.choice([21, 34, 34.5, 60]) for n in g}
    nx.set_node_attributes(g, groups, "g")
    nx.set_node_attributes(g, ages, "age")

    by_group = chance.mixing(g, groups, numeric=False, permutations=100, seed=2)
    external = sum(groups[u] != groups[v] for u, v in g.edges())
    assert by_group["observed"]["ei"] == pytest.approx((2 * external - 4000) / 4000, abs=1e-12)
    assert by_group["observed"]["assortativity"] == pytest.approx(
        nx.attribute_assortativity_coefficient(g, "g"), abs=1e-9)
    by_age = chance.mixing(g, ages, numeric=True, permutations=100, seed=2)
    assert by_age["observed"]["assortativity"] == pytest.approx(
        nx.numeric_assortativity_coefficient(g, "age"), abs=1e-9)
    # Random groups on random ties: the observed value sits inside its own chance range.
    low, high = by_group["chance"]["ei"]["low"], by_group["chance"]["ei"]["high"]
    assert low - 0.05 <= by_group["observed"]["ei"] <= high + 0.05
