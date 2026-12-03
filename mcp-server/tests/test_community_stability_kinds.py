"""Scoring each kind of node once must give the scores of scoring every pair of nodes.

The reference here works in exact fractions, one pair of nodes at a time, straight from the
definitions in the module docstring. Groups and cores must match it exactly. A score must be the
exact value rounded to four places; only where the exact value sits halfway between two four-place
numbers (0.21875, say) may it be either neighbour, because there the last bit of a floating-point
sum decides the rounding and the order of the sum decides the last bit.
"""

from __future__ import annotations

import itertools
import random
from fractions import Fraction

import networkx as nx
import numpy as np
import pytest

import community_stability
from community_stability import STABLE_CORE, _label_matrix, consensus


def _exact(runs):
    """Node stability, mean stability, consensus groups and stable cores in exact arithmetic."""
    runs = [r for r in runs if r]
    nodes = sorted({n for r in runs for n in r})
    mass = dict.fromkeys(nodes, Fraction(0))
    mass_sq = dict.fromkeys(nodes, Fraction(0))
    agreed, held = [], []
    for a, b in itertools.combinations(nodes, 2):
        both = [r for r in runs if a in r and b in r]
        m, t = len(both), sum(r[a] == r[b] for r in both)
        if m and Fraction(t, m) > Fraction(1, 2):
            agreed.append((a, b))
        if m and t / m >= STABLE_CORE:  # the module's own comparison, on the same two integers
            held.append((a, b))
        if m > 1:
            for x in (a, b):
                mass[x] += Fraction(t, m)
                mass_sq[x] += Fraction(t * (t - 1), m * (m - 1))
    stability = {x: mass_sq[x] / mass[x] if mass[x] else Fraction(1) for x in nodes}
    pooled = sum(mass.values())
    mean = sum(mass_sq.values()) / pooled if pooled else Fraction(1)

    def groups(pairs):
        g = nx.Graph()
        g.add_nodes_from(nodes)
        g.add_edges_from(pairs)
        return sorted((sorted(c) for c in nx.connected_components(g)),
                      key=lambda c: (-len(c), c[0]))
    return stability, mean, groups(agreed), [g for g in groups(held) if len(g) > 1]


def _is_the_exact_value_rounded(value: float, exact: Fraction) -> bool:
    scaled = exact * 10_000
    if scaled - (scaled.numerator // scaled.denominator) == Fraction(1, 2):
        below = Fraction(scaled.numerator // scaled.denominator, 10_000)
        return value in (round(float(below), 4), round(float(below + Fraction(1, 10_000)), 4))
    return value == round(float(exact), 4)


def _assert_exact(runs):
    stability, mean, groups, cores = _exact(runs)

    result = consensus(runs)

    assert result["consensus_groups"] == groups
    assert result["stable_core_groups"] == cores
    assert result["node_stability"].keys() == stability.keys()
    wrong = {n: (v, float(stability[n])) for n, v in result["node_stability"].items()
             if not _is_the_exact_value_rounded(v, stability[n])}
    assert not wrong
    assert _is_the_exact_value_rounded(result["mean_stability"], mean)
    return result


def _louvain_runs(graph, runs, seed, drop=0.0):
    """Louvain at several seeds and resolutions; `drop` leaves that share of nodes out of a run."""
    rng = random.Random(seed)
    out = []
    for r in range(runs):
        found = nx.community.louvain_communities(graph, weight="weight", seed=seed * 1000 + r,
                                                 resolution=rng.choice([0.7, 1.0, 1.3]))
        run = {str(n): c for c, members in enumerate(found) for n in members}
        out.append({n: c for n, c in run.items() if rng.random() >= drop} or run)
    return out


def _follower(seed, core=60, leaves=180):
    """A knit core whose every other node is a leaf tied to one core node."""
    rng = random.Random(seed)
    g = nx.planted_partition_graph(4, core // 4, 0.35, 0.03, seed=seed)
    g.add_edges_from((f"leaf{i}", rng.randrange(core)) for i in range(leaves))
    return g


def _stars():
    g = nx.disjoint_union_all([nx.star_graph(k) for k in (30, 45, 20, 3)])
    g.add_edges_from([(0, 31), (31, 77)])
    return g


def _disconnected():
    return nx.disjoint_union_all([nx.gnp_random_graph(40, 0.12, seed=s) for s in range(3)]
                                 + [nx.path_graph(25), nx.cycle_graph(11)])


def _with_isolates():
    g = nx.planted_partition_graph(3, 30, 0.3, 0.04, seed=6)
    g.add_nodes_from(f"alone{i}" for i in range(40))
    return g


def _weighted():
    g = nx.planted_partition_graph(4, 35, 0.25, 0.06, seed=7)
    rng = random.Random(7)
    for u, v in g.edges:
        g[u][v]["weight"] = rng.choice([0.5, 1, 2, 7.25])
    return g


GRAPHS = {
    "follower": lambda: _louvain_runs(_follower(1), 10, 1),
    "stars": lambda: _louvain_runs(_stars(), 8, 2),
    "dense": lambda: _louvain_runs(nx.gnp_random_graph(120, 0.3, seed=3), 8, 3),
    "sparse": lambda: _louvain_runs(nx.gnp_random_graph(200, 0.015, seed=4), 9, 4),
    "disconnected": lambda: _louvain_runs(_disconnected(), 8, 5),
    "isolates": lambda: _louvain_runs(_with_isolates(), 8, 6),
    "weighted": lambda: _louvain_runs(_weighted(), 8, 7),
    "follower, nodes missing from runs": lambda: _louvain_runs(_follower(8), 9, 8, drop=0.2),
    "dense, nodes missing from runs": lambda: _louvain_runs(
        nx.gnp_random_graph(110, 0.2, seed=9), 7, 9, drop=0.35),
    "two runs only": lambda: _louvain_runs(nx.karate_club_graph(), 2, 10),
    "thirty runs": lambda: _louvain_runs(nx.karate_club_graph(), 30, 11),
    "every node its own kind": lambda: [{i: (i >> bit) & 1 for i in range(128)}
                                        for bit in range(7)],
    "one node": lambda: [{"a": 0}, {"a": 5}, {"a": 0}],
    "two nodes, always together": lambda: [{"a": 0, "b": 0}] * 3,
    "two nodes, sometimes together": lambda: [{"a": 0, "b": 0}, {"a": 0, "b": 1},
                                              {"a": 1, "b": 1}],
    "two nodes, one run in common": lambda: [{"a": 0}, {"b": 0}, {"a": 1, "b": 1}],
    "empty runs among the runs": lambda: [{}, {"a": 0, "b": 0, "c": 1}, {},
                                          {"a": 0, "b": 1, "c": 1}],
}


@pytest.mark.parametrize("name", GRAPHS)
def test_scores_groups_and_cores_are_the_pairwise_ones(name):
    _assert_exact(GRAPHS[name]())


def test_the_follower_graph_has_far_fewer_kinds_than_nodes():
    """The case the shortcut is for, so the exact comparison above is of the shortcut and not of
    a graph that happens to have no two nodes alike."""
    labels, nodes = _label_matrix(GRAPHS["follower"]())

    kinds = np.unique(labels, axis=1).shape[1]

    assert len(nodes) == 240
    assert kinds < len(nodes) / 2


@pytest.mark.parametrize("seed", range(60))
def test_random_runs_with_repeated_and_missing_nodes(seed):
    """Few communities and few runs, so many nodes share a pattern and many scores are exact
    ties; every third node copies another, as a leaf copies its neighbour."""
    rng = random.Random(seed)
    nodes = [f"n{i:02d}" for i in range(rng.randint(1, 45))]
    runs = []
    for _ in range(rng.randint(2, 8)):
        run = {n: rng.randint(0, 3) for n in nodes if rng.random() > 0.15}
        for i, n in enumerate(nodes):
            if i % 3 == 2 and nodes[i - 1] in run:
                run[n] = run[nodes[i - 1]]
        runs.append(run)

    _assert_exact(runs)


def test_a_graph_with_no_two_nodes_alike_is_scored_in_node_order(monkeypatch):
    """With nothing to merge, the columns scored are the label matrix itself: same order, so every
    sum adds the same numbers in the same order as scoring node by node, and laid out run by run
    in memory, so comparing a run costs what it did."""
    seen = []
    real = community_stability._pair_rates

    def spy(labels, rows):
        seen.append(labels)
        return real(labels, rows)

    monkeypatch.setattr(community_stability, "_pair_rates", spy)
    rng = random.Random(5)
    order = list(range(300))
    rng.shuffle(order)
    runs = [{f"n{i:03d}": (order[i] >> bit) & 1 for i in range(300)} for bit in range(9)]
    labels, _ = _label_matrix(runs)

    consensus(runs)

    assert all(np.array_equal(kinds, labels) for kinds in seen)
    assert all(kinds.flags["C_CONTIGUOUS"] for kinds in seen)


def test_kinds_are_scored_in_the_order_their_first_node_appears(monkeypatch):
    seen = []
    real = community_stability._pair_rates

    def spy(labels, rows):
        seen.append(labels.copy())
        return real(labels, rows)

    monkeypatch.setattr(community_stability, "_pair_rates", spy)
    # Communities are numbered as a run lists them, so c is 0, b is 1 and a is 2 in the first
    # run. Sorted by pattern the kinds would come out c, b, a; by first node they are a, b, c.
    runs = [{"c1": "z", "c2": "z", "b1": "y", "a1": "x", "a2": "x"},
            {"c1": "z", "c2": "z", "b1": "z", "a1": "x", "a2": "x"}]

    result = consensus(runs)

    assert seen[0].tolist() == [[2, 1, 0], [1, 0, 0]]
    assert result["consensus_groups"] == [["a1", "a2"], ["c1", "c2"], ["b1"]]
