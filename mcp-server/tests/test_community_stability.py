"""Consensus analysis over repeated community detection.

gephi#2968 asked Gephi for this and was closed as not planned. Gephi runs community detection once
and reports a partition as though it were the answer. Run it again and you may get a different one
(gephi#2002), and it changes with import order (gephi#2888) and even after a layout (gephi#2735).

So the question "are these communities real?" is currently unanswerable in this ecosystem. These
tests pin the maths that answers it.

The stability of a node is the average decisiveness of its co-membership relations across runs:
for every other node, how far that pair's co-assignment rate sits from a coin flip. 1.0 means every
relation came out the same way every time. 0.5 means maximally undecided.
"""

import pytest

from community_stability import consensus

TWO_CLEAN_COMMUNITIES = {"a": 1, "b": 1, "c": 2, "d": 2}


def test_identical_runs_are_perfectly_stable():
    result = consensus([TWO_CLEAN_COMMUNITIES] * 5)

    assert result["mean_stability"] == pytest.approx(1.0)
    assert all(s == pytest.approx(1.0) for s in result["node_stability"].values())


def test_identical_runs_are_recognised_as_one_partition():
    result = consensus([TWO_CLEAN_COMMUNITIES] * 5)

    assert result["distinct_partitions"] == 1
    assert result["runs"] == 5


def test_relabelled_runs_are_the_same_partition():
    """Community labels are arbitrary. {a,b} vs {c,d} is one partition however it is numbered."""
    result = consensus([
        {"a": 1, "b": 1, "c": 2, "d": 2},
        {"a": 7, "b": 7, "c": 3, "d": 3},
        {"a": "x", "b": "x", "c": "y", "d": "y"},
    ])

    assert result["distinct_partitions"] == 1
    assert result["mean_stability"] == pytest.approx(1.0)


def test_a_node_that_bounces_between_communities_is_the_least_stable():
    """'x' lands with {a,b} half the time and with {c,d} the other half.

    Whenever it is grouped with 'a', only one of the three other runs groups them again, so its
    stability is 1/3 while the four settled nodes score higher.
    """
    runs = [
        {"a": 1, "b": 1, "x": 1, "c": 2, "d": 2},
        {"a": 1, "b": 1, "x": 2, "c": 2, "d": 2},
        {"a": 1, "b": 1, "x": 1, "c": 2, "d": 2},
        {"a": 1, "b": 1, "x": 2, "c": 2, "d": 2},
    ]

    result = consensus(runs)

    assert result["node_stability"]["x"] == pytest.approx(1 / 3, abs=1e-4)
    assert result["unstable_nodes"][0]["node"] == "x"
    for settled in ("a", "b", "c", "d"):
        assert result["node_stability"][settled] > result["node_stability"]["x"]


def test_the_settled_nodes_keep_their_exact_hand_computed_stability():
    """For 'a': with b in both runs, with x in one of the two, never with c or d.

    Stability is the chance that a node grouped with 'a' in one run is grouped with it in a
    different run: b always is (weight 1), x never is (weight 0.5) -> 1 / 1.5 = 0.6667. Comparing
    each run with itself as well gave 0.8333. Nodes it is never grouped with do not count; they
    would make every node look decisive.
    """
    runs = [
        {"a": 1, "b": 1, "x": 1, "c": 2, "d": 2},
        {"a": 1, "b": 1, "x": 2, "c": 2, "d": 2},
    ]

    result = consensus(runs)

    assert result["node_stability"]["a"] == pytest.approx(1 / 1.5, abs=1e-4)


def test_strangers_do_not_make_a_node_look_stable():
    """Every node's partner changes between the two runs, so no grouping is ever repeated. On a
    large graph almost every other node is a stranger it is never grouped with; counting those as
    'decisive' reported 0.97 here, and comparing each run with itself reported 0.5."""
    n = 200
    run1 = {i: i // 2 for i in range(n)}              # (0,1) (2,3) ...
    run2 = {i: (i + 1) // 2 for i in range(n)}        # (0) (1,2) (3,4) ...

    result = consensus([run1, run2])

    assert result["mean_stability"] == pytest.approx(0.0, abs=0.01)


def test_groups_that_hold_in_nearly_every_run_are_reported_as_stable_cores():
    runs = [
        {"a": 1, "b": 1, "x": 1, "c": 2, "d": 2},
        {"a": 1, "b": 1, "x": 2, "c": 2, "d": 2},
    ]

    result = consensus(runs)
    cores = {frozenset(g) for g in result["stable_core_groups"]}

    assert cores == {frozenset({"a", "b"}), frozenset({"c", "d"})}, "x belongs to no stable core"
    assert result["stable_cores"]["cores"] == 2
    assert result["stable_cores"]["share_of_nodes"] == pytest.approx(0.8)


def test_a_consensus_that_chains_most_nodes_together_is_flagged():
    """Pairs that agree more often than not can link into one group spanning nodes that are rarely
    together. The consensus then looks like one community when it is a chain of loose pairs."""
    pairs_a = {i: i // 2 for i in range(10)}               # (0,1) (2,3) ...
    pairs_b = {i: (i + 1) // 2 for i in range(10)}         # (0) (1,2) (3,4) ...
    together = {i: 0 for i in range(10)}

    result = consensus([pairs_a, pairs_b, together])

    assert len(result["consensus_groups"][0]) == 10
    assert "consensus_warning" in result


def test_one_community_that_really_is_one_community_is_not_flagged():
    result = consensus([{"a": 1, "b": 1, "c": 1}] * 3)

    assert "consensus_warning" not in result


def test_the_consensus_partition_keeps_pairs_that_agree_more_often_than_not():
    runs = [
        {"a": 1, "b": 1, "x": 1, "c": 2, "d": 2},
        {"a": 1, "b": 1, "x": 2, "c": 2, "d": 2},
    ]

    result = consensus(runs)
    groups = {frozenset(g) for g in result["consensus_groups"]}

    assert frozenset({"a", "b"}) in groups
    assert frozenset({"c", "d"}) in groups
    assert frozenset({"x"}) in groups, "a node that agrees with nobody stands alone"


def test_distinct_partitions_counts_genuinely_different_outcomes():
    runs = [
        {"a": 1, "b": 1, "c": 2, "d": 2},
        {"a": 1, "b": 1, "c": 2, "d": 2},
        {"a": 1, "b": 2, "c": 2, "d": 2},
    ]

    assert consensus(runs)["distinct_partitions"] == 2


def test_a_single_run_cannot_establish_stability():
    """One draw says nothing about reproducibility, and must not be reported as though it did."""
    result = consensus([TWO_CLEAN_COMMUNITIES])

    assert result["mean_stability"] is None
    assert "one run" in result["warning"].lower()


def test_no_runs_at_all_is_reported_rather_than_crashing():
    result = consensus([])

    assert result["runs"] == 0
    assert result["mean_stability"] is None


def test_a_node_missing_from_some_runs_is_scored_only_where_both_appeared():
    """Nodes can vanish between runs if the graph was filtered. Pairs are scored on shared runs."""
    runs = [
        {"a": 1, "b": 1, "c": 2},
        {"a": 1, "b": 1},
        {"a": 1, "b": 1, "c": 2},
    ]

    result = consensus(runs)

    assert result["node_stability"]["c"] == pytest.approx(1.0)


def test_everything_in_one_community_every_time_is_stable():
    result = consensus([{"a": 1, "b": 1, "c": 1}] * 3)

    assert result["mean_stability"] == pytest.approx(1.0)
    assert len(result["consensus_groups"]) == 1


def _reference(runs):
    """The pair-by-pair definition, written out directly. Slow, and only for small inputs."""
    from itertools import combinations
    nodes = sorted({n for r in runs for n in r})
    rates, comparable = {}, {}
    for a, b in combinations(nodes, 2):
        shared = [r for r in runs if a in r and b in r]
        if shared:
            rates[(a, b)] = sum(r[a] == r[b] for r in shared) / len(shared)
        if len(shared) > 1:
            # Every ordered pair of distinct shared runs (r, s): grouped in r, and again in s?
            ordered = [(r, s) for i, r in enumerate(shared) for j, s in enumerate(shared) if i != j]
            grouped = sum(r[a] == r[b] for r in shared) / len(shared)
            again = sum(r[a] == r[b] and s[a] == s[b] for r, s in ordered) / len(ordered)
            comparable[(a, b)] = (again, grouped)
    stability = {}
    for n in nodes:
        terms = [v for pair, v in comparable.items() if n in pair]
        weight = sum(g for _, g in terms)
        stability[n] = round(sum(a for a, _ in terms) / weight, 4) if weight else 1.0
    return stability, {pair for pair, p in rates.items() if p > 0.5}


@pytest.mark.parametrize("seed", range(25))
def test_scores_and_groups_match_the_pair_by_pair_definition(seed):
    """Random runs over a few nodes, some missing from some runs, some nodes in no shared run."""
    import random
    rng = random.Random(seed)
    nodes = [f"n{i}" for i in range(rng.randint(2, 12))]
    runs = []
    for _ in range(rng.randint(2, 6)):
        present = [n for n in nodes if rng.random() > 0.15] or nodes[:1]
        runs.append({n: rng.randint(0, 3) for n in present})

    result = consensus(runs)
    stability, agreed = _reference(runs)

    assert result["node_stability"] == pytest.approx(stability, abs=1e-4)
    for a, b in agreed:
        assert any(a in g and b in g for g in result["consensus_groups"])
    group_of = {n: i for i, g in enumerate(result["consensus_groups"]) for n in g}
    for g in result["consensus_groups"]:
        if len(g) > 1:
            # every member is linked to the rest through agreed pairs, never merged by accident
            linked = {g[0]}
            grew = True
            while grew:
                grew = False
                for a, b in agreed:
                    if (a in linked) != (b in linked) and group_of[a] == group_of[b]:
                        linked |= {a, b}
                        grew = True
            assert linked == set(g)


def test_a_network_of_three_thousand_nodes_finishes_quickly():
    """2,919 accounts over 20 runs never finished before, because every node rescanned every pair."""
    import random
    import time
    rng = random.Random(0)
    base = {f"n{i}": i % 30 for i in range(3000)}
    runs = [{n: (c if rng.random() > 0.1 else rng.randint(0, 29)) for n, c in base.items()}
            for _ in range(20)]

    started = time.monotonic()
    result = consensus(runs)

    assert time.monotonic() - started < 15
    assert result["runs"] == 20 and len(result["node_stability"]) == 3000


def test_no_runs_reports_nothing_rather_than_a_score():
    """With no runs there is no score: callers read these keys, so their names and emptiness matter."""
    result = consensus([])

    assert result["runs"] == 0 and result["distinct_partitions"] == 0
    assert result["node_stability"] == {} and result["unstable_nodes"] == []
    assert result["consensus_groups"] == [] and result["mean_stability"] is None
    assert result["warning"].startswith("No runs")


def test_one_run_returns_its_groups_but_no_score():
    """One draw says nothing about reproducibility: no score, its own groups, and a warning."""
    result = consensus([{"a": 1, "b": 1, "c": 2}])

    assert result["runs"] == 1 and result["distinct_partitions"] == 1
    assert result["node_stability"] == {} and result["unstable_nodes"] == []
    assert result["mean_stability"] is None
    assert sorted(result["consensus_groups"]) == [["a", "b"], ["c"]]
    assert result["warning"].startswith("Only one run")


def test_mean_stability_pools_every_block_of_a_large_graph():
    """Graphs over about 2,000 nodes are scored in blocks of rows; the pooled mean must add up all
    of them. 2,100 nodes in pairs (0,1)(2,3)... in two runs and shifted pairs (1,2)(3,4)... in a
    third. Each of the E = 1,050 first pairs is together in 2 of 3 runs: again 2*1/(3*2) = 1/3,
    weight 2/3. Each of the O = 1,049 shifted pairs is together in 1 of 3: again 0, weight 1/3.
    Mean = E/3 / (2E/3 + O/3) = E / (2E + O) = 1050 / 3149 = 0.33344, which rounds to 0.3334."""
    n = 2100
    paired = {i: i // 2 for i in range(n)}
    shifted = {i: (i + 1) // 2 for i in range(n)}

    result = consensus([paired, paired, shifted])

    assert result["mean_stability"] == round(1050 / 3149, 4)


def test_a_pair_together_in_exactly_nine_runs_of_ten_is_a_stable_core():
    """The stable-core threshold is "at least 90% of runs", so exactly 9 of 10 counts."""
    together = {"a": 1, "b": 1, "c": 2, "d": 3}
    apart = {"a": 1, "b": 2, "c": 3, "d": 4}

    result = consensus([together] * 9 + [apart])

    assert {frozenset(g) for g in result["stable_core_groups"]} == {frozenset({"a", "b"})}


def test_nodes_never_grouped_with_anyone_are_fully_stable_overall():
    """No pair is ever together, so nothing could change between runs: mean stability is 1.0."""
    alone = {"a": 1, "b": 2, "c": 3}

    result = consensus([alone] * 3)

    assert result["mean_stability"] == pytest.approx(1.0)
    assert result["stable_core_groups"] == []


def _peak_bytes(n: int) -> int:
    import tracemalloc

    # Each run splits the nodes in two halves by one bit of their number, so every community
    # holds half the graph and no two nodes share a pattern: none can be scored as one.
    runs = [{i: (i >> bit) & 1 for i in range(n)} for bit in range(12)]
    tracemalloc.start()
    try:
        result = consensus(runs)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
        assert len(result["node_stability"]) == n


def test_memory_does_not_grow_with_the_square_of_a_community():
    """Pairs are scored in fixed-size blocks; keeping every agreed pair from every block made
    memory grow with the square of a community's size, and a 112,000-node follower graph with
    communities of tens of thousands ran the server out of memory. Doubling the community must
    not come close to quadrupling the peak."""
    small, large = _peak_bytes(2000), _peak_bytes(4000)

    assert large < 1.5 * small, f"peak {small / 1e6:.0f} MB -> {large / 1e6:.0f} MB"


@pytest.mark.parametrize("seed", range(10))
def test_pair_counts_match_a_count_made_one_pair_at_a_time(seed):
    """For a block of rows against every node: the runs holding both nodes, and the runs grouping
    them. Nodes missing from a run are -1 there, and two missing nodes are not "together"."""
    import random

    import numpy as np

    from community_stability import _label_matrix, _pair_rates
    rng = random.Random(seed)
    nodes = [f"n{i}" for i in range(rng.randint(3, 14))]
    runs = [{n: rng.randint(0, 2) for n in nodes if rng.random() > 0.25} or {nodes[0]: 0}
            for _ in range(rng.randint(2, 7))]
    labels, order = _label_matrix(runs)
    start = rng.randrange(len(order))
    rows = slice(start, rng.randint(start + 1, len(order)))

    shared, together = _pair_rates(labels, rows)

    for i, a in enumerate(order[rows]):
        for j, b in enumerate(order):
            both = [r for r in runs if a in r and b in r]
            assert shared[i, j] == len(both)
            assert together[i, j] == sum(r[a] == r[b] for r in both)
    assert shared.dtype == together.dtype == np.int32


def test_a_large_graph_with_nodes_missing_from_runs_keeps_its_exact_result():
    """2,100 nodes are scored in two blocks of rows, and here each run lacks about 8% of them.
    The values are the ones this input has always given, so a change to how pairs are counted
    cannot move a score, a group or a core."""
    import random
    rng = random.Random(42)
    base = {f"n{i:04d}": i % 23 for i in range(2100)}
    runs = [{n: (c if rng.random() > 0.15 else rng.randint(0, 22)) for n, c in base.items()
             if rng.random() > 0.08} for _ in range(6)]

    result = consensus(runs)

    assert (result["runs"], result["distinct_partitions"], result["mean_stability"]) == (6, 6, 0.5388)
    assert result["unstable_nodes"][:3] == [{"node": "n0950", "stability": 0.0},
                                            {"node": "n0257", "stability": 0.0078},
                                            {"node": "n2094", "stability": 0.012}]
    assert [result["node_stability"][k] for k in ("n0000", "n0001", "n1050", "n2099")] == [
        0.2285, 0.4737, 0.71, 0.2745]
    assert len(result["node_stability"]) == 2100
    assert round(sum(result["node_stability"].values()), 4) == 1131.5867
    assert result["stable_cores"] == {"threshold": 0.9, "cores": 16, "share_of_nodes": 0.8614,
                                      "largest": [476, 162, 160, 153, 84, 83, 81, 78, 78, 78]}
    assert result["stable_core_groups"][0][:5] == ["n0001", "n0006", "n0007", "n0013", "n0023"]
    assert [len(g) for g in result["consensus_groups"]] == [2098, 1, 1]
    assert result["consensus_groups"][1:] == [["n0257"], ["n1024"]]
    assert result["consensus_warning"].startswith("One consensus group holds 2098 of 2100 nodes.")


def _naive(runs):
    """Stability and groups straight from the definitions, pair by pair."""
    import itertools

    nodes = sorted({n for r in runs for n in r})
    mass = dict.fromkeys(nodes, 0.0)
    mass_sq = dict.fromkeys(nodes, 0.0)
    agreed, held = [], []
    for a, b in itertools.combinations(nodes, 2):
        both = [r for r in runs if a in r and b in r]
        m, t = len(both), sum(r[a] == r[b] for r in both)
        if m and t / m > 0.5:
            agreed.append((a, b))
        if m and t / m >= 0.9:
            held.append((a, b))
        if m > 1:
            for x in (a, b):
                mass[x] += t / m
                mass_sq[x] += t * (t - 1) / (m * (m - 1))
    stability = {x: round(mass_sq[x] / mass[x], 4) if mass[x] else 1.0 for x in nodes}
    pooled = sum(mass.values())
    mean = round(sum(mass_sq.values()) / pooled, 4) if pooled else 1.0

    def groups(pairs):
        parent = {x: x for x in nodes}

        def find(x):
            while parent[x] != x:
                x = parent[x]
            return x
        for a, b in pairs:
            parent[find(a)] = find(b)
        out = {}
        for x in nodes:
            out.setdefault(find(x), []).append(x)
        return sorted((sorted(g) for g in out.values()), key=lambda g: (-len(g), g[0]))
    return stability, mean, groups(agreed), [g for g in groups(held) if len(g) > 1]


@pytest.mark.parametrize("seed", range(40))
def test_results_match_the_pairwise_definition(seed):
    """Random runs over few communities, with some nodes missing from some runs."""
    import random

    rng = random.Random(seed)
    nodes = [f"n{i}" for i in range(rng.randint(2, 30))]
    runs = [{n: rng.randint(0, 3) for n in nodes if rng.random() > 0.15}
            for _ in range(rng.randint(2, 6))]
    stability, mean, groups, cores = _naive([r for r in runs if r])

    result = consensus(runs)

    # Sums taken in another order can round a tie such as 0.21875 the other way.
    assert result["node_stability"] == pytest.approx(stability, abs=1e-4)
    assert result["mean_stability"] == pytest.approx(mean, abs=1e-4)
    assert result["consensus_groups"] == groups
    assert result["stable_core_groups"] == cores


def test_nodes_that_always_move_together_are_scored_once(monkeypatch):
    """A follower graph is mostly leaves that go wherever their one neighbour goes. Scoring every
    node against every other took over an hour for 20 runs on 112,000 nodes; nodes that share a
    community in every run are interchangeable and need scoring only once."""
    import community_stability

    widths = []
    real = community_stability._pair_rates

    def spy(labels, rows):
        widths.append(labels.shape[1])
        return real(labels, rows)

    monkeypatch.setattr(community_stability, "_pair_rates", spy)
    runs = [{i: (i % 4 + r * (i % 8 == 0)) % 4 for i in range(20_000)} for r in range(3)]

    result = consensus(runs)

    assert max(widths) <= 8, f"scored {max(widths)} columns for 8 kinds of node"
    assert len(result["node_stability"]) == 20_000
