"""Structural holes and Gould-Fernandez brokerage roles.

Spec: specs/brokerage

networkx is the reference for constraint. Effective size is held to Burt's definition, written
out below as a loop and checked against networkx's one-node-at-a-time computation and a hand
count. Roles are checked against hand counts on small graphs and against a brute-force count over
every ordered triple.
"""

import math
import random

import networkx as nx
import pytest

import brokerage


def edges(pairs, directed=False, weights=None):
    return [{"source": s, "target": t, "directed": directed,
             "weight": 1.0 if weights is None else weights[i]}
            for i, (s, t) in enumerate(pairs)]


def build(pairs, nodes=None, directed=False, weights=None):
    ids = nodes or sorted({n for p in pairs for n in p})
    g, _ = brokerage.build_graph(ids, edges(pairs, directed, weights), directed)
    return g


def random_pairs(n, m, seed, directed=False):
    rnd = random.Random(seed)
    pairs = set()
    while len(pairs) < m:
        s, t = f"n{rnd.randrange(n)}", f"n{rnd.randrange(n)}"
        if s != t and (directed or (t, s) not in pairs):
            pairs.add((s, t))
    return sorted(pairs)


def reference(pairs, directed, weights=None):
    g = nx.DiGraph() if directed else nx.Graph()
    for i, (s, t) in enumerate(pairs):
        g.add_edge(s, t, weight=1.0 if weights is None else weights[i])
    return g


def burt_effective_size(g, weight=None):
    """Burt's effective size, one node at a time, as a reference.

    A contact j of node i counts 1 less its redundancy: the sum over i's other contacts q of i's
    share of its tie strength on q, times j's tie to q over j's strongest tie. Tie strength is
    mutual (both directions added). A contact is a node with positive tie strength; a node with
    none has no measure.
    """
    directed = g.is_directed()

    def neighbours(u):
        found = set(g.predecessors(u)) | set(g.successors(u)) if directed else set(g[u])
        return found - {u}

    def strength(u, v):
        x = 0.0
        for a, b in ((u, v), (v, u)) if directed else ((u, v),):
            if g.has_edge(a, b):
                x += 1.0 if weight is None else g[a][b][weight]
        return x

    out = {}
    for i in g:
        tie = {j: strength(i, j) for j in neighbours(i)}
        total = sum(tie.values())
        if total == 0:
            out[i] = math.nan
            continue
        contacts = [j for j in tie if tie[j] > 0]
        size = 0.0
        for j in contacts:
            largest = max(strength(j, k) for k in neighbours(j))
            size += 1 - sum(tie[q] / total * strength(j, q) / largest
                            for q in contacts if q != j)
        out[i] = size
    return out


# ─── R1: structural holes ─────────────────────────────────────────────────────

@pytest.mark.parametrize("directed", [False, True])
def test_r1_1_constraint_matches_networkx(directed):
    pairs = random_pairs(40, 120, seed=1, directed=directed)
    holes = brokerage.holes(build(pairs, directed=directed), weighted=False)
    expected = nx.constraint(reference(pairs, directed))
    for node, value in expected.items():
        assert holes[node]["constraint"] == pytest.approx(value, abs=1e-9)


@pytest.mark.parametrize("directed", [False, True])
def test_r1_2_effective_size_matches_networkx(directed):
    pairs = random_pairs(40, 120, seed=2, directed=directed)
    holes = brokerage.holes(build(pairs, directed=directed), weighted=False)
    expected = burt_effective_size(reference(pairs, directed))
    for node, value in expected.items():
        assert holes[node]["effective_size"] == pytest.approx(value, abs=1e-9)


def test_r1_2_effective_size_by_hand_scales_by_the_contacts_strongest_tie():
    """a's ties: b (2) and c (1); b-c is 3, and c's strongest tie is to d (6).
    Contact b: redundancy (1/3) * (3/3) = 1/3. Contact c: (2/3) * (3/6) = 1/3. So 2 - 2/3 = 4/3.
    Scaling by the third party's strongest tie instead gives (1/3)(3/6) + (2/3)(3/3) = 5/6, 7/6."""
    g = build([("a", "b"), ("a", "c"), ("b", "c"), ("c", "d")], weights=[2.0, 1.0, 3.0, 6.0])
    assert brokerage.holes(g, weighted=True)["a"]["effective_size"] == pytest.approx(4 / 3)


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("weighted", [False, True])
def test_r1_2_reference_is_networkx_one_node_at_a_time(directed, weighted):
    """The reference above agrees with networkx's effective_size asked one node at a time, on
    every node that has an outgoing tie, with every weight positive. (networkx marks a directed
    node with only incoming ties undefined, and counts a weight-0 tie as a full contact.)"""
    pairs = random_pairs(30, 90, seed=7, directed=directed)
    rnd = random.Random(8)
    weights = [rnd.choice([1.0, 2.0, 5.0]) for _ in pairs]
    ref = reference(pairs, directed, weights)
    weight = "weight" if weighted else None
    ours = burt_effective_size(ref, weight)
    for v in ref:
        if ref.out_degree(v) if directed else ref.degree(v):
            assert ours[v] == pytest.approx(nx.effective_size(ref, [v], weight=weight)[v],
                                            abs=1e-9)


def test_r1_2_a_directed_node_with_only_incoming_ties_has_an_effective_size():
    g = build([("a", "z"), ("b", "z"), ("a", "b")], directed=True)
    assert brokerage.holes(g, weighted=False)["z"]["effective_size"] == pytest.approx(
        burt_effective_size(g)["z"])
    assert brokerage.holes(g, weighted=False)["z"]["effective_size"] is not None


@pytest.mark.parametrize("directed", [False, True])
def test_r1_3_weighted_measures_match_networkx_with_weights(directed):
    pairs = random_pairs(30, 90, seed=3, directed=directed)
    rnd = random.Random(4)
    weights = [rnd.choice([1.0, 2.0, 5.0]) for _ in pairs]
    holes = brokerage.holes(build(pairs, directed=directed, weights=weights), weighted=True)
    ref = reference(pairs, directed, weights)
    constraint = nx.constraint(ref, weight="weight")
    size = burt_effective_size(ref, weight="weight")
    for node in ref:
        assert holes[node]["constraint"] == pytest.approx(constraint[node], abs=1e-9)
        assert holes[node]["effective_size"] == pytest.approx(size[node], abs=1e-9)


def test_r1_3_unweighted_ignores_the_weights():
    pairs = [("a", "b"), ("b", "c"), ("a", "c"), ("c", "d")]
    plain = brokerage.holes(build(pairs), weighted=False)
    heavy = brokerage.holes(build(pairs, weights=[9.0, 1.0, 1.0, 3.0]), weighted=False)
    assert plain == heavy


def test_r1_3_repeated_ties_merge_and_their_weights_add():
    raw = edges([("a", "b"), ("b", "a"), ("b", "c"), ("c", "c")], weights=[1.0, 2.0, 4.0, 1.0])
    g, set_aside = brokerage.build_graph(["a", "b", "c"], raw, False)
    assert set_aside == {"self_loops": 1, "repeated_ties": 1}
    assert g["a"]["b"]["weight"] == 3.0 and g["b"]["c"]["weight"] == 4.0
    assert g.number_of_edges() == 2


def test_directed_ties_each_way_are_two_ties():
    g, set_aside = brokerage.build_graph(["a", "b"], edges([("a", "b"), ("b", "a")], True), True)
    assert g.number_of_edges() == 2 and set_aside == {"self_loops": 0, "repeated_ties": 0}


def test_r1_4_a_node_with_no_ties_has_undefined_measures_not_zero():
    holes = brokerage.holes(build([("a", "b"), ("b", "c")], nodes=["a", "b", "c", "z"]),
                            weighted=False)
    assert holes["z"] == {"constraint": None, "effective_size": None}
    assert holes["b"]["constraint"] is not None


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("weighted", [False, True])
def test_both_measures_match_networkx_on_random_graphs_with_isolates(directed, weighted):
    for seed in range(8):
        rnd = random.Random(100 + seed)
        n = rnd.choice([12, 40, 90])
        pairs = random_pairs(n, rnd.choice([n, 2 * n, 4 * n]), seed=200 + seed, directed=directed)
        weights = [rnd.choice([0.0, 0.5, 1.0, 2.0, 7.0]) for _ in pairs]
        nodes =[f"n{i}" for i in range(n)] + ["alone", "apart"]
        g = build(pairs, nodes=nodes, directed=directed, weights=weights)
        weight = "weight" if weighted else None
        constraint = nx.constraint(g, weight=weight)
        size = burt_effective_size(g, weight)
        holes = brokerage.holes(g, weighted=weighted)
        assert list(holes) == list(g)
        for node in g:
            for name, expected in (("constraint", constraint[node]),
                                   ("effective_size", size[node])):
                if math.isnan(expected):
                    assert holes[node][name] is None, (seed, node, name)
                else:
                    assert holes[node][name] == pytest.approx(expected, abs=1e-9), (seed, node)
        assert holes["alone"] == {"constraint": None, "effective_size": None}


#: Where each measure is computed, for a test that must see it not called.
COMPUTED_BY = {"constraint": (nx, "constraint"), "effective_size": (brokerage, "_effective_size")}


@pytest.mark.parametrize("measure, other", [("constraint", "effective_size"),
                                            ("effective_size", "constraint")])
def test_one_measure_asked_for_is_the_same_value_and_the_other_is_not_computed(
        monkeypatch, measure, other):
    g = build(random_pairs(40, 120, seed=6), nodes=[f"n{i}" for i in range(41)])
    both = brokerage.holes(g, weighted=True)

    def not_wanted(*args, **kwargs):
        raise AssertionError(f"{other} was computed")

    monkeypatch.setattr(*COMPUTED_BY[other], not_wanted)
    with pytest.raises(AssertionError, match=f"{other} was computed"):
        brokerage.holes(g, weighted=True)
    one = brokerage.holes(g, weighted=True, measures=(measure,))
    assert one == {n: {measure: row[measure]} for n, row in both.items()}
    assert one["n40"] == {measure: None}


def test_r1_5_lowest_constraint_comes_first_up_to_top():
    pairs = random_pairs(40, 100, seed=5)
    holes = brokerage.holes(build(pairs, nodes=[f"n{i}" for i in range(41)]), weighted=False)
    listed = brokerage.lowest_constraint(holes, top=5)
    assert len(listed) == 5
    values = [row["constraint"] for row in listed]
    assert values == sorted(values)
    defined = sorted(v["constraint"] for v in holes.values() if v["constraint"] is not None)
    assert values == defined[:5]
    assert all(row["id"] != "n40" for row in brokerage.lowest_constraint(holes, top=100))
    assert brokerage.TOP == 10
    assert set(listed[0]) == {"id", "constraint", "effective_size"}


# ─── R2: brokerage roles ──────────────────────────────────────────────────────

HAND = [("a1", "a2"), ("a2", "a3"), ("a1", "b1"), ("b1", "a3"), ("a2", "b2"), ("b2", "c1"),
        ("c1", "b1"), ("c1", "a2")]
HAND_GROUPS = {"a1": "A", "a2": "A", "a3": "A", "b1": "B", "b2": "B", "c1": "C"}


def zero(roles):
    return dict.fromkeys(roles, 0)


def brute_force(g, groups):
    """Every ordered triple (a, v, c) of distinct nodes with a -> v -> c and no a -> c."""
    directed = g.is_directed()
    roles = brokerage.ROLES_DIRECTED if directed else brokerage.ROLES_UNDIRECTED
    counts = {n: zero(roles) for n in g if groups.get(n) not in (None, "")}
    for v in g:
        for a in g:
            for c in g:
                if len({a, v, c}) < 3 or not (g.has_edge(a, v) and g.has_edge(v, c)):
                    continue
                if g.has_edge(a, c) or (not directed and a > c):
                    continue
                ga, gv, gc = groups.get(a), groups.get(v), groups.get(c)
                if "" in (ga, gv, gc) or None in (ga, gv, gc):
                    continue
                if ga == gv == gc:
                    role = "coordinator"
                elif ga == gc:
                    role = "itinerant"
                elif ga == gv:
                    role = "representative" if directed else "representative_or_gatekeeper"
                elif gv == gc:
                    role = "gatekeeper" if directed else "representative_or_gatekeeper"
                else:
                    role = "liaison"
                counts[v][role] += 1
    for row in counts.values():
        row["total"] = sum(row.values())
    return counts


def test_r2_1_hand_counted_roles_on_three_groups():
    out = brokerage.roles(build(HAND, directed=True), HAND_GROUPS)
    assert out["roles"] == list(brokerage.ROLES_DIRECTED)
    assert out["counts"]["a2"] == {"coordinator": 1, "itinerant": 0, "representative": 1,
                                   "gatekeeper": 1, "liaison": 1, "total": 4}
    assert out["counts"]["b1"] == {**zero(brokerage.ROLES_DIRECTED), "itinerant": 1,
                                   "liaison": 1, "total": 2}
    assert out["counts"]["b2"] == {**zero(brokerage.ROLES_DIRECTED), "liaison": 1, "total": 1}
    assert out["counts"]["c1"] == {**zero(brokerage.ROLES_DIRECTED), "itinerant": 1,
                                   "liaison": 1, "total": 2}
    assert out["counts"]["a1"]["total"] == 0 and out["counts"]["a3"]["total"] == 0
    assert out["left_out"] == 0


def test_r2_2_a_closed_path_and_a_path_back_to_its_start_are_not_counted():
    closed = brokerage.roles(build([("a", "b"), ("b", "c"), ("a", "c")], directed=True),
                             dict.fromkeys("abc", "X"))
    assert closed["counts"]["b"]["total"] == 0
    back = brokerage.roles(build([("a", "b"), ("b", "a")], directed=True), {"a": "X", "b": "X"})
    assert back["counts"]["a"]["total"] == 0 and back["counts"]["b"]["total"] == 0


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("seed", [6, 7, 8])
def test_r2_2_counts_equal_a_brute_force_over_every_triple(directed, seed):
    rnd = random.Random(seed)
    g = build(random_pairs(25, 70, seed=seed, directed=directed), directed=directed,
              nodes=[f"n{i}" for i in range(25)])
    groups = {n: rnd.choice(["P", "Q", "R", ""]) for n in g}
    assert brokerage.roles(g, groups)["counts"] == brute_force(g, groups)


def test_r2_3_undirected_counts_each_pair_once_and_merges_two_roles():
    out = brokerage.roles(build([("x", "y"), ("y", "z")]), {"x": "X", "y": "X", "z": "Y"})
    assert out["roles"] == list(brokerage.ROLES_UNDIRECTED)
    assert out["counts"]["y"] == {"coordinator": 0, "itinerant": 0,
                                  "representative_or_gatekeeper": 1, "liaison": 0, "total": 1}


def test_r2_4_paths_through_a_node_with_no_group_are_left_out_and_counted():
    groups = {**HAND_GROUPS, "b2": None}
    out = brokerage.roles(build(HAND, directed=True), groups)
    # Through b2: a2 -> b2 -> c1. Ending at b2: a1 -> a2 -> b2, c1 -> a2 -> b2.
    # Starting at b2: b2 -> c1 -> b1, b2 -> c1 -> a2.
    assert out["left_out"] == 5
    assert "b2" not in out["counts"]
    assert out["counts"]["a2"]["total"] == 2


def test_r2_4_a_column_no_node_holds_is_refused():
    with pytest.raises(brokerage.BrokerageError) as refused:
        brokerage.roles(build(HAND, directed=True), {})
    assert str(refused.value) == ("No node has a value in the column. Check the column name with "
                                  "gephi_get_columns.")


def test_r2_5_the_top_nodes_per_role_come_highest_first():
    out = brokerage.roles(build(HAND, directed=True), HAND_GROUPS)
    top = brokerage.top_per_role(out["counts"], out["roles"], top=2)
    assert list(top) == [*brokerage.ROLES_DIRECTED, "total"]
    assert top["liaison"] == [{"id": "a2", "count": 1}, {"id": "b1", "count": 1}]
    assert top["total"] == [{"id": "a2", "count": 4}, {"id": "b1", "count": 2}]
    assert top["coordinator"] == [{"id": "a2", "count": 1}]


def test_r2_6_2000_nodes_and_10000_edges_are_counted_within_30_seconds():
    import time

    g = build(random_pairs(2000, 10_000, seed=9, directed=True), directed=True)
    rnd = random.Random(10)
    groups = {n: rnd.choice("ABCDE") for n in g}
    start = time.perf_counter()
    brokerage.holes(g, weighted=False)
    brokerage.roles(g, groups)
    elapsed = time.perf_counter() - start
    assert elapsed < 30, f"took {elapsed:.1f} s"


# ─── Gaps mutation testing found ──────────────────────────────────────────────

def test_a_tie_with_no_weight_counts_as_weight_one():
    raw = [{"source": "a", "target": "b"}, {"source": "b", "target": "c", "weight": None},
           {"source": "a", "target": "c", "weight": 1.0}, {"source": "c", "target": "d"}]
    g, _ = brokerage.build_graph(["a", "b", "c", "d"], raw, False)
    assert [g[s][t]["weight"] for s, t in [("a", "b"), ("b", "c"), ("c", "d")]] == [1.0] * 3
    ones = build([("a", "b"), ("b", "c"), ("a", "c"), ("c", "d")])
    assert brokerage.holes(g, weighted=True) == brokerage.holes(ones, weighted=True)


def test_every_self_loop_and_every_repeat_is_counted():
    raw = edges([("a", "a"), ("b", "b"), ("a", "b"), ("a", "b"), ("b", "a")])
    _, set_aside = brokerage.build_graph(["a", "b"], raw, False)
    assert set_aside == {"self_loops": 2, "repeated_ties": 2}


def test_top_per_role_orders_by_count_then_id_whatever_the_order_given():
    counts = {"z": {"liaison": 1, "total": 1}, "m": {"liaison": 3, "total": 3},
              "b": {"liaison": 1, "total": 1}, "q": {"liaison": 0, "total": 0}}
    top = brokerage.top_per_role(counts, ["liaison"], top=10)
    assert top["liaison"] == [{"id": "m", "count": 3}, {"id": "b", "count": 1},
                              {"id": "z", "count": 1}]
    assert brokerage.top_per_role(counts, ["liaison"], top=2)["total"] == [
        {"id": "m", "count": 3}, {"id": "b", "count": 1}]


def test_r2_1_representative_and_gatekeeper_are_told_apart():
    # a -> v -> c with groups (A, A, B): v carries its own group's tie out.
    out = brokerage.roles(build([("a", "v"), ("v", "c")], directed=True),
                          {"a": "A", "v": "A", "c": "B"})
    assert out["counts"]["v"]["representative"] == 1 and out["counts"]["v"]["gatekeeper"] == 0
    # (B, A, A): v lets a tie into its own group.
    out = brokerage.roles(build([("a", "v"), ("v", "c")], directed=True),
                          {"a": "B", "v": "A", "c": "A"})
    assert out["counts"]["v"]["gatekeeper"] == 1 and out["counts"]["v"]["representative"] == 0


def test_r2_4_undirected_paths_with_no_group_are_left_out_once_per_pair():
    # Star around v: pairs {a, b}, {a, c}, {b, c}; c has no group, so two pairs are left out.
    out = brokerage.roles(build([("v", "a"), ("v", "b"), ("v", "c")]),
                          {"v": "X", "a": "X", "b": "Y", "c": None})
    assert out["left_out"] == 2
    assert out["counts"]["v"]["total"] == 1


# ── Gaps mutation testing found ───────────────────────────────────────────

@pytest.mark.parametrize("directed", [False, True])
def test_a_node_tied_only_to_itself_has_no_effective_size_as_in_networkx(directed):
    """holes() takes any networkx graph, and one built elsewhere can hold a self-loop. A node
    whose only tie is to itself has no contacts, so the measure is undefined, never a number."""
    g = nx.DiGraph() if directed else nx.Graph()
    g.add_edge("a", "b", weight=1.0)
    g.add_edge("b", "c", weight=2.0)
    g.add_edge("loop", "loop", weight=3.0)

    found = brokerage.holes(g, weighted=True, measures=("effective_size",))

    assert found["loop"] == {"effective_size": None}
    assert math.isnan(nx.effective_size(g, nodes=["loop"], weight="weight")["loop"])
    assert found["b"]["effective_size"] == pytest.approx(
        nx.effective_size(g, nodes=["b"], weight="weight")["b"])


def test_a_node_with_no_ties_is_measured_without_a_numeric_warning():
    """Dividing by a tieless node's zero total must not leak a divide-by-zero warning into the
    server's log on every graph that has an isolate."""
    import warnings

    g = build([("a", "b"), ("b", "c")], nodes=["a", "b", "c", "alone"])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        found = brokerage.holes(g, weighted=True, measures=("effective_size",))
    assert found["alone"] == {"effective_size": None}
    assert found["b"] == {"effective_size": 2.0}
