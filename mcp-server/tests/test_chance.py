"""Group mixing and structure compared with chance.

Spec: specs/against-chance

The oracles are hand-worked values on small graphs, networkx's own functions for the measures,
and the expectation under random labelling for the shuffles.
"""

import random

import networkx as nx
import pytest

import chance

# Two triangles joined by one tie: groups X = {a, b, c} and Y = {d, e, f}.
TRIANGLES = [("a", "b"), ("b", "c"), ("a", "c"), ("d", "e"), ("e", "f"), ("d", "f"), ("c", "d")]
GROUPS = {"a": "X", "b": "X", "c": "X", "d": "Y", "e": "Y", "f": "Y"}


def edges(pairs, directed=False):
    return [{"source": s, "target": t, "directed": directed} for s, t in pairs]


def graph(pairs=TRIANGLES, nodes=None, directed=False):
    ids = nodes or sorted({n for p in pairs for n in p})
    g, _ = chance.simple_graph(ids, edges(pairs, directed), directed)
    return g


def mix(g, values, **kw):
    kw.setdefault("numeric", False)
    kw.setdefault("permutations", 1000)
    kw.setdefault("seed", 1)
    return chance.mixing(g, values, **kw)


# ─── R1: the measures ─────────────────────────────────────────────────────────

def test_r1_1_two_triangles_and_a_bridge_have_the_hand_e_i_index():
    out = mix(graph(), GROUPS)
    assert out["observed"]["ei"] == pytest.approx((1 - 6) / 7)


def test_r1_2_each_group_has_its_own_e_i_index():
    groups = mix(graph(), GROUPS)["groups"]
    assert groups["X"] == {"size": 3, "internal": 3, "external": 1, "ei": pytest.approx(-0.5)}
    assert groups["Y"] == {"size": 3, "internal": 3, "external": 1, "ei": pytest.approx(-0.5)}


@pytest.mark.parametrize("directed", [False, True])
def test_r1_3_categorical_assortativity_matches_networkx(directed):
    rnd = random.Random(5)
    pairs = {(f"n{rnd.randrange(40)}", f"n{rnd.randrange(40)}") for _ in range(150)}
    pairs = [p for p in pairs if p[0] != p[1]]
    g = graph(pairs, directed=directed)
    values = {n: rnd.choice("ABC") for n in g}
    nx.set_node_attributes(g, values, "group")
    expected = nx.attribute_assortativity_coefficient(g, "group")
    assert mix(g, values)["observed"]["assortativity"] == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize("directed", [False, True])
def test_r1_4_numeric_assortativity_matches_networkx(directed):
    rnd = random.Random(6)
    pairs = {(f"n{rnd.randrange(40)}", f"n{rnd.randrange(40)}") for _ in range(150)}
    pairs = [p for p in pairs if p[0] != p[1]]
    g = graph(pairs, directed=directed)
    values = {n: rnd.randrange(18, 80) for n in g}
    nx.set_node_attributes(g, values, "age")
    expected = nx.numeric_assortativity_coefficient(g, "age")
    out = mix(g, {n: str(v) for n, v in values.items()}, numeric=True)
    assert out["observed"]["assortativity"] == pytest.approx(expected, abs=1e-9)
    assert "ei" not in out["observed"]


def test_r1_5_a_node_with_no_value_and_its_ties_are_left_out_and_counted():
    g = graph(TRIANGLES + [("a", "g"), ("g", "f")])
    out = mix(g, {**GROUPS, "g": None})
    assert out["left_out"] == {"nodes": 1, "ties": 2}
    assert out["observed"]["ei"] == pytest.approx((1 - 6) / 7)


def test_r1_6_one_group_is_refused():
    with pytest.raises(chance.ChanceError, match="one group"):
        mix(graph(), dict.fromkeys(GROUPS, "X"))


def test_r1_6_one_distinct_number_is_refused():
    with pytest.raises(chance.ChanceError, match="one distinct"):
        mix(graph(), dict.fromkeys(GROUPS, "4"), numeric=True)


def test_a_numeric_column_with_a_word_in_it_is_refused():
    with pytest.raises(chance.ChanceError, match="not numbers"):
        mix(graph(), {**GROUPS, "a": "3"}, numeric=True)


def test_a_column_no_node_has_is_refused():
    with pytest.raises(chance.ChanceError, match="No node has a value"):
        mix(graph(), {})


# ─── R2: against shuffled labels ──────────────────────────────────────────────

def test_r2_1_every_shuffle_keeps_each_group_size():
    codes = [0, 0, 0, 1, 1, 2]
    rows = chance.shuffled_labels(codes, 200, seed=3)
    assert rows.shape == (200, 6)
    assert all(sorted(row) == codes for row in rows.tolist())
    assert len({tuple(row) for row in rows.tolist()}) > 1


def test_r2_2_the_shuffles_centre_on_what_group_sizes_alone_produce():
    # Six nodes in two groups of three: a tie joins one group with chance 2·3·2 / (6·5) = 0.4,
    # so the E-I index expected under shuffling is 0.6 − 0.4 = 0.2.
    entry = mix(graph(), GROUPS, permutations=10_000)["chance"]["ei"]
    assert set(entry) == {"observed", "mean", "low", "high", "share"}
    assert entry["mean"] == pytest.approx(0.2, abs=0.02)
    assert entry["low"] <= entry["mean"] <= entry["high"]
    assert entry["observed"] == pytest.approx(-5 / 7)


def test_r2_3_a_perfectly_sorted_graph_gets_the_smallest_share_and_never_zero():
    left = [(f"l{i}", f"l{j}") for i in range(8) for j in range(i + 1, 8)]
    right = [(f"r{i}", f"r{j}") for i in range(8) for j in range(i + 1, 8)]
    g = graph(left + right + [("l0", "r0")])
    values = {n: n[0] for n in g}
    entry = mix(g, values, permutations=1000)["chance"]["ei"]
    assert entry["share"] == pytest.approx(1 / 1001)
    assert entry["share"] > 0


@pytest.mark.parametrize("n", [99, 10_001])
def test_r2_4_a_shuffle_count_outside_the_range_is_refused(n):
    with pytest.raises(chance.ChanceError, match="between 100 and 10,000"):
        mix(graph(), GROUPS, permutations=n)


def test_r2_4_the_default_is_1000_shuffles():
    assert chance.PERMUTATIONS == 1000
    assert mix(graph(), GROUPS)["permutations"] == 1000


def test_r2_5_the_same_seed_gives_the_same_numbers_and_a_drawn_seed_is_reported():
    assert mix(graph(), GROUPS, seed=42) == mix(graph(), GROUPS, seed=42)
    drawn = mix(graph(), GROUPS, seed=None)
    assert isinstance(drawn["seed"], int)
    assert mix(graph(), GROUPS, seed=drawn["seed"]) == drawn


# ─── R4.3: what is set aside ──────────────────────────────────────────────────

def test_r4_3_self_loops_and_repeated_ties_are_set_aside_and_counted():
    raw = edges(TRIANGLES + [("a", "a"), ("a", "b"), ("b", "a")])
    g, set_aside = chance.simple_graph(sorted(GROUPS), raw, False)
    assert set_aside == {"self_loops": 1, "repeated_ties": 2}
    assert g.number_of_edges() == 7 and not nx.number_of_selfloops(g)


def test_directed_ties_both_ways_are_two_ties_not_a_repeat():
    raw = edges([("a", "b"), ("b", "a")], directed=True)
    g, set_aside = chance.simple_graph(["a", "b"], raw, True)
    assert g.number_of_edges() == 2 and set_aside == {"self_loops": 0, "repeated_ties": 0}
