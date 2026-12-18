"""Group mixing and structure compared with chance.

Spec: specs/against-chance

The oracles are hand-worked values on small graphs, networkx's own functions for the measures,
and the expectation under random labelling for the shuffles.
"""

import itertools
import random
import re
from collections import Counter

import networkx as nx
import pytest

import chance

#: chance follows networkx 3.7's Louvain step for step. Earlier networkx (the one Python 3.11
#: installs) finds other communities for the same seed, so a test that compares chance with
#: networkx's own Louvain runs only against 3.7 or later.
_NX = tuple(int(p) for p in re.match(r"(\d+)\.(\d+)", nx.__version__).groups())
NX_LOUVAIN = _NX >= (3, 7)
needs_nx_louvain = pytest.mark.skipif(
    not NX_LOUVAIN, reason=f"compares with networkx 3.7's Louvain; this is networkx {nx.__version__}")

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
    assert set(entry) == {"observed", "mean", "low", "high", "share", "compared"}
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


_SEEDED_RUN = """
import json, random, sys
sys.path.insert(0, ".")
import networkx as nx
import chance
rnd = random.Random(1)
g = nx.Graph()
g.add_nodes_from(f"n{i}" for i in range(60))
while g.number_of_edges() < 400:
    a, b = rnd.randrange(60), rnd.randrange(60)
    if a != b:
        g.add_edge(f"n{a}", f"n{b}")
values = {f"n{i}": "AB"[i % 2] for i in range(0, 60, 3)}  # under half the nodes have a value
print(json.dumps(chance.mixing(g, values, numeric=False, permutations=100, seed=3)))
"""


def test_r2_5_the_same_seed_gives_the_same_numbers_in_another_python_process():
    # Text hashes differ from one Python process to the next, so an order taken from a set of
    # node ids differs too. The shuffles must follow the graph's order, not a set's.
    import json
    import os
    import subprocess  # nosec B404 - runs this interpreter on the text above
    import sys
    from pathlib import Path

    def run(hash_seed):
        done = subprocess.run(  # nosec B603
            [sys.executable, "-c", _SEEDED_RUN], cwd=Path(chance.__file__).parent, check=True,
            capture_output=True, text=True, env={**os.environ, "PYTHONHASHSEED": hash_seed})
        return json.loads(done.stdout)

    first = run("1")
    assert first["left_out"]["nodes"] == 40
    assert run("2") == first == run("3")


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
    assert set(entry) == {"observed", "mean", "low", "high", "share", "compared"}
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


# ─── Gaps mutation testing found ──────────────────────────────────────────────

import warnings  # noqa: E402

import numpy as np  # noqa: E402


def every_shuffle_by_networkx(g, values, numeric, permutations, seed):
    """The chance values networkx gives for each shuffle mixing makes: same labels, same order."""
    order = list(g)
    if numeric:
        base = np.array([float(values[n]) for n in order])
    else:
        names = sorted(set(values.values()))
        base = np.array([names.index(values[n]) for n in order])
    rows = chance.shuffled_labels(base, permutations, seed)
    out = []
    for row in rows:
        h = g.copy()
        if numeric:
            nx.set_node_attributes(h, dict(zip(order, row.tolist(), strict=True)), "v")
            out.append(nx.numeric_assortativity_coefficient(h, "v"))
        else:
            nx.set_node_attributes(h, {n: names[c] for n, c in zip(order, row, strict=True)}, "v")
            out.append(nx.attribute_assortativity_coefficient(h, "v"))
    return np.array(out)


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("numeric", [False, True])
def test_every_shuffled_value_is_what_networkx_gives_for_those_labels(directed, numeric):
    rnd = random.Random(11)
    g = random_graph(30, 90, seed=12, directed=directed)
    values = {n: str(rnd.randrange(18, 80)) if numeric else rnd.choice("ABC") for n in g}
    out = mix(g, values, numeric=numeric, permutations=100, seed=13)
    expected = every_shuffle_by_networkx(g, values, numeric, 100, 13)
    entry = out["chance"]["assortativity"]
    assert entry["observed"] == out["observed"]["assortativity"]
    assert entry["mean"] == pytest.approx(expected.mean(), abs=1e-9)
    assert entry["low"] == pytest.approx(np.percentile(expected, 2.5), abs=1e-9)
    assert entry["high"] == pytest.approx(np.percentile(expected, 97.5), abs=1e-9)


def test_shuffles_made_in_small_batches_are_the_same_shuffles(monkeypatch):
    whole = mix(graph(), GROUPS, permutations=100, seed=4)
    monkeypatch.setattr(chance, "_BATCH_CELLS", 20)
    assert mix(graph(), GROUPS, permutations=100, seed=4) == whole
    rows = list(chance._shuffles(np.arange(6), 100, np.random.default_rng(1), batch=7))
    assert sum(len(r) for r in rows) == 100 and max(len(r) for r in rows) == 7


def test_the_same_seed_shuffles_the_same_way():
    codes = [0, 0, 1, 1, 2, 2]
    assert (chance.shuffled_labels(codes, 100, 5) == chance.shuffled_labels(codes, 100, 5)).all()


def test_ties_only_between_groups_are_far_from_chance_on_both_sides():
    pairs = [(f"x{i}", f"y{j}") for i in range(10) for j in range(10) if (i + j) % 2]
    g = graph(pairs)
    out = mix(g, {n: n[0] for n in g})
    assert out["observed"]["ei"] == 1.0
    assert out["chance"]["ei"]["share"] == pytest.approx(1 / 1001)
    assert out["chance"]["assortativity"]["share"] == pytest.approx(1 / 1001)
    ages = {n: str(int(n[1:]) + (1 if n[0] == "x" else 90)) for n in g}
    numeric = mix(g, ages, numeric=True)
    assert numeric["observed"]["assortativity"] < -0.9
    assert numeric["chance"]["assortativity"]["share"] == pytest.approx(1 / 1001)


def test_a_group_whose_members_have_no_ties_leaves_assortativity_undefined():
    g = graph([("a", "b"), ("b", "c")], nodes=["a", "b", "c", "d", "e"])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        out = mix(g, {"a": "X", "b": "X", "c": "X", "d": "Y", "e": "Y"})
    assert out["observed"] == {"ei": -1.0, "assortativity": None}
    assert out["chance"]["assortativity"] == {"observed": None, "mean": None, "low": None,
                                              "high": None, "share": None,
                                              "compared": 0}
    assert out["groups"]["Y"] == {"size": 2, "internal": 0, "external": 0, "ei": None}


def test_group_sizes_are_counted_per_group():
    groups = mix(graph(), {**GROUPS, "c": "Y"})["groups"]
    assert groups["X"]["size"] == 2 and groups["Y"]["size"] == 4


def test_a_valued_node_with_no_ties_last_in_order_is_measured_like_networkx():
    g = graph(TRIANGLES, nodes=sorted(GROUPS) + ["z"])
    values = {**GROUPS, "z": "Y"}
    nx.set_node_attributes(g, values, "group")
    out = mix(g, values)
    assert out["observed"]["assortativity"] == pytest.approx(
        nx.attribute_assortativity_coefficient(g, "group"), abs=1e-9)


def test_a_blank_value_is_left_out_like_a_missing_one():
    g = graph(TRIANGLES + [("a", "g"), ("g", "f")])
    out = mix(g, {**GROUPS, "g": "   "})
    assert out["left_out"] == {"nodes": 1, "ties": 2}


def test_one_tie_is_enough_and_none_is_refused_exactly():
    out = mix(graph([("a", "b")]), {"a": "X", "b": "Y"})
    assert out["observed"]["ei"] == 1.0
    assert out["graph"] == {"nodes": 2, "ties": 1, "directed": False}
    with pytest.raises(chance.ChanceError) as refused:
        mix(graph([("a", "b")], nodes=["a", "b", "c"]), {"a": "X", "c": "Y"})
    assert str(refused.value) == "No tie joins two nodes that have a value in the column."


def test_the_refusals_read_exactly():
    cases = [
        (lambda: mix(graph(), {}),
         "No node has a value in the column. Check the column name with gephi_get_columns."),
        (lambda: mix(graph(), {**GROUPS, "a": "north"}, numeric=True),
         "The column holds values that are not numbers (e.g. 'north'); measure it as "
         "categories (numeric=false)."),
        (lambda: mix(graph(), dict.fromkeys(GROUPS, "X")),
         "The column has one group among the measured nodes, so mixing between groups is "
         "undefined."),
        (lambda: mix(graph(), dict.fromkeys(GROUPS, "4"), numeric=True),
         "The column has one distinct number among the measured nodes, so assortativity is "
         "undefined."),
        (lambda: mix(graph(), GROUPS, permutations=50),
         "permutations must be between 100 and 10,000."),
        (lambda: chance.structure(ring_lattice(), rewirings=10, seed=1),
         "rewirings must be between 20 and 1,000."),
        (lambda: chance.structure(graph([("a", "b")]), rewirings=20, seed=1),
         "This graph cannot be rewired while keeping every degree (too few edges, or too "
         "dense), so there is no comparison to make."),
    ]
    for call, message in cases:
        with pytest.raises(chance.ChanceError) as refused:
            call()
        assert str(refused.value) == message


def test_every_self_loop_is_counted():
    _, set_aside = chance.simple_graph(["a", "b"], edges([("a", "a"), ("b", "b"), ("a", "b")]),
                                       False)
    assert set_aside == {"self_loops": 2, "repeated_ties": 0}


def test_a_drawn_seed_fits_in_31_bits_and_varies():
    seeds = [chance.draw_seed(None) for _ in range(200)]
    assert all(0 <= s < 2**31 for s in seeds)
    assert max(seeds) >= 2**24 and len(set(seeds)) > 190


# The share: k counts chance values at least as extreme, and the share is (k + 1) / (n + 1).

def test_the_one_sided_share_counts_values_at_least_as_large():
    entry = chance.entry(3.0, np.array([0.0, 1, 2, 3, 4]), two_sided=False)
    assert entry["share"] == pytest.approx(3 / 6)


def test_the_two_sided_share_counts_values_at_least_as_far_from_the_mean():
    entry = chance.entry(3.0, np.array([0.0, 1, 2, 3, 4]), two_sided=True)
    assert entry["mean"] == 2.0 and entry["share"] == pytest.approx(5 / 6)


def test_a_value_equal_but_for_rounding_counts_as_equal():
    one = chance.entry(0.3, np.array([0.1 + 0.2, 0.0]), two_sided=False)
    assert one["share"] == pytest.approx(2 / 3)
    two = chance.entry(0.3, np.array([0.0, 0.1 + 0.2, -0.1 - 0.2]), two_sided=True)
    assert two["share"] == pytest.approx(3 / 4)


def test_low_and_high_are_the_2_5th_and_97_5th_percentiles():
    entry = chance.entry(50.0, np.arange(101, dtype=float), two_sided=False)
    assert entry["low"] == pytest.approx(2.5) and entry["high"] == pytest.approx(97.5)


def test_one_chance_value_is_enough_for_an_entry():
    assert chance.entry(1.0, np.array([0.0]), two_sided=False)["share"] == pytest.approx(0.5)


def test_an_undefined_observation_or_no_finite_chance_value_gives_an_empty_entry():
    empty = {"observed": None, "mean": None, "low": None, "high": None, "share": None,
             "compared": 0}
    assert chance.entry(float("nan"), np.array([0.1, 0.2]), two_sided=True) == empty
    assert chance.entry(0.1, np.array([np.nan, np.nan]), two_sided=True) == empty


def test_the_numeric_kernel_is_pearson_per_row_and_nan_where_nothing_varies():
    rows = np.array([[1.0, 2, 3, 4], [0.01, 0.02, 0.04, 0.03], [5.0, 5, 5, 5]])
    x, y = np.array([0, 1, 2, 0]), np.array([1, 2, 3, 3])
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # a constant row is NaN by rule, not by dividing by 0
        got = chance._numeric_r(rows, x, y)
    for row, value in zip(rows[:2], got[:2], strict=True):
        assert value == pytest.approx(np.corrcoef(row[x], row[y])[0, 1], abs=1e-12)
    assert np.isnan(got[2])


# Rewiring

def test_directed_rewiring_moves_ties_and_repeats_with_its_seed():
    g = random_graph(30, 90, seed=14, directed=True)
    first = [sorted(h.edges()) for h in chance.rewired(g, 3, seed=15)]
    again = [sorted(h.edges()) for h in chance.rewired(g, 3, seed=15)]
    assert first == again
    assert all(len(set(edges_) & set(g.edges())) < 0.7 * g.number_of_edges() for edges_ in first)


def test_undirected_rewiring_moves_ties_and_repeats_with_its_seed():
    g = random_graph(30, 90, seed=14)
    first = [sorted(map(sorted, h.edges())) for h in chance.rewired(g, 3, seed=15)]
    again = [sorted(map(sorted, h.edges())) for h in chance.rewired(g, 3, seed=15)]
    assert first == again
    before = set(map(frozenset, g.edges()))
    assert all(len({frozenset(e) for e in edges_} & before) < 0.7 * g.number_of_edges()
               for edges_ in first)
    assert first[0] != first[1] != first[2]


def test_rewired_graphs_keep_isolates_and_every_node():
    g = random_graph(30, 60, seed=20)
    g.add_node("alone")
    for h in chance.rewired(g, 5, seed=21):
        assert set(h) == set(g) and h.degree("alone") == 0


@pytest.mark.parametrize("seed", [22, 23])
def test_clustering_equals_networkx_with_isolates_and_leaves(seed):
    g = random_graph(60, 150, seed=seed)
    g.add_edge("leaf", "n0")
    g.add_node("alone")
    assert chance._clustering(g) == pytest.approx(nx.average_clustering(g), abs=1e-12)
    d = random_graph(40, 120, seed=seed, directed=True)
    assert chance._clustering(d) == pytest.approx(nx.average_clustering(d), abs=1e-12)
    assert chance._clustering(graph([("a", "b"), ("b", "c"), ("a", "c")])) == 1.0


@pytest.mark.parametrize("seed", [24, 25, 26])
def test_directed_clustering_equals_networkx_with_two_way_ties_isolates_and_leaves(seed):
    d = random_graph(50, 300, seed=seed, directed=True)
    d.add_edges_from([("n0", "n1"), ("n1", "n0"), ("n1", "n2"), ("n2", "n1"), ("n0", "n2"),
                      ("leaf", "n0"), ("n3", "tip"), ("pair", "mate"), ("mate", "pair")])
    d.add_node("alone")
    assert any(d.has_edge(b, a) for a, b in d.edges())
    assert chance._clustering(d) == pytest.approx(nx.average_clustering(d), abs=1e-12)


def test_an_integer_seed_and_a_generator_seeded_with_it_rewire_alike():
    g = ring_lattice()
    by_int = [sorted(h.edges()) for h in chance.rewired(g, 3, seed=16)]
    by_rng = [sorted(h.edges()) for h in chance.rewired(g, 3, seed=random.Random(16))]
    assert by_int == by_rng


def test_the_first_rewired_graph_comes_after_the_burn_in():
    g = ring_lattice()
    first = next(iter(chance.rewired(g, 1, seed=17)))
    kept = len(set(map(frozenset, first.edges())) & set(map(frozenset, g.edges())))
    assert kept < 0.5 * g.number_of_edges()


def test_two_ties_can_be_rewired():
    out = chance.structure(graph([("a", "b"), ("c", "d")]), rewirings=20, seed=1)
    assert out["graph"] == {"nodes": 4, "ties": 2, "directed": False}


def test_the_structure_share_is_one_sided():
    rnd = random.Random(18)
    pairs = {(f"a{rnd.randrange(20)}", f"b{rnd.randrange(20)}") for _ in range(80)}
    out = chance.structure(graph(sorted(pairs)), rewirings=50, seed=19)
    assert out["observed"]["clustering"] == 0.0
    assert out["chance"]["clustering"]["share"] == 1.0


# The sentence, word for word

def test_the_mixing_sentence_reads_exactly():
    text = chance.sentence(mixing_result(1 / 1001))
    assert text == (
        "E-I index -0.42 (ties mostly inside groups). With the group labels shuffled 1,000 "
        "times, 95% of values fell between -0.11 and 0.09, and 0 of 1,000 were as far from their "
        "mean (share 0.001), so a value like this is unlikely from chance alone. Assortativity "
        "0.30 (like tends to tie to like). With the group labels shuffled 1,000 times, 95% of "
        "values fell between -0.11 and 0.09, and 0 of 1,000 were as far from their mean (share "
        "0.001), so a value like this is unlikely from chance alone.")


def test_the_within_chance_sentence_reads_exactly():
    result = mixing_result(95 / 1001, observed=0.25)
    result["chance"].pop("assortativity")
    assert chance.sentence(result) == (
        "E-I index 0.25 (ties mostly between groups) is within what shuffled labels produce: "
        "with the group labels shuffled 1,000 times, 95% of values fell between -0.11 and 0.09, "
        "and 94 of 1,000 were as far from their mean (share 0.095).")


def test_the_numeric_and_structure_sentences_read_exactly():
    numeric = {"permutations": 100, "observed": {"assortativity": -0.5},
               "chance": {"assortativity": chance_entry(-0.5, 0.5)}}
    assert chance.sentence(numeric) == (
        "Assortativity -0.50 (ties tend to join unlike nodes) is within what shuffled values "
        "produce: with the column's values shuffled across the nodes 100 times, 95% of values "
        "fell between -0.11 and 0.09, and 49 of 100 were as far from their mean (share 0.500).")
    structure = {"rewirings": 100, "observed": {"clustering": 0.2},
                 "chance": {"clustering": chance_entry(0.2, 0.5)}}
    assert chance.sentence(structure) == (
        "Average clustering 0.20 is within what rewiring that keeps every degree produces: in "
        "100 rewired graphs that keep every node's degree, 95% of values fell between -0.11 and "
        "0.09, and 49 of 100 were as high (share 0.500).")


@pytest.mark.parametrize(("measure", "value", "gloss"), [
    ("ei", -0.1, "ties mostly inside groups"), ("ei", 0.1, "ties mostly between groups"),
    ("ei", 0.0, "as many ties between groups as inside them"),
    ("assortativity", 0.1, "like tends to tie to like"),
    ("assortativity", -0.1, "ties tend to join unlike nodes"),
    ("assortativity", 0.0, "no tendency either way"),
    ("ei", -0.5, "ties mostly inside groups"), ("ei", 0.5, "ties mostly between groups"),
    ("assortativity", 0.5, "like tends to tie to like"),
    ("assortativity", -0.5, "ties tend to join unlike nodes"),
    ("clustering", 0.5, ""), ("modularity", 0.5, "")])
def test_each_measure_is_glossed_by_its_sign(measure, value, gloss):
    assert chance._gloss(measure, value) == gloss


def test_an_undefined_measure_does_not_hide_the_ones_after_it():
    result = mixing_result(0.01)
    result["chance"] = {"assortativity": dict.fromkeys(chance_entry(0, 0), None),
                        "ei": chance_entry(-0.42, 0.01)}
    text = chance.sentence(result)
    assert text.startswith("Assortativity is undefined for this graph. E-I index -0.42")


def test_the_count_in_the_sentence_is_recovered_from_the_share_exactly():
    result = mixing_result(501 / 1001)
    result["chance"].pop("assortativity")
    assert "500 of 1,000 were as far" in chance.sentence(result)


def test_the_modularity_share_is_one_sided(monkeypatch):
    calls = iter(range(10_000))

    def rising(g, rng):
        return next(calls) / 100  # the observed graph scores lowest, every rewiring above it

    monkeypatch.setattr(chance, "_modularity", rising)
    out = chance.structure(ring_lattice(), rewirings=20, seed=1)
    assert out["chance"]["modularity"]["share"] == 1.0


# ─── Gaps the test audit found ────────────────────────────────────────────────

def test_r3_2_a_directed_graph_with_no_three_step_path_can_be_rewired():
    # People -> organisations: every tie runs one way between two kinds of node, so no directed
    # path has three steps. It is sparse and rewirable all the same.
    rnd = random.Random(30)
    pairs = sorted({(f"p{rnd.randrange(60)}", f"o{rnd.randrange(25)}") for _ in range(200)})
    g = graph(pairs, directed=True)
    out = chance.structure(g, rewirings=20, seed=31)
    assert out["graph"]["directed"] is True
    for h in chance.rewired(g, 5, seed=32):
        assert dict(h.in_degree()) == dict(g.in_degree())
        assert dict(h.out_degree()) == dict(g.out_degree())
        assert nx.number_of_selfloops(h) == 0


def _two_triangle_share(g, samples, seed):
    hits = 0
    for h in chance.rewired(g, samples, seed=seed):
        hits += nx.number_connected_components(h) == 2
    return hits / samples


def test_r3_1_rewired_graphs_are_drawn_uniformly_over_graphs_with_the_degrees():
    # Six nodes of degree 2 make 70 graphs: 60 six-cycles and 10 pairs of triangles. A chain that
    # counted only accepted swaps would weight each graph by how many swaps it allows, and give
    # the pairs of triangles about 0.20 instead of 10 / 70.
    cycle = graph([(f"c{i}", f"c{(i + 1) % 6}") for i in range(6)])
    assert _two_triangle_share(cycle, 20_000, seed=33) == pytest.approx(10 / 70, abs=0.02)


def _same_degree_digraphs(pairs):
    """Every simple directed graph with these in- and out-degrees, found by joining each
    out-end to each in-end in every order: independent of the chain under test."""
    outs, ins = [u for u, _ in pairs], [v for _, v in pairs]
    found = set()
    for order in itertools.permutations(ins):
        ties = list(zip(outs, order, strict=True))
        if all(u != v for u, v in ties) and len(set(ties)) == len(ties):
            found.add(frozenset(ties))
    return found


def test_r3_1_directed_rewiring_reaches_every_graph_with_the_degrees_and_draws_them_evenly():
    """A swap of two directed ties cannot reverse a three-node cycle. Here b -> c -> d -> b can
    only become b -> d -> c -> b by way of other graphs, and the chain still reaches all 23
    graphs with these degrees, each about 1 time in 23."""
    pairs = [("a", "b"), ("a", "c"), ("a", "d"), ("b", "c"), ("c", "d"), ("d", "b"), ("e", "f")]
    every = _same_degree_digraphs(pairs)
    assert len(every) == 23
    assert frozenset([("a", "b"), ("a", "c"), ("a", "d"), ("b", "d"), ("d", "c"), ("c", "b"),
                      ("e", "f")]) in every
    drawn = Counter(frozenset(h.edges()) for h in chance.rewired(nx.DiGraph(pairs), 20_000,
                                                                  seed=40))
    assert set(drawn) == every
    assert all(count / 20_000 == pytest.approx(1 / 23, abs=0.01) for count in drawn.values())


def test_r3_1_a_graph_whose_ties_cannot_move_at_all_is_refused_but_one_that_rarely_can_is_not():
    with pytest.raises(chance.ChanceError, match="cannot be rewired"):
        list(chance.rewired(graph(TRIANGLES[:3]), 1, seed=34))
    # A star cannot swap: every tie shares the hub. A star plus one separate tie can, rarely.
    star = [("h", f"s{i}") for i in range(8)]
    assert list(chance.rewired(graph([*star, ("x", "y")]), 2, seed=35))


def test_the_sentence_counts_only_the_defined_shuffles_and_says_how_many_were_left_out():
    g = graph([("a", "b"), ("b", "c")], nodes=list("abcde"))
    out = chance.mixing(g, dict(zip("abcde", "XYXYX", strict=True)), numeric=False,
                        permutations=1000, seed=1)
    entry = out["chance"]["assortativity"]
    assert 0 < entry["compared"] < 1000
    k = round(entry["share"] * (entry["compared"] + 1)) - 1
    text = chance.sentence(out)
    assert f"{k:,} of {entry['compared']:,}" in text
    assert f"{1000 - entry['compared']:,} shuffles where it was undefined were left out" in text


def test_a_number_that_is_not_finite_is_left_out_like_a_missing_value():
    g = random_graph(20, 40, seed=36)
    values = {n: float(i) for i, n in enumerate(sorted(g))}
    values["n0"], values["n1"] = "nan", float("inf")
    out = chance.mixing(g, values, numeric=True, permutations=200, seed=37)
    assert out["left_out"]["nodes"] == 2
    assert out["observed"]["assortativity"] is not None


def test_r3_4_clustering_reads_ties_not_their_weights():
    """Spec: specs/against-chance (R3.4). Clustering counts triangles, so a tie's weight must
    not change it."""
    g = nx.Graph()
    g.add_weighted_edges_from([("a", "b", 5.0), ("b", "c", 0.5), ("a", "c", 2.0),
                               ("c", "d", 9.0), ("d", "e", 1.0)])
    assert chance._clustering(g) == pytest.approx(nx.average_clustering(g), abs=1e-12)


def test_r5_1_the_sentence_counts_rewired_graphs_left_out_as_rewired_graphs():
    result = {"rewirings": 100, "observed": {"clustering": 0.5},
              "chance": {"clustering": {"observed": 0.5, "mean": 0.2, "low": 0.1, "high": 0.3,
                                        "share": 1 / 91, "compared": 90}}}
    text = chance.sentence(result)
    assert "0 of 90 were as high" in text
    assert "10 rewired graphs where it was undefined were left out" in text


# Louvain: the communities, the modularity and the random draws are networkx's for the seed

def planted_groups(groups, size, inside, between, seed, directed=False):
    """Dense groups with a few ties between them, so Louvain merges over several levels."""
    rnd = random.Random(seed)
    names = [f"n{i}" for i in range(groups * size)]
    pairs = []
    for i, a in enumerate(names):
        for j, b in enumerate(names):
            if i != j and (directed or i < j):
                p = inside if i // size == j // size else between
                if rnd.random() < p:
                    pairs.append((a, b))
    return graph(pairs, nodes=names, directed=directed)


def louvain_cases(directed):
    yield random_graph(60, 150, seed=30, directed=directed)            # sparse, with isolates
    yield random_graph(40, 400, seed=31, directed=directed)            # dense
    yield random_graph(300, 900, seed=32, directed=directed)
    yield planted_groups(6, 12, 0.6, 0.02, seed=33, directed=directed)
    yield planted_groups(12, 8, 0.8, 0.01, seed=34, directed=directed)
    yield graph([("a", "b")], nodes=["a", "b", "alone"], directed=directed)
    weighted = planted_groups(5, 10, 0.5, 0.05, seed=35, directed=directed)
    rnd = random.Random(36)
    for _, _, data in weighted.edges(data=True):
        data["weight"] = rnd.randrange(1, 6)
    yield weighted
    looped = random_graph(50, 140, seed=37, directed=directed)
    looped.add_edge("n1", "n1")
    looped.add_edge("n7", "n7", weight=3)
    yield looped


@needs_nx_louvain
@pytest.mark.parametrize("directed", [False, True])
def test_modularity_is_networkx_louvain_modularity_and_draws_for_the_same_seed(directed):
    for case, g in enumerate(louvain_cases(directed)):
        for seed in range(6):
            mine, reference = random.Random(seed), random.Random(seed)
            expected = nx.community.modularity(
                g, nx.community.louvain_communities(g, seed=reference))
            assert chance._modularity(g, mine) == pytest.approx(expected, abs=1e-9), (case, seed)
            assert mine.getstate() == reference.getstate(), (case, seed)


@needs_nx_louvain
@pytest.mark.parametrize("directed", [False, True])
def test_louvain_finds_the_communities_networkx_finds_for_the_same_seed(directed):
    for case, g in enumerate(louvain_cases(directed)):
        for seed in range(6):
            expected = nx.community.louvain_communities(g, seed=random.Random(seed))
            found = chance._louvain(g, random.Random(seed))
            assert sorted(map(sorted, found)) == sorted(map(sorted, expected)), (case, seed)


@pytest.mark.parametrize("directed", [False, True])
def test_modularity_of_a_graph_with_no_ties_is_zero_and_draws_nothing(directed):
    g = graph([], nodes=["a", "b", "c"], directed=directed)
    rng = random.Random(1)
    before = rng.getstate()
    assert chance._modularity(g, rng) == 0
    assert rng.getstate() == before


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("ties", [[], [("a", "b", 0.0), ("b", "c", 0.0)], [("a", "b", 1.0), ("b", "c", -1.0)]])
def test_modularity_of_ties_that_weigh_nothing_is_zero_where_networkx_divides_by_their_total(
        monkeypatch, directed, ties):
    """networkx before 3.7, the one Python 3.11 installs, divides by the total weight of the ties
    instead of returning 0. A modularity that does what that version does must not reach it."""
    def divides_by_the_total(g, communities, weight="weight", resolution=1):
        return 1 / g.size(weight=weight)

    monkeypatch.setattr(nx.community, "modularity", divides_by_the_total)
    g = nx.DiGraph() if directed else nx.Graph()
    g.add_nodes_from("abcd")
    g.add_weighted_edges_from(ties)

    rng, louvain_only = random.Random(1), random.Random(1)
    assert chance._modularity(g, rng) == 0
    # Louvain still runs and draws, so every later draw of a run matches networkx 3.7's.
    chance._louvain(g, louvain_only)
    assert rng.getstate() == louvain_only.getstate()


@pytest.mark.parametrize("directed", [False, True])
def test_r3_5_a_level_s_modularity_is_networkx_modularity_of_that_partition(directed):
    """Louvain stops when a level raises modularity by no more than networkx's threshold, so the
    level's modularity must be networkx's for the same partition, weights and self-loops
    included."""
    g = planted_groups(4, 8, 0.6, 0.05, seed=40, directed=directed)
    rnd = random.Random(41)
    for _, _, data in g.edges(data=True):
        data["weight"] = rnd.randrange(1, 6)
    g.add_edge("n3", "n3", weight=2)
    nodes = list(g)
    number = {n: i for i, n in enumerate(nodes)}
    out = [{} for _ in nodes]
    into = [{} for _ in nodes] if directed else out
    for a, b, w in g.edges(data="weight", default=1):
        out[number[a]][number[b]] = w
        into[number[b]][number[a]] = w
    out_degree, in_degree = chance._degrees(out, into, directed)
    for partition in ([i // 8 for i in range(len(nodes))], [i % 3 for i in range(len(nodes))],
                      [0] * len(nodes), list(range(len(nodes)))):
        groups = [{nodes[i] for i, c in enumerate(partition) if c == k}
                  for k in sorted(set(partition))]
        expected = nx.community.modularity(g, groups)
        found = chance._level_modularity(out, partition, out_degree, in_degree, directed)
        assert found == pytest.approx(expected, abs=1e-12), partition[:10]


# ─── The faster paths give what the plain ones give ───────────────────────────

def weighted_cases(directed):
    """Graphs whose ties weigh whole numbers above 0, where Louvain keeps each node's totals."""
    yield random_graph(60, 150, seed=50, directed=directed)
    yield random_graph(40, 400, seed=51, directed=directed)
    yield planted_groups(6, 12, 0.6, 0.02, seed=52, directed=directed)
    for seed, weights in ((53, [1, 2, 3, 4, 5]), (54, [1.0, 2.0, 7.0]), (55, [True, 2, 3.0])):
        g = planted_groups(5, 10, 0.5, 0.05, seed=seed, directed=directed)
        rnd = random.Random(seed)
        for _, _, data in g.edges(data=True):
            data["weight"] = rnd.choice(weights)
        g.add_edge("n1", "n1")
        g.add_edge("n7", "n7", weight=0.5)   # a tie to itself is no neighbour; any weight will do
        yield g
    # Every node ties to the same few hubs with one weight, so communities tie on gain and the
    # order of a node's ties decides.
    yield graph([(f"leaf{i}", hub) for i in range(12) for hub in ("h1", "h2", "h3")],
                directed=directed)


@pytest.mark.parametrize("directed", [False, True])
def test_kept_totals_make_the_moves_that_totals_added_up_afresh_make(directed, monkeypatch):
    """Louvain on whole-number weights keeps each node's totals between weighings. It must find
    what adding them up afresh finds: the same communities in the same order, with the same
    draws."""
    kept_calls = []
    kept = chance._moves_kept
    monkeypatch.setattr(chance, "_moves_kept",
                        lambda *args: kept_calls.append(1) or kept(*args))
    merged = 0
    for case, g in enumerate(weighted_cases(directed)):
        for seed in range(5):
            fast_rng, plain_rng = random.Random(seed), random.Random(seed)
            before = len(kept_calls)
            fast = chance._louvain(g, fast_rng)
            assert len(kept_calls) > before, (case, seed)
            with monkeypatch.context() as patch:
                patch.setattr(chance, "_whole_numbers", lambda neighbours: False)
                calls = len(kept_calls)
                plain = chance._louvain(g, plain_rng)
                assert len(kept_calls) == calls
            assert fast == plain, (case, seed)
            assert fast_rng.getstate() == plain_rng.getstate(), (case, seed)
            merged += any(len(group) > 1 for group in fast) and len(fast) > 1
    assert merged >= 30   # the comparison is of real partitions, not of every node alone


def test_two_communities_tied_on_gain_go_to_the_one_met_first_among_the_node_s_ties():
    """With kept totals a node's communities are no longer in the order of its ties, so a tie on
    gain is settled by reading that order. networkx is the reference."""
    g = graph([(f"leaf{i}", hub) for i in range(12) for hub in ("h1", "h2", "h3")])
    for seed in range(20):
        expected = nx.community.louvain_communities(g, seed=random.Random(seed))
        found = chance._louvain(g, random.Random(seed))
        assert sorted(map(sorted, found)) == sorted(map(sorted, expected)), seed


@pytest.mark.parametrize("weights, whole", [
    ([1, 2, 3], True), ([1.0, 4.0], True), ([True, 2], True),
    ([1, 0.5], False), ([1, 0], False), ([2, -1], False),
    ([1, float("nan")], False), ([1, float("inf")], False),
    ([1, 2 ** 52], False),          # too large for sums to stay exact
    ([1, "2"], False), ([1, [2]], False),
])
def test_only_whole_weights_above_zero_that_add_up_exactly_keep_their_totals(weights, whole):
    neighbours = [[(1, weight) for weight in weights], []]
    assert chance._whole_numbers(neighbours) is whole


@pytest.mark.parametrize("weight", [0.5, 0, -1, 2.5])
@pytest.mark.parametrize("directed", [False, True])
def test_other_weights_are_added_up_afresh_as_before(weight, directed, monkeypatch):
    monkeypatch.setattr(chance, "_moves_kept", lambda *args: pytest.fail("kept totals used"))
    g = planted_groups(4, 8, 0.6, 0.05, seed=56, directed=directed)
    # A tie with no tie back, so that its weight is the whole weight between its two nodes.
    a, b = next((a, b) for a, b in g.edges() if not (directed and g.has_edge(b, a)))
    g[a][b]["weight"] = weight
    out, into = chance._rows(g, list(g))
    out_degree, in_degree = chance._degrees(out, into, directed)
    m = sum(out_degree) if directed else sum(out_degree) / 2
    community, improved = chance._one_level(out, into, out_degree, in_degree, m, directed,
                                            random.Random(1))
    assert improved and 1 < len(set(community)) < len(community)


@needs_nx_louvain
@pytest.mark.parametrize("directed", [False, True])
def test_a_rewired_graph_is_measured_from_its_ties_as_from_the_graph_itself(directed):
    """structure() measures each rewired graph from the chain's list of ties. The rows Louvain
    reads, the clustering and the modularity must be those of the graph the chain stands for,
    to the last bit, with the same draws."""
    for case, g in enumerate([random_graph(40, 120, seed=60, directed=directed),
                              random_graph(200, 700, seed=61, directed=directed),
                              planted_groups(4, 10, 0.6, 0.05, seed=62, directed=directed)]):
        for state, chain in enumerate(chance._rewirings(g, 4, seed=63)):
            h = chain.graph()
            from_graph = chance._rows(h, list(h))
            from_ties = chain.rows()
            for a, b in zip(from_graph, from_ties, strict=True):
                # The order of each row matters: it settles ties between communities.
                assert [list(row.items()) for row in a] == [list(row.items()) for row in b]
            assert (from_ties[0] is from_ties[1]) is not directed
            assert chance._clustering(chain) == chance._clustering(h), (case, state)
            assert chance._clustering(h) > 0 or case == 0
            mine, reference = random.Random(state), random.Random(state)
            expected = float(nx.community.modularity(
                h, nx.community.louvain_communities(h, seed=reference)))
            assert chance._modularity(chain, mine) == expected, (case, state)
            assert expected > 0
            assert mine.getstate() == reference.getstate(), (case, state)


RING = [(i, (i + 1) % 8) for i in range(8)] + [(0, 4), (2, 6)]


@pytest.mark.parametrize("directed, expected", [
    (False, [[(0, 2), (0, 7), (0, 4), (1, 3), (1, 4), (2, 5), (2, 6), (3, 5), (4, 6), (6, 7)],
             [(0, 1), (0, 6), (0, 7), (1, 3), (2, 3), (2, 5), (2, 6), (4, 6), (4, 7), (4, 5)]]),
    (True, [[(0, 4), (0, 1), (1, 7), (2, 0), (2, 4), (3, 6), (4, 3), (5, 6), (6, 5), (7, 2)],
            [(0, 7), (0, 6), (1, 2), (2, 0), (2, 4), (3, 6), (4, 3), (5, 4), (6, 5), (7, 1)]]),
])
def test_r2_5_a_seed_rewires_to_the_graphs_it_always_has(directed, expected):
    """The swaps a seed makes are part of a reported result: the graphs below are the ones seed
    11 gave before ties were drawn straight from the generator's bits."""
    g = nx.DiGraph() if directed else nx.Graph()
    g.add_nodes_from(range(8))
    g.add_edges_from(RING)
    assert [list(h.edges()) for h in chance.rewired(g, 2, seed=11)] == expected


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("ties", [2, 3, 4, 5, 8, 9, 31, 32, 33, 300])
def test_ties_drawn_from_the_generator_s_bits_are_the_ties_randrange_draws(directed, ties):
    """For random.Random the swap loop takes a tie's number from getrandbits, as randrange
    does. A subclass is asked through randrange itself, so the two must rewire alike and leave
    the generator at the same place, whatever the number of ties (powers of two included)."""

    class Subclass(random.Random):
        pass

    g = nx.DiGraph() if directed else nx.Graph()
    g.add_edges_from((2 * i, 2 * i + 1) for i in range(ties))   # every swap is possible
    quick, through_randrange = random.Random(ties), Subclass(ties)
    a = [list(h.edges()) for h in chance.rewired(g, 3, seed=quick)]
    b = [list(h.edges()) for h in chance.rewired(g, 3, seed=through_randrange)]
    assert a == b
    assert a[0] != list(g.edges())
    assert quick.getstate() == through_randrange.getstate()


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("ties", [
    [("a", "b", 0.0), ("b", "c", 0.0)],     # every tie weighs nothing
    [("a", "a", 0.0)],                      # the one tie is a node's tie to itself
    [("a", "b", 1.0), ("b", "c", -1.0)],    # weights that cancel
])
def test_ties_that_weigh_nothing_in_total_leave_each_node_alone_as_networkx_leaves_it(
        directed, ties):
    """networkx gives modularity 0 when the weights add up to nothing, and so moves no node.
    Dividing by that total instead stopped the search with an error."""
    g = nx.DiGraph() if directed else nx.Graph()
    g.add_nodes_from("abcd")
    g.add_weighted_edges_from(ties)
    try:
        found = chance._louvain(g, random.Random(1))
    except ZeroDivisionError:
        found = "divided by the total weight, which is 0"
    if NX_LOUVAIN:  # earlier networkx divides by the total itself
        assert found == nx.community.louvain_communities(g, seed=random.Random(1))
    assert found == [{"a"}, {"b"}, {"c"}, {"d"}]
    assert chance._modularity(g, random.Random(1)) == 0
