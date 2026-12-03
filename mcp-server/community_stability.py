"""Consensus analysis over repeated community detection.

Gephi runs community detection once and reports a partition as though it were the answer. It is
one draw. The same graph run again can give a different partition (gephi#2002), and the result
changes with the order the tables were imported (gephi#2888) and even after a layout has run
(gephi#2735), which should not touch a partition at all.

gephi#2968 asked Gephi for exactly this analysis and was closed as not planned, so nothing in this
ecosystem can currently answer the first question anyone should ask of a community result: are
these groups real, or are they an artefact of one run?

The measure used here is co-assignment. Across N runs, every pair of nodes has a rate at which the
two landed in the same community. A node's stability is the chance that a node grouped with it in
one run is grouped with it in a different run. For each node j, with m runs containing both and t
of them grouping them, that is t(t-1) / (m(m-1)) of the ordered pairs of distinct runs, weighed
against t/m, the share of runs grouping them at all. 1.0 means its community-mates never change;
0.5 means half of them change from run to run. Nodes it is never grouped with do not count. On a
large graph almost every other node is such a stranger, and scoring those pairs as "decisive" made
every node look stable.

Only distinct runs are compared. The plain co-assignment form, sum(p^2) / sum(p), also compares
each run with itself, which always agrees, so it overstates stability by up to 1/runs: with two
runs whose groups share nothing it reported 0.5 instead of 0. A pair seen together in fewer than
two runs offers no pair of runs to compare and does not count towards stability.

Two partitions are derived. Stable cores keep the pairs grouped together in at least 90% of runs:
the groups that genuinely hold. The consensus keeps the pairs that agreed more often than not,
which leaves a node that agrees with nobody standing on its own; on a large graph those pairs can
chain into one group that spans nodes rarely together, and the result says so when they do.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

Partition = dict[str, Any]

#: Pairs grouped together in at least this share of runs form a stable core.
STABLE_CORE = 0.9


def _canonical(partition: Partition) -> frozenset[frozenset[str]]:
    """A partition as its set of groups, so arbitrary community labels stop mattering.

    Gephi numbers communities differently between runs. {a,b}|{c,d} is the same partition whether
    the groups are called 1 and 2 or 7 and 3, and counting relabellings as different outcomes
    would report instability that is not there.
    """
    groups: dict[Any, set[str]] = {}
    for node, community in partition.items():
        groups.setdefault(community, set()).add(node)
    return frozenset(frozenset(g) for g in groups.values())


def _label_matrix(runs: list[Partition]) -> tuple[np.ndarray, list[str]]:
    """Runs as a (runs x nodes) array of community ids, -1 where a node is absent from a run.

    Labels are renumbered per run, so any hashable community label works.
    """
    nodes = sorted({n for run in runs for n in run})
    index = {n: i for i, n in enumerate(nodes)}
    labels = np.full((len(runs), len(nodes)), -1, dtype=np.int32)
    for r, run in enumerate(runs):
        ids: dict[Any, int] = {}
        for node, community in run.items():
            labels[r, index[node]] = ids.setdefault(community, len(ids))
    return labels, nodes


def _pair_rates(labels: np.ndarray, rows: slice) -> tuple[np.ndarray, np.ndarray]:
    """For a block of nodes against every node: runs containing both, and runs grouping them."""
    # One matrix product counts the shared runs; the counts are whole numbers far below the
    # 16 million a float32 holds exactly.
    present = (labels >= 0).astype(np.float32)
    shared = (present[:, rows].T @ present).astype(np.int32)
    # A node absent from a run is -1 there. Marked -2 in the block, it equals nothing in that
    # run, so the comparison alone leaves out every pair with an absent node.
    block = np.where(labels[:, rows] >= 0, labels[:, rows], -2)
    together = np.zeros_like(shared)
    for r in range(labels.shape[0]):
        together += block[r][:, None] == labels[r][None, :]
    return shared, together


def _components(n: int, pairs: list[tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    """Each node's connected component over the given pairs."""
    rows = np.concatenate([r for r, _ in pairs]) if pairs else np.zeros(0, int)
    cols = np.concatenate([c for _, c in pairs]) if pairs else np.zeros(0, int)
    graph = coo_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(n, n))
    return connected_components(graph, directed=False)[1]


def _forest(n: int, pairs: list[tuple[np.ndarray, np.ndarray]]) -> list[tuple[np.ndarray, np.ndarray]]:
    """The same groups as `pairs` in n pairs: each node joined to its group's first member.

    Pairs inside a community grow with the square of its size, so keeping every block's pairs
    ran a 112,000-node graph out of memory; folding each block in keeps memory at O(n).
    """
    component = _components(n, pairs)
    _, first = np.unique(component, return_index=True)
    return [(np.arange(n), first[component])]


def _per_node(kind_of: np.ndarray, pairs: list[tuple[np.ndarray, np.ndarray]]
              ) -> list[tuple[np.ndarray, np.ndarray]]:
    """Groups found over kinds of node, as pairs over the nodes themselves."""
    component = _components(int(kind_of.max()) + 1, pairs)[kind_of]
    _, first = np.unique(component, return_index=True)
    return [(np.arange(len(kind_of)), first[component])]


def _groups(nodes: list[str], pairs: list[tuple[np.ndarray, np.ndarray]]) -> list[list[str]]:
    """Connected groups over the given pairs, largest first; unpaired nodes stand alone."""
    component = _components(len(nodes), pairs)
    members: dict[int, list[str]] = {}
    for i, c in enumerate(component):
        members.setdefault(int(c), []).append(nodes[i])
    return sorted((sorted(g) for g in members.values()), key=lambda g: (-len(g), g[0]))


def consensus(runs: list[Partition]) -> dict[str, Any]:
    """Summarise how reproducible a set of community-detection runs was.

    Returns the number of genuinely distinct partitions seen, a stability score per node and
    pooled over all pairs, the least stable nodes, stable cores (pairs together in at least 90% of
    runs), and a consensus partition built from the pairs that agreed more often than not, with a
    warning when that consensus is a chain rather than a community.

    A single run returns `mean_stability: None` and a warning rather than a score. One draw
    carries no information about reproducibility, and reporting 1.0 there would assert exactly
    the thing the caller asked us to check.
    """
    runs = [r for r in (runs or []) if r]
    if not runs:
        return {"runs": 0, "distinct_partitions": 0, "node_stability": {},
                "mean_stability": None, "unstable_nodes": [], "consensus_groups": [],
                "warning": "No runs were recorded, so nothing can be said about stability."}

    distinct = len({_canonical(r) for r in runs})

    if len(runs) == 1:
        return {"runs": 1, "distinct_partitions": distinct, "node_stability": {},
                "mean_stability": None, "unstable_nodes": [],
                "consensus_groups": [sorted(g) for g in _canonical(runs[0])],
                "warning": ("Only one run was recorded. One draw says nothing about whether the "
                            "partition is reproducible; run it several times to find out.")}

    labels, nodes = _label_matrix(runs)
    n = len(nodes)
    # Nodes with the same column (same community in every run, absent from the same runs) are
    # interchangeable: every pair rate between two of them, or with any third node, is the same.
    # Scoring one per kind, weighted by how many there are, gives identical results; on a
    # follower graph, where most nodes are leaves that follow their one neighbour, it is far less
    # work than scoring every node against every other.
    kinds, first, kind_of, size = np.unique(labels, axis=1, return_index=True,
                                            return_inverse=True, return_counts=True)
    # Kinds are kept in the order their first node appears, not the sorted order np.unique
    # gives: sums then run in node order, so a graph where every node is its own kind adds the
    # same numbers in the same order as scoring node by node, to the last bit.
    order = np.argsort(first)
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    # Laid out run by run, as the label matrix was: each run is compared as one stretch of memory.
    kinds = np.ascontiguousarray(kinds[:, order])
    size, kind_of = size[order], rank[kind_of.reshape(-1)]
    k = kinds.shape[1]
    # Pairs are scored in blocks of rows so memory stays proportional to one block, not k x k.
    block = max(1, min(k, 4_000_000 // max(k, 1)))
    weight = size.astype(np.float64)
    kind_stability = np.ones(k)
    agreed: list[tuple[np.ndarray, np.ndarray]] = []
    held: list[tuple[np.ndarray, np.ndarray]] = []
    pooled_sq = pooled = 0.0
    for start in range(0, k, block):
        rows = slice(start, min(k, start + block))
        shared, together = _pair_rates(kinds, rows)
        own = np.arange(rows.start, rows.stop)
        diagonal = np.arange(len(own))
        rate = np.divide(together, shared, out=np.zeros(shared.shape), where=shared > 0)
        # Stability compares distinct runs only, so it needs a pair seen in at least two runs.
        comparable = shared > 1
        pairs_of_runs = shared.astype(np.float64) * (shared - 1)
        repeated = together.astype(np.float64) * (together - 1)
        sums = []
        for per_pair in (np.where(comparable, rate, 0.0),
                         np.divide(repeated, pairs_of_runs, out=np.zeros(shared.shape),
                                   where=comparable)):
            # Each pair of kinds stands for as many node pairs as the other kind has nodes, and
            # a kind with itself for one fewer: a node is not paired with itself.
            with_itself = per_pair[diagonal, own] * (weight[own] - 1)
            if k < n:
                per_pair *= weight
            per_pair[diagonal, own] = with_itself
            sums.append(per_pair.sum(axis=1))
        mass, mass_sq = sums
        pooled += float((mass * size[own]).sum())
        pooled_sq += float((mass_sq * size[own]).sum())
        # A node grouped with nobody, ever, has nothing that could change: it is stable.
        kind_stability[own] = np.divide(mass_sq, mass, out=np.ones(len(own)), where=mass > 0)
        r, c = np.nonzero(rate > 0.5)
        agreed = _forest(k, agreed + [(own[r], c)])
        r, c = np.nonzero(rate >= STABLE_CORE)
        held = _forest(k, held + [(own[r], c)])

    stability = {node: round(float(kind_stability[kind_of[i]]), 4) for i, node in enumerate(nodes)}
    agreed, held = _per_node(kind_of, agreed), _per_node(kind_of, held)
    groups = _groups(nodes, agreed)
    cores = _groups(nodes, held)
    in_core = sum(len(g) for g in cores if len(g) > 1)

    ranked = sorted(stability.items(), key=lambda kv: (kv[1], kv[0]))
    multi_cores = [g for g in cores if len(g) > 1]
    result = {
        "runs": len(runs),
        "distinct_partitions": distinct,
        "node_stability": stability,
        # Pooled over every pair: the chance that two nodes grouped together in one run are
        # grouped together in a different run.
        "mean_stability": round(pooled_sq / pooled, 4) if pooled else 1.0,
        "unstable_nodes": [{"node": n, "stability": s} for n, s in ranked[:10]],
        "consensus_groups": groups,
        "stable_core_groups": multi_cores,
        "stable_cores": {"threshold": STABLE_CORE, "cores": len(multi_cores),
                         "share_of_nodes": round(in_core / n, 4) if n else 0.0,
                         "largest": [len(g) for g in multi_cores[:10]]},
    }
    largest = len(groups[0]) if groups else 0
    largest_core = len(multi_cores[0]) if multi_cores else 1
    if largest > n / 2 and largest > 2 * largest_core:
        result["consensus_warning"] = (
            f"One consensus group holds {largest} of {n} nodes. Pairs that agreed more often than "
            f"not chain together into it, so it is not one community; the largest group that "
            f"held in {STABLE_CORE:.0%} of runs has {largest_core} nodes. The communities are loose.")
    return result
