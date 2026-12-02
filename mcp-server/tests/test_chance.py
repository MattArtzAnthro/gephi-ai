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


# ─── R3: against degree-preserving rewiring ───────────────────────────────────

def random_graph(n, m, seed, directed=False):
    rnd = random.Random(seed)
    pairs = set()
    while len(pairs) < m:
        s, t = f"n{rnd.randrange(n)}", f"n{rnd.randrange(n)}"
        if s != t and (directed or (t, s) not in pairs):
            pairs.add((s, t))
    return graph(sorted(pairs), nodes=[f"n{i}" for i in range(n)], directed=directed)


def test_r3_1_every_rewired_graph_keeps_every_degree():
    g = random_graph(40, 120, seed=1)
    rewired = list(chance.rewired(g, 25, seed=2))
    assert len(rewired) == 25
    for h in rewired:
        assert dict(h.degree()) == dict(g.degree())
    assert any(set(map(frozenset, h.edges())) != set(map(frozenset, g.edges())) for h in rewired)


def test_r3_2_directed_rewiring_keeps_in_and_out_degree():
    g = random_graph(40, 160, seed=3, directed=True)
    for h in chance.rewired(g, 20, seed=4):
        assert h.is_directed()
        assert dict(h.in_degree()) == dict(g.in_degree())
        assert dict(h.out_degree()) == dict(g.out_degree())


@pytest.mark.parametrize("directed", [False, True])
def test_r3_3_no_rewired_graph_has_a_self_loop_or_a_repeated_tie(directed):
    g = random_graph(30, 90, seed=5, directed=directed)
    for h in chance.rewired(g, 20, seed=6):
        assert nx.number_of_selfloops(h) == 0
        assert h.number_of_edges() == g.number_of_edges()
        assert not h.is_multigraph()


def ring_lattice():
    # 60 nodes, each tied to its 3 nearest neighbours on each side: clustering 0.6.
    pairs = [(f"r{i}", f"r{(i + k) % 60}") for i in range(60) for k in (1, 2, 3)]
    return graph(pairs)


def test_r3_4_a_ring_lattice_is_far_more_clustered_than_its_rewirings():
    out = chance.structure(ring_lattice(), rewirings=100, seed=7)
    entry = out["chance"]["clustering"]
    assert entry["observed"] == pytest.approx(0.6)
    assert entry["high"] < 0.3
    assert entry["share"] == pytest.approx(1 / 101)


def test_r3_5_two_dense_groups_have_more_modularity_than_their_rewirings():
    left = [(f"l{i}", f"l{j}") for i in range(12) for j in range(i + 1, 12) if (i + j) % 3]
    right = [(f"r{i}", f"r{j}") for i in range(12) for j in range(i + 1, 12) if (i + j) % 3]
    out = chance.structure(graph(left + right + [("l0", "r0"), ("l5", "r7")]), rewirings=50,
                           seed=8)
    entry = out["chance"]["modularity"]
    assert set(entry) == {"observed", "mean", "low", "high", "share"}
    assert entry["observed"] > entry["high"]
    assert entry["share"] == pytest.approx(1 / 51)
    assert out["observed"] == {"clustering": out["chance"]["clustering"]["observed"],
                               "modularity": entry["observed"]}


@pytest.mark.parametrize("n", [19, 1001])
def test_r3_6_a_rewiring_count_outside_the_range_is_refused(n):
    with pytest.raises(chance.ChanceError, match="between 20 and 1,000"):
        chance.structure(ring_lattice(), rewirings=n, seed=1)


def test_r3_6_the_default_is_100_rewirings():
    assert chance.REWIRINGS == 100
    out = chance.structure(ring_lattice(), rewirings=chance.REWIRINGS, seed=1)
    assert out["rewirings"] == 100
    assert out["swaps"] == {"burn_in": 1800, "between": 180}


def test_the_same_seed_rewires_the_same_way_and_a_drawn_seed_is_reported():
    g = ring_lattice()
    assert chance.structure(g, rewirings=20, seed=3) == chance.structure(g, rewirings=20, seed=3)
    drawn = chance.structure(g, rewirings=20, seed=None)
    assert chance.structure(g, rewirings=20, seed=drawn["seed"]) == drawn


@pytest.mark.parametrize("pairs", [[("a", "b")], [("a", "b"), ("a", "c"), ("b", "c")]])
def test_a_graph_that_cannot_be_rewired_is_refused(pairs):
    with pytest.raises(chance.ChanceError, match="cannot be rewired"):
        chance.structure(graph(pairs), rewirings=20, seed=1)


def test_r3_7_2000_nodes_and_10000_edges_are_compared_within_60_seconds():
    import time

    # A run costs a fixed burn-in plus the same work for each rewired graph, so 100 rewirings
    # take at most five times as long as 20. Twenty within 12 s therefore bounds 100 within 60 s,
    # without spending half a minute of every gate run on the full count.
    g = random_graph(2000, 10_000, seed=9)
    start = time.perf_counter()
    out = chance.structure(g, rewirings=20, seed=10)
    elapsed = time.perf_counter() - start
    assert out["rewirings"] == 20
    assert 5 * elapsed < 60, f"20 rewirings took {elapsed:.1f} s; 100 could take {5 * elapsed:.0f} s"


# ─── R5.1, R5.2: the sentence ─────────────────────────────────────────────────

def chance_entry(observed, share, low=-0.11, high=0.09, mean=0.0):
    return {"observed": observed, "mean": mean, "low": low, "high": high, "share": share}


def mixing_result(share, observed=-0.42):
    return {"permutations": 1000, "observed": {"ei": observed, "assortativity": 0.3},
            "chance": {"ei": chance_entry(observed, share),
                       "assortativity": chance_entry(0.3, share)}}


def test_r5_1_the_sentence_gives_the_value_the_range_and_the_count():
    text = chance.sentence(mixing_result(1 / 1001))
    assert "E-I index -0.42" in text
    assert "-0.11" in text and "0.09" in text
    assert "1,000" in text
    assert "0.001" in text


def test_r5_1_a_real_result_reads_as_its_numbers():
    out = mix(graph(), GROUPS)
    text = chance.sentence(out)
    entry = out["chance"]["ei"]
    assert f"{entry['observed']:.2f}" in text and f"{entry['low']:.2f}" in text
    assert "1,000" in text


@pytest.mark.parametrize("share", [0.3, 0.0501, 1.0])
def test_r5_2_a_share_above_0_05_is_never_called_different_from_chance(share):
    text = chance.sentence(mixing_result(share)).lower()
    assert "within what shuffled labels produce" in text
    for word in ("different", "unlikely", "significant", "beyond"):
        assert word not in text


def test_r5_2_a_share_of_0_05_or_less_says_shuffles_rarely_match_it():
    text = chance.sentence(mixing_result(0.05)).lower()
    assert "within what" not in text and "unlikely" in text


def test_the_structure_sentence_names_rewiring_and_its_count():
    entry = chance_entry(0.6, 1 / 101, low=0.05, high=0.12, mean=0.08)
    result = {"rewirings": 100, "observed": {"clustering": 0.6, "modularity": 0.2},
              "chance": {"clustering": entry,
                         "modularity": chance_entry(0.2, 0.4, low=0.1, high=0.3, mean=0.2)}}
    text = chance.sentence(result)
    assert "Average clustering 0.60" in text and "100 rewired graphs" in text
    assert "Modularity 0.20" in text and "within what rewiring" in text


def test_an_undefined_measure_is_said_to_be_undefined():
    result = mixing_result(0.01)
    result["chance"]["assortativity"] = {k: None for k in result["chance"]["assortativity"]}
    assert "Assortativity is undefined" in chance.sentence(result)


def test_a_numeric_column_is_described_as_values_not_labels():
    out = mix(graph(), {n: str(i) for i, n in enumerate(sorted(GROUPS))}, numeric=True)
    text = chance.sentence(out)
    assert "values" in text and "group labels" not in text
