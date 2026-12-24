"""Laws that must hold whatever the network is.

No expected number is written here: each test does the same thing two ways that must agree, such
as renaming the nodes before the calculation and after it.
"""

import random

import networkx as nx
import pytest

import brokerage
from bipartite import WEIGHTINGS, project_bipartite
from community_stability import consensus
from partition_match import compare_partitions
from text_network import extract_backbone

SEEDS = range(25)


def two_mode(rng, tag=""):
    people = [f"{tag}p{i}" for i in range(rng.randint(2, 9))]
    events = [f"{tag}e{i}" for i in range(rng.randint(1, 7))]
    return {"nodes": [{"key": k, "attributes": {"kind": kind}}
                      for keys, kind in ((people, "person"), (events, "event")) for k in keys],
            "edges": [{"source": p, "target": e} for p in people for e in events
                      if rng.random() < 0.4]}


def ties(result):
    return {frozenset((e["source"], e["target"])): e["weight"]
            for e in result["edges"]}


def weighted(rng, tag="n"):
    g = nx.gnp_random_graph(rng.randint(5, 14), rng.uniform(0.3, 0.7), seed=rng.randrange(10**6))
    return [{"source": f"{tag}{a}", "target": f"{tag}{b}",
             "weight": rng.choice([0.5, 1, 2, 3, 5, 8, 20])} for a, b in g.edges()]


def turned(rng, edges):
    out = [{**e, "source": e["target"], "target": e["source"]} for e in edges]
    rng.shuffle(out)
    return out


@pytest.mark.parametrize("weighting", WEIGHTINGS)
@pytest.mark.parametrize("seed", SEEDS)
def test_a_projection_does_not_depend_on_names_order_or_other_parts(seed, weighting):
    rng = random.Random(seed)
    graph, other = two_mode(rng), two_mode(rng, "x")
    plain = ties(project_bipartite(graph, "kind", "person", weighting))

    keys = [n["key"] for n in graph["nodes"]]
    names = dict(zip(keys, rng.sample([f"z{k}" for k in keys], len(keys)), strict=True))
    renamed = {"nodes": rng.sample([{**n, "key": names[n["key"]]} for n in graph["nodes"]],
                                   len(keys)),
               "edges": turned(rng, [{"source": names[e["source"]], "target": names[e["target"]]}
                                     for e in graph["edges"]])}
    assert (ties(project_bipartite(renamed, "kind", "person", weighting))
            == pytest.approx({frozenset(names[n] for n in pair): w for pair, w in plain.items()}))

    both = {k: graph[k] + other[k] for k in ("nodes", "edges")}
    assert (ties(project_bipartite(both, "kind", "person", weighting))
            == pytest.approx(plain | ties(project_bipartite(other, "kind", "person", weighting))))


@pytest.mark.parametrize("connected", [False, True])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_backbone_does_not_depend_on_the_unit_of_weight_order_or_other_parts(seed, connected):
    rng = random.Random(seed)

    def kept(edges):
        return set(ties(extract_backbone(edges, 0.3, connected=connected)))

    edges, other = weighted(rng), weighted(rng, "x")
    assert kept(turned(rng, edges)) == kept(edges)
    for unit in (2, 1024, 0.5):
        assert kept([{**e, "weight": e["weight"] * unit} for e in edges]) == kept(edges)
    assert kept(edges + other) == kept(edges) | kept(other)


@pytest.mark.parametrize("seed", SEEDS)
def test_constraint_does_not_depend_on_the_unit_of_weight_or_the_order_of_rows(seed):
    rng = random.Random(seed)
    edges = weighted(rng)
    ids = sorted({e[end] for e in edges for end in ("source", "target")})

    def constraint(rows, order):
        g, _ = brokerage.build_graph(order, rows, False)
        return {n: v["constraint"]
                for n, v in brokerage.holes(g, weighted=True).items()}

    plain = pytest.approx(constraint(edges, ids))
    assert constraint(turned(rng, edges), ids[::-1]) == plain
    assert constraint([{**e, "weight": e["weight"] * 7} for e in edges], ids) == plain


@pytest.mark.parametrize("seed", SEEDS)
def test_comparing_two_groupings_ignores_group_names_and_which_comes_first(seed):
    rng = random.Random(seed)
    pairs = [(rng.randint(0, 3), rng.randint(0, 3)) for _ in range(20)]
    plain = compare_partitions(pairs)
    for other in ([(b, a) for a, b in pairs], [(f"g{9 - a}", b) for a, b in pairs]):
        again = compare_partitions(other)
        for score in ("adjusted_rand", "normalized_mutual_information"):
            assert again[score] == pytest.approx(plain[score]), score


@pytest.mark.parametrize("seed", SEEDS)
def test_stability_across_runs_ignores_group_names_and_the_order_of_the_runs(seed):
    rng = random.Random(seed)
    runs = [{f"n{i}": rng.randint(0, 2) for i in range(8)} for _ in range(4)]
    renamed = [{n: {0: 7, 1: 3, 2: 5}[g] for n, g in run.items()} for run in reversed(runs)]
    plain, again = consensus(runs), consensus(renamed)
    assert again["distinct_partitions"] == plain["distinct_partitions"]
    assert again["mean_stability"] == pytest.approx(plain["mean_stability"])
