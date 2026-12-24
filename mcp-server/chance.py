"""Is a network pattern more than chance would produce?

Two comparisons, both from a graph read once from Gephi:

- Group mixing. The E-I index, (external − internal) / (external + internal) ties, and the
  assortativity coefficient say how far ties stay inside groups. A large group has mostly internal
  ties even when ties form at random, so each whole-graph value is compared with the same value
  after shuffling the group labels across the nodes, keeping every tie and every group's size.
- Structure. Average clustering and Louvain modularity are compared with graphs rewired so that
  every node keeps its degree, because a graph with a few hubs shows clustering and communities
  whatever made its ties.
- Two-mode structure. The same two measures of a projection (people tied by the events they
  shared), compared with projections of shuffled memberships. Everyone at one event is tied to
  everyone else there, so a projection is clustered before anyone has chosen anyone, and
  rewiring its ties would call that a finding (Newman, Strogatz and Watts 2001). When a rule
  decides who could belong to what, the shuffles can obey it, and the result is given both ways.

Each comparison gives the observed value, the mean and the middle 95% of the chance values, and
the share of chance values at least as extreme, (k + 1) / (n + 1), which is never 0.
"""

from __future__ import annotations

import math
import random
import re
import secrets
from collections.abc import Callable, Iterable, Iterator
from itertools import combinations
from typing import Any

import networkx as nx
import numpy as np
from scipy import sparse

#: Label shuffles for a mixing comparison, and the range a caller may ask for.
PERMUTATIONS = 1000
PERMUTATIONS_RANGE = (100, 10_000)

#: Degree-preserving rewirings for a structure comparison, and the range a caller may ask for.
REWIRINGS = 100
REWIRINGS_RANGE = (20, 1000)

#: Swaps before the first rewired graph, and between one and the next, per edge of the graph.
BURN_IN_PER_EDGE = 10
BETWEEN_PER_EDGE = 1

#: Under a rule: memberships moved, on average, before the first shuffle and between one and the
#: next, per membership; and the fewest walks each may take, for small tables.
RULE_BURN_IN = 20
RULE_BETWEEN = 2
RULE_LEAST_WALKS = (200, 20)

#: Shuffled labels held in memory at once, as label-cells; keeps a big graph's run small.
_BATCH_CELLS = 20_000_000


class ChanceError(ValueError):
    """A comparison that cannot be made as asked; the message says why."""


def simple_graph(node_ids: list[str], edges: list[dict[str, Any]], directed: bool
                 ) -> tuple[nx.Graph, dict[str, int]]:
    """A simple graph from a node and edge listing, with self-loops and repeated ties set aside.

    Both comparisons count a tie once. A directed tie each way is two ties, not a repeat.
    """
    g: nx.Graph = nx.DiGraph() if directed else nx.Graph()
    g.add_nodes_from(str(n) for n in node_ids)
    loops = repeats = 0
    for e in edges:
        s, t = str(e["source"]), str(e["target"])
        if s == t:
            loops += 1
        elif g.has_edge(s, t):
            repeats += 1
        else:
            g.add_edge(s, t)
    return g, {"self_loops": loops, "repeated_ties": repeats}


def check_range(name: str, value: int, bounds: tuple[int, int]) -> None:
    """Refuse a count outside its range, naming the range."""
    low, high = bounds
    if not low <= value <= high:
        raise ChanceError(f"{name} must be between {low} and {high:,}.")


def draw_seed(seed: int | None) -> int:
    """The seed to use: the one given, or a fresh one that the result reports."""
    return int(seed) if seed is not None else secrets.randbelow(2**31)


def entry(observed: float | None, samples: np.ndarray, *, two_sided: bool) -> dict[str, Any]:
    """Observed against chance: mean, middle 95%, and the share at least as extreme.

    Two-sided: chance values at least as far from their mean as the observed value. One-sided:
    chance values at least as large. Values within floating-point rounding count as equal.
    """
    finite = samples[np.isfinite(samples)]
    if observed is None or not np.isfinite(observed) or finite.size == 0:
        return {"observed": None, "mean": None, "low": None, "high": None, "share": None,
                "compared": 0}
    mean = float(finite.mean())
    tol = 1e-12 * max(1.0, abs(observed))
    if two_sided:
        k = int(np.count_nonzero(np.abs(finite - mean) >= abs(observed - mean) - tol))
    else:
        k = int(np.count_nonzero(finite >= observed - tol))
    return {"observed": float(observed), "mean": mean,
            "low": float(np.percentile(finite, 2.5)), "high": float(np.percentile(finite, 97.5)),
            "share": (k + 1) / (finite.size + 1), "compared": int(finite.size)}


# ─── Group mixing ─────────────────────────────────────────────────────────────

def shuffled_labels(codes: list[int] | np.ndarray, permutations: int, seed: int) -> np.ndarray:
    """Every shuffle at once, one row each: for tests and small graphs."""
    codes = np.asarray(codes)
    return np.concatenate(list(_shuffles(codes, permutations, np.random.default_rng(seed),
                                         batch=permutations)))


def _shuffles(codes: np.ndarray, permutations: int, rng: np.random.Generator, *, batch: int
              ) -> Iterator[np.ndarray]:
    done = 0
    while done < permutations:
        size = min(batch, permutations - done)
        yield rng.permuted(np.tile(codes, (size, 1)), axis=1)
        done += size


def _internal(labels: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Ties whose two ends carry the same label, per row of labels. Reading every tie's two
    labels is most of a categorical comparison's time, so it is done once for both measures."""
    return np.count_nonzero(labels[:, u] == labels[:, v], axis=1)


def _ei(internal: np.ndarray, ties: int) -> np.ndarray:
    """E-I index from each row's count of internal ties."""
    return (ties - 2 * internal) / ties


def _categorical_r(labels: np.ndarray, internal: np.ndarray, ties: int, out_deg: np.ndarray,
                   in_deg: np.ndarray, groups: int) -> np.ndarray:
    """Newman's categorical assortativity per row of labels, from each row's count of internal
    ties among `ties`.

    Undirected ties count in both directions, as networkx counts them; out_deg and in_deg are
    then both the degree. The share of ties that are internal is the same counted either way.
    """
    ends = out_deg.sum()
    same = internal / ties
    out = np.empty(labels.shape[0])
    for i, row in enumerate(labels):
        a = np.bincount(row, weights=out_deg, minlength=groups) / ends
        b = np.bincount(row, weights=in_deg, minlength=groups) / ends
        ab = float(a @ b)
        out[i] = (same[i] - ab) / (1 - ab) if ab < 1 else np.nan
    return out


def _numeric_r(values: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Pearson correlation of the values at the two ends of each tie, per row of values.

    The sums over ties are taken over nodes: a node's value enters a mean or a variance once per
    tie it starts (or ends), and the products across each tie come from one sparse matrix
    product for all the rows, in place of a copy of every row as long as the list of ties.
    """
    nodes = values.shape[1]
    starts = np.bincount(x, minlength=nodes).astype(float)
    ends = np.bincount(y, minlength=nodes).astype(float)
    a = values - (values @ starts / x.size)[:, None]
    b = values - (values @ ends / x.size)[:, None]
    ties = sparse.csr_array((np.ones(x.size), (x, y)), shape=(nodes, nodes))
    cross = np.einsum("ij,ji->i", a, ties @ b.T)
    denom = np.sqrt(((a * a) @ starts) * ((b * b) @ ends))
    # A row whose values do not vary at either end has no correlation: NaN, not a division by 0.
    return np.divide(cross, denom, out=np.full(len(denom), np.nan), where=denom > 0)


def _valued(g: nx.Graph, values: dict[str, Any], numeric: bool) -> dict[str, Any]:
    present = {n: values[n] for n in g if values.get(n) is not None and str(values[n]).strip()}
    if not present:
        raise ChanceError("No node has a value in the column. Check the column name with "
                          "gephi_get_columns.")
    if not numeric:
        return {n: str(v) for n, v in present.items()}
    numbers = {}
    for n, v in present.items():
        try:
            number = float(v)
        except (TypeError, ValueError):
            raise ChanceError(f"The column holds values that are not numbers (e.g. {v!r}); "
                              "measure it as categories (numeric=false).") from None
        # NaN or infinity is no value: one such cell would make every correlation undefined.
        if math.isfinite(number):
            numbers[n] = number
    if not numbers:
        raise ChanceError("No node has a value in the column. Check the column name with "
                          "gephi_get_columns.")
    return numbers


def mixing(g: nx.Graph, values: dict[str, Any], *, numeric: bool, permutations: int,
           seed: int | None) -> dict[str, Any]:
    """How far ties stay inside groups, against the same graph with its group labels shuffled."""
    check_range("permutations", permutations, PERMUTATIONS_RANGE)
    seed = draw_seed(seed)
    valued = _valued(g, values, numeric)
    if len(set(valued.values())) < 2:
        raise ChanceError(
            "The column has one distinct number among the measured nodes, so assortativity is "
            "undefined." if numeric else
            "The column has one group among the measured nodes, so mixing between groups is "
            "undefined.")
    # The graph's own node and tie order, read once, so a seed shuffles the same way every run.
    order = [n for n in g if n in valued]
    index = {n: i for i, n in enumerate(order)}
    pairs = [(index[s], index[t]) for s, t in g.edges() if s in index and t in index]
    if not pairs:
        raise ChanceError("No tie joins two nodes that have a value in the column.")
    u, v = np.array(pairs).T
    directed = g.is_directed()
    # Undirected ties are counted in both directions, as networkx counts them for assortativity.
    x, y = (u, v) if directed else (np.concatenate([u, v]), np.concatenate([v, u]))
    rng = np.random.default_rng(seed)
    batch = max(1, _BATCH_CELLS // max(len(order), x.size))
    result: dict[str, Any] = {
        "graph": {"nodes": len(order), "ties": int(u.size), "directed": directed},
        "left_out": {"nodes": g.number_of_nodes() - len(order),
                     "ties": g.number_of_edges() - len(pairs)},
        "permutations": permutations, "seed": seed,
    }

    if numeric:
        observed_values = np.array([[valued[n] for n in order]])
        observed = float(_numeric_r(observed_values, x, y)[0])
        samples = np.concatenate([_numeric_r(rows, x, y) for rows in
                                  _shuffles(observed_values[0], permutations, rng, batch=batch)])
        result["observed"] = {"assortativity": _finite(observed)}
        result["chance"] = {"assortativity": entry(_finite(observed), samples, two_sided=True)}
        return result

    names = sorted(set(valued.values()))
    code = {name: i for i, name in enumerate(names)}
    # The narrowest whole-number type that holds the groups: the shuffles are the same shuffles,
    # and reading each tie's two labels moves an eighth of the memory.
    codes = np.array([code[valued[n]] for n in order], dtype=np.min_scalar_type(len(names) - 1))
    out_deg = np.bincount(x, minlength=len(order)).astype(float)
    in_deg = np.bincount(y, minlength=len(order)).astype(float)

    def measures(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        internal = _internal(rows, u, v)
        return _ei(internal, u.size), _categorical_r(rows, internal, u.size, out_deg, in_deg,
                                                     len(names))

    observed_ei, observed_r = (float(m[0]) for m in measures(codes[None, :]))
    ei_samples, r_samples = [], []
    for rows in _shuffles(codes, permutations, rng, batch=batch):
        ei, r = measures(rows)
        ei_samples.append(ei)
        r_samples.append(r)
    result["observed"] = {"ei": observed_ei, "assortativity": _finite(observed_r)}
    result["groups"] = _groups(codes, u, v, names)
    result["chance"] = {
        "ei": entry(observed_ei, np.concatenate(ei_samples), two_sided=True),
        "assortativity": entry(_finite(observed_r), np.concatenate(r_samples), two_sided=True),
    }
    return result


def _finite(x: float) -> float | None:
    return x if np.isfinite(x) else None


def _groups(codes: np.ndarray, u: np.ndarray, v: np.ndarray, names: list[str]
            ) -> dict[str, dict[str, Any]]:
    cu, cv = codes[u], codes[v]
    out = {}
    for i, name in enumerate(names):
        internal = int(np.count_nonzero((cu == i) & (cv == i)))
        external = int(np.count_nonzero((cu == i) != (cv == i)))
        ties = internal + external
        out[name] = {"size": int(np.count_nonzero(codes == i)), "internal": internal,
                     "external": external, "ei": (external - internal) / ties if ties else None}
    return out


# ─── Structure ────────────────────────────────────────────────────────────────

_UNREWIRABLE = ("This graph cannot be rewired while keeping every degree (too few edges, or too "
                "dense), so there is no comparison to make.")


def rewired(g: nx.Graph, count: int, seed: int | random.Random) -> Iterator[nx.Graph]:
    """`count` graphs with every node's degree kept (in and out separately when directed).

    One chain of swap attempts: a burn-in of 10 attempts per edge before the first graph, then
    one attempt per edge between graphs. An attempt trades the ends of two ties and is refused
    when it would make a self-loop or a repeated tie, so every graph stays simple; a refused
    attempt leaves the graph as it was and still counts, which keeps the draw uniform over the
    graphs the swaps can reach: every graph with these degrees when undirected. Directed, a swap
    cannot reverse a three-node cycle, so some graphs with these degrees can be out of reach; in
    an exhaustive check of directed graphs of up to five nodes that happened only where no swap
    succeeds at all. A graph where no attempt in the burn-in succeeds is refused.
    """
    for chain in _rewirings(g, count, seed):
        yield chain.graph()


def _rewirings(g: nx.Graph, count: int, seed: int | random.Random) -> Iterator[_Chain]:
    """The chain behind `rewired`, as it stands at each of the `count` graphs. It is one object
    that moves on, so each state is to be measured before the next is asked for."""
    rng = seed if isinstance(seed, random.Random) else random.Random(seed)
    edges = g.number_of_edges()
    chain = _Chain(g)
    if not chain.attempt(BURN_IN_PER_EDGE * edges, rng):
        raise ChanceError(_UNREWIRABLE)
    for _ in range(count):
        yield chain
        chain.attempt(BETWEEN_PER_EDGE * edges, rng)


class _Chain:
    """A graph as a list of ties between numbered nodes, for fast double-edge swaps.

    Undirected, the move is networkx's double_edge_swap: two uniformly drawn ties u-v and x-y,
    each read in a random direction, become u-x and v-y. Directed, ties u -> v and x -> y become
    u -> y and x -> v, which keeps every in- and out-degree; unlike networkx's three-edge
    directed swap it needs no directed path of three steps, so two-mode graphs (people to
    organisations) can be rewired. Either way a move that would make a self-loop or a repeated
    tie is refused. Each move is its own reverse and equally likely both ways, so counting every
    attempt, refused or not, makes the chain's resting distribution uniform over the graphs it
    can reach (see `rewired` for the directed limit).
    """

    def __init__(self, g: nx.Graph) -> None:
        self.directed = g.is_directed()
        self.nodes = list(g)
        number = {n: i for i, n in enumerate(self.nodes)}
        self.ties = [(number[a], number[b]) for a, b in g.edges()]
        # Undirected: neighbours. Directed: successors, the only ties a move must not repeat.
        self.adjacent: list[set[int]] = [set() for _ in self.nodes]
        for a, b in self.ties:
            self.adjacent[a].add(b)
            if not self.directed:
                self.adjacent[b].add(a)

    def attempt(self, attempts: int, rng: random.Random) -> int:
        """Make `attempts` swap attempts; return how many were made."""
        ties, adjacent, m, directed = self.ties, self.adjacent, len(self.ties), self.directed
        # A tie is drawn as rng.randrange(m) draws it: random.Random takes the bits of m from
        # getrandbits until they make a number below m. Taking them here saves two calls into
        # randrange for every attempt; any other generator is asked through randrange itself.
        bits = m.bit_length()
        draw: Callable[[int], int] = (rng.getrandbits if type(rng) is random.Random
                                      else lambda _bits: rng.randrange(m))
        coin = rng.random
        made = 0
        for _ in range(attempts):
            i = draw(bits)
            while i >= m:
                i = draw(bits)
            j = draw(bits)
            while j >= m:
                j = draw(bits)
            u, v = ties[i]
            x, y = ties[j]
            if directed:
                # u -> v, x -> y become u -> y, x -> v. Drawing one tie twice gives u == x and
                # v == y, so its new ties are the old ones, refused below as repeats.
                beside_u, beside_x = adjacent[u], adjacent[x]
                if u == y or x == v or y in beside_u or v in beside_x:
                    continue
                beside_u.remove(v)
                beside_x.remove(y)
                beside_u.add(y)
                beside_x.add(v)
                ties[i], ties[j] = (u, y), (x, v)
            else:
                if coin() < 0.5:
                    u, v = v, u
                if coin() < 0.5:
                    x, y = y, x
                # u == x or v == y would make a self-loop; a tie already there would repeat. Two
                # draws of one tie always fail one of these, so they need no test of their own.
                beside_u, beside_v = adjacent[u], adjacent[v]
                if u == x or v == y or x in beside_u or y in beside_v:
                    continue
                beside_x, beside_y = adjacent[x], adjacent[y]
                beside_u.remove(v)
                beside_v.remove(u)
                beside_x.remove(y)
                beside_y.remove(x)
                beside_u.add(x)
                beside_x.add(u)
                beside_v.add(y)
                beside_y.add(v)
                ties[i], ties[j] = (u, x), (v, y)
            made += 1
        return made

    def graph(self) -> nx.Graph:
        h: nx.Graph = nx.DiGraph() if self.directed else nx.Graph()
        h.add_nodes_from(self.nodes)
        h.add_edges_from((self.nodes[a], self.nodes[b]) for a, b in self.ties)
        return h

    def matrix(self) -> sparse.csr_array:
        """graph() as networkx's adjacency matrix: 1.0 for each tie, both ways if undirected."""
        n = len(self.nodes)
        start, end = zip(*self.ties, strict=True)
        a = sparse.csr_array((np.ones(len(start)), (start, end)), shape=(n, n))
        return a if self.directed else (a + a.T).tocsr()

    def rows(self) -> tuple[_Rows, _Rows]:
        """graph() as Louvain reads it (see _rows), each node's ties in the order graph()'s
        own edge listing would give them, without building the graph: that order decides which
        of two equally good communities a node joins."""
        n = len(self.nodes)
        if self.directed:
            # Ties leaving a node, in the order they were added; ties arriving, by the number
            # of the node they leave.
            out: _Rows = [{} for _ in range(n)]
            for a, b in self.ties:
                out[a][b] = 1
            into: _Rows = [{} for _ in range(n)]
            for a, row in enumerate(out):
                for b in row:
                    into[b][a] = 1
            return out, into
        # An undirected tie is listed once, under whichever end comes first among the nodes, so
        # a node's row holds its lower-numbered neighbours in number order, then the
        # higher-numbered ones in the order their ties were added.
        higher: list[list[int]] = [[] for _ in range(n)]
        for a, b in self.ties:
            if a < b:
                higher[a].append(b)
            else:
                higher[b].append(a)
        lower: list[list[int]] = [[] for _ in range(n)]
        for a, others in enumerate(higher):
            for b in others:
                lower[b].append(a)
        both = [dict.fromkeys(lower[u] + higher[u], 1) for u in range(n)]
        return both, both


def _clustering(g: nx.Graph | _Chain) -> float:
    """Average clustering over every node, 0 for a node with fewer than two ties, as networkx's
    average_clustering counts it. From sparse matrices: twice a node's triangles is the sum of
    its row of (A @ A) * A. Directed, the ties each way are added first (a two-way tie is 2), and
    the pairs a node's ties could close leave out its two-way ties and count each way. A rewired
    graph arrives as its chain, whose ties make the same matrix without a graph in between."""
    if isinstance(g, _Chain):
        a, directed = g.matrix(), g.directed
    else:
        a = nx.to_scipy_sparse_array(g, weight=None, dtype=float, format="csr")
        directed = g.is_directed()
    if directed:
        two_way = np.asarray(a.multiply(a.T).sum(axis=1)).ravel()
        a = (a + a.T).tocsr()
        degree = np.asarray(a.sum(axis=1)).ravel()
        pairs = 2 * (degree * (degree - 1) - 2 * two_way)
    else:
        degree = np.asarray(a.sum(axis=1)).ravel()
        pairs = degree * (degree - 1)
    closed = np.asarray((a @ a).multiply(a).sum(axis=1)).ravel()
    local = np.divide(closed, pairs, out=np.zeros_like(closed), where=pairs > 0)
    return float(local.mean())


def _modularity(g: nx.Graph | _Chain, rng: random.Random) -> float:
    """Modularity of the Louvain communities, as networkx's modularity gives it. A rewired graph
    arrives as its chain and is measured from the chain's ties: its ties all weigh 1, so the
    counts networkx would add up are whole numbers, and the same sum comes from the rows Louvain
    already holds without building a graph for networkx to read."""
    if not isinstance(g, _Chain):
        communities = _louvain(g, rng)
        # Ties that weigh nothing in total give 0, as networkx 3.7 gives it; earlier networkx
        # (the one Python 3.11 installs) divides by that total.
        if g.size(weight="weight") == 0:
            return 0.0
        return float(nx.community.modularity(g, communities))
    out, into = g.rows()
    community = [0] * len(out)
    for group, members in enumerate(_communities(out, into, g.directed, rng)):
        for u in members:
            community[u] = group
    out_degree, in_degree = _degrees(out, into, g.directed)
    return float(_level_modularity(out, community, out_degree, in_degree, g.directed))


# ─── Louvain ──────────────────────────────────────────────────────────────────
#
# networkx's louvain_communities, step for step: the nodes are visited in the same shuffled
# order, a node moves on the same gain with ties broken the same way, and rng is drawn from the
# same number of times, so a seed gives the communities networkx gives. networkx keeps every
# level as a graph of dictionaries keyed by node; here a level is numbered nodes in lists, which
# is where the time goes. A level is `out`, one {neighbour: weight} per node in networkx's
# adjacency order, and `into`, the same for arriving ties (the same lists as `out` when the graph
# is undirected). A tie from a node to itself stands for the ties inside a merged group.

#: networkx's default: stop when a level raises modularity by no more than this.
_LOUVAIN_THRESHOLD = 0.0000001

_Rows = list[dict[int, Any]]


def _louvain(g: nx.Graph, rng: random.Random) -> list[set[Any]]:
    """The communities nx.community.louvain_communities(g, seed=rng) finds."""
    nodes = list(g)
    if g.number_of_edges() == 0:
        return [{n} for n in nodes]
    out, into = _rows(g, nodes)
    return [{nodes[i] for i in group} for group in _communities(out, into, g.is_directed(), rng)]


def _rows(g: nx.Graph, nodes: list[Any]) -> tuple[_Rows, _Rows]:
    """The first level: each node's ties by the number of the node at the other end."""
    number = {n: i for i, n in enumerate(nodes)}
    out: _Rows = [{} for _ in nodes]
    into: _Rows = [{} for _ in nodes] if g.is_directed() else out
    for a, b, weight in g.edges(data="weight", default=1):
        out[number[a]][number[b]] = weight
        into[number[b]][number[a]] = weight
    return out, into


def _communities(out: _Rows, into: _Rows, directed: bool, rng: random.Random) -> list[list[int]]:
    """Louvain on a first level that has at least one tie: the nodes of each community."""
    n = len(out)
    out_degree, in_degree = _degrees(out, into, directed)
    m = sum(out_degree) if directed else sum(out_degree) / 2
    members = [[i] for i in range(n)]
    modularity = _level_modularity(out, list(range(n)), out_degree, in_degree, directed)
    community, _ = _one_level(out, into, out_degree, in_degree, m, directed, rng)
    improved = True
    while improved:
        community, members = _grouped(community, members)
        found = members
        new_modularity = _level_modularity(out, community, out_degree, in_degree, directed)
        if new_modularity - modularity <= _LOUVAIN_THRESHOLD:
            break
        modularity = new_modularity
        out, into = _merged(out, community, len(members), directed)
        out_degree, in_degree = _degrees(out, into, directed)
        community, improved = _one_level(out, into, out_degree, in_degree, m, directed, rng)
    return found


def _degrees(out: _Rows, into: _Rows, directed: bool) -> tuple[list[Any], list[Any]]:
    """Each node's weight leaving and arriving. Undirected, both are the degree, in which a tie
    from a node to itself counts twice."""
    if directed:
        return [sum(row.values()) for row in out], [sum(row.values()) for row in into]
    degree = [sum(row.values()) + row.get(u, 0) for u, row in enumerate(out)]
    return degree, degree


def _level_modularity(out: _Rows, community: list[int], out_degree: list[Any],
                      in_degree: list[Any], directed: bool) -> float:
    total = sum(out_degree)
    m = total if directed else total / 2
    if m == 0:
        return 0  # as networkx: ties that weigh nothing in total have no modularity to raise
    norm = 1 / total**2
    groups = max(community) + 1
    inside: list[Any] = [0] * groups
    leaving: list[Any] = [0] * groups
    arriving: list[Any] = [0] * groups
    for u, row in enumerate(out):
        c = community[u]
        leaving[c] += out_degree[u]
        arriving[c] += in_degree[u]
        for v, weight in row.items():
            # An undirected tie is in both ends' rows; it counts once.
            if community[v] == c and (directed or v >= u):
                inside[c] += weight
    return sum(inside[c] / m - leaving[c] * arriving[c] * norm for c in range(groups))


#: Whole-number weights are added and taken away exactly while every sum stays below this.
_EXACT_BELOW = 2.0 ** 52

_Ties = list[list[tuple[int, Any]]]


def _one_level(out: _Rows, into: _Rows, out_degree: list[Any], in_degree: list[Any], m: float,
               directed: bool, rng: random.Random) -> tuple[list[int], bool]:
    """Move each node to the neighbouring community that raises modularity most, round after
    round until no node moves. Returns each node's community and whether any node moved."""
    n = len(out)
    if directed:
        gamma = 1.0
        both: _Rows = [{} for _ in range(n)]
        for u, row in enumerate(both):
            for ties in (out[u], into[u]):
                for v, weight in ties.items():
                    if v != u:
                        row[v] = row.get(v, 0.0) + weight
        neighbours = [list(row.items()) for row in both]
    else:
        gamma = 0.5
        neighbours = [[(v, weight) for v, weight in row.items() if v != u]
                      for u, row in enumerate(out)]
    order = list(range(n))
    rng.shuffle(order)
    moves = _moves_kept if _whole_numbers(neighbours) else _moves_summed
    return moves(neighbours, out_degree, in_degree, m, gamma, directed, order)


def _whole_numbers(neighbours: _Ties) -> bool:
    """Whether every tie between two nodes weighs a whole number above 0, and all of them
    together little enough that they add up to the same total in any order."""
    weights = [weight for row in neighbours for _, weight in row]
    try:
        return (all(weight > 0 and weight == int(weight) for weight in set(weights))
                and sum(weights) < _EXACT_BELOW)
    except (OverflowError, TypeError, ValueError):  # infinite, or not a plain number
        return False


def _moves_summed(neighbours: _Ties, out_degree: list[Any], in_degree: list[Any], m: float,
                  gamma: float, directed: bool, order: list[int]) -> tuple[list[int], bool]:
    """The moves for any weights: each time a node is weighed, the weight of its ties to each
    neighbouring community is added up afresh, in the order of its ties."""
    community = list(range(len(neighbours)))
    total_out, total_in = list(out_degree), list(in_degree)
    improved = False
    moves = 1
    while moves > 0:
        moves = 0
        for u in order:
            here = community[u]
            weights: dict[int, Any] = {}
            for v, weight in neighbours[u]:
                c = community[v]
                weights[c] = weights.get(c, 0.0) + weight
            leaving = out_degree[u]
            total_out[here] -= leaving
            if directed:
                arriving = in_degree[u]
                total_in[here] -= arriving
                best_gain = weights.get(here, 0.0) * m - gamma * (
                    leaving * total_in[here] + arriving * total_out[here])
                best = here
                for c, weight in weights.items():
                    gain = weight * m - gamma * (leaving * total_in[c] + arriving * total_out[c])
                    if gain > best_gain:
                        best_gain, best = gain, c
                total_in[best] += arriving
            else:
                best_gain = weights.get(here, 0.0) * m - gamma * (total_out[here] * leaving)
                best = here
                for c, weight in weights.items():
                    gain = weight * m - gamma * (total_out[c] * leaving)
                    if gain > best_gain:
                        best_gain, best = gain, c
            total_out[best] += leaving
            if best != here:
                community[u] = best
                improved = True
                moves += 1
    return community, improved


def _moves_kept(neighbours: _Ties, out_degree: list[Any], in_degree: list[Any], m: float,
                gamma: float, directed: bool, order: list[int]) -> tuple[list[int], bool]:
    """The same moves as _moves_summed, for whole-number weights.

    Adding up a node's ties to each neighbouring community every time it is weighed is most of
    Louvain's time. Whole numbers add up to the same total in any order, so each node's totals
    are kept from one weighing to the next and corrected when a neighbour moves: the moving
    node's weight comes off its neighbours' totals for the community it leaves and goes onto
    their totals for the one it joins. The gains are then the same numbers, and the community
    chosen is the first with the largest gain in the order of the node's ties, as before; that
    order is only read when two communities tie.
    """
    community = list(range(len(neighbours)))
    total_out, total_in = list(out_degree), list(in_degree)
    # tied[u]: the weight of u's ties to each community that holds a neighbour of u.
    tied: list[dict[int, float]] = [{v: 0.0 + weight for v, weight in row} for row in neighbours]
    improved = False
    moves = 1
    while moves > 0:
        moves = 0
        for u in order:
            here = community[u]
            weights = tied[u]
            leaving = out_degree[u]
            total_out[here] -= leaving
            if directed:
                arriving = in_degree[u]
                total_in[here] -= arriving
                best_gain = (weights[here] if here in weights else 0.0) * m - gamma * (
                    leaving * total_in[here] + arriving * total_out[here])
                gains = [weight * m - gamma * (leaving * total_in[c] + arriving * total_out[c])
                         for c, weight in weights.items()]
            else:
                best_gain = (weights[here] if here in weights else 0.0) * m - gamma * (
                    total_out[here] * leaving)
                gains = [weight * m - gamma * (total_out[c] * leaving)
                         for c, weight in weights.items()]
            best = here
            largest = max(gains, default=best_gain)
            if largest > best_gain:
                if gains.count(largest) == 1:
                    best = list(weights)[gains.index(largest)]
                else:
                    ahead = {c for c, gain in zip(weights, gains, strict=True) if gain == largest}
                    best = next(c for c in (community[v] for v, _ in neighbours[u]) if c in ahead)
            if directed:
                total_in[best] += arriving
            total_out[best] += leaving
            if best != here:
                community[u] = best
                improved = True
                moves += 1
                for v, weight in neighbours[u]:
                    beside = tied[v]
                    left = beside[here] - weight
                    if left:
                        beside[here] = left
                    else:
                        del beside[here]
                    beside[best] = (beside[best] if best in beside else 0.0) + weight
    return community, improved


def _grouped(community: list[int], members: list[list[int]]
             ) -> tuple[list[int], list[list[int]]]:
    """The communities numbered from 0 in the order of their old numbers, and the graph's own
    nodes inside each."""
    renumber = {c: i for i, c in enumerate(sorted(set(community)))}
    community = [renumber[c] for c in community]
    grouped: list[list[int]] = [[] for _ in renumber]
    for u, c in enumerate(community):
        grouped[c].extend(members[u])
    return community, grouped


def _merged(out: _Rows, community: list[int], groups: int, directed: bool
            ) -> tuple[_Rows, _Rows]:
    """The next level: one node per community, the weights of the ties between two added."""
    merged: _Rows = [{} for _ in range(groups)]
    merged_into: _Rows = [{} for _ in range(groups)] if directed else merged
    for u, row in enumerate(out):
        cu = community[u]
        for v, weight in row.items():
            if not directed and v < u:
                continue  # an undirected tie is read once, from its first end, as networkx does
            cv = community[v]
            if cv in merged[cu]:
                weight = weight + merged[cu][cv]
            merged[cu][cv] = weight
            merged_into[cv][cu] = weight
    return merged, merged_into


def structure(g: nx.Graph, *, rewirings: int, seed: int | None) -> dict[str, Any]:
    """Average clustering and Louvain modularity, against graphs rewired to keep every degree.

    The share counts rewired graphs scoring at least the observed value (one-sided): the question
    is whether the graph is more clustered, or more divided into groups, than its degrees alone
    would make it.
    """
    check_range("rewirings", rewirings, REWIRINGS_RANGE)
    seed = draw_seed(seed)
    if g.number_of_edges() < 2:
        raise ChanceError(_UNREWIRABLE)
    rng = random.Random(seed)
    observed = {"clustering": _clustering(g), "modularity": _modularity(g, rng)}
    clustering, modularity = [], []
    for chain in _rewirings(g, rewirings, rng):
        clustering.append(_clustering(chain))
        modularity.append(_modularity(chain, rng))
    edges = g.number_of_edges()
    return {
        "graph": {"nodes": g.number_of_nodes(), "ties": edges, "directed": g.is_directed()},
        "observed": observed,
        "chance": {
            "clustering": entry(observed["clustering"], np.array(clustering), two_sided=False),
            "modularity": entry(observed["modularity"], np.array(modularity), two_sided=False),
        },
        "rewirings": rewirings,
        "swaps": {"burn_in": BURN_IN_PER_EDGE * edges, "between": BETWEEN_PER_EDGE * edges},
        "seed": seed,
    }


_UNSHUFFLABLE = ("These memberships cannot be shuffled while keeping how many each node has (too "
                 "few of them, or no two that can be swapped), so there is no comparison to make.")


Membership = tuple[str, str]
#: The partners each node could belong to.
Allowed = dict[str, list[str]]


def rule_values(value: Any) -> frozenset[str]:
    """The values one cell of a rule column names: split at "|", blanks dropped."""
    if value is None:
        return frozenset()
    return frozenset(part.strip() for part in str(value).split("|") if part.strip())


Day = tuple[float, int, int]
Span = tuple[Day, Day]

_DATE = re.compile(r"(-?\d+)(?:-(\d\d)(?:-(\d\d)(?:[T ].*)?)?)?")
_EVER: Span = ((-math.inf, 1, 1), (math.inf, 12, 31))

#: How a partner's time must stand to the node's, from the first and last day of each.
TIME_RULES: dict[str, Callable[[Span, Span], bool]] = {
    "not_later": lambda node, partner: partner[0] <= node[1],
    "not_earlier": lambda node, partner: partner[1] >= node[0],
    "overlap": lambda node, partner: partner[0] <= node[1] and partner[1] >= node[0],
}


def _one_date(text: str) -> Span | None:
    """The first and last day of a year, a month or a day; None when it is not one."""
    found = _DATE.fullmatch(text)
    if not found:
        return None
    year = int(found[1])
    month, day = int(found[2] or 1), int(found[3] or 1)
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return (year, month, day), (year, int(found[2] or 12), int(found[3] or 31))


def time_span(value: Any) -> Span | None:
    """The first and last day a cell names, or None for a blank one. A range is "start/end", and
    either end may be left open."""
    text = "" if value is None else str(value).strip()
    if isinstance(value, float) and value.is_integer():
        text = str(int(value))
    if not text:
        return None
    ends = [e.strip() for e in text.split("/")]
    first = _one_date(ends[0]) if ends[0] else _EVER
    last = _one_date(ends[-1]) if ends[-1] else _EVER
    if len(ends) > 2 or not any(ends) or first is None or last is None or first[0] > last[1]:
        raise ValueError(text)
    return first[0], last[1]


def _time_spans(times: dict[str, Any], ids: Iterable[str]) -> dict[str, Span | None]:
    spans = {}
    for n in ids:
        try:
            spans[n] = time_span(times.get(n))
        except ValueError:
            raise ChanceError(
                f"The time of {n} cannot be read: {times[n]!r}. Give a year (1998), a month "
                "(1998-05), a day (1998-05-02), or a range of them (1990/2005).") from None
    return spans


#: Places a rule may list, distinct kinds of node times partners: a few seconds' work.
RULE_MAX_PLACES = 20_000_000


def membership_rule(values: dict[str, Any], pairs: list[Membership], *,
                    times: dict[str, Any] | None = None, order: str = "overlap") -> Allowed:
    """The partners each node could belong to: those it shares a value with, and any partner when
    either has none. With `times`, the partner's time must also fit the node's as `order`, one of
    TIME_RULES, says. Refuses a rule the recorded memberships break and one that forbids nothing.
    """
    kept, others = ({pair[side] for pair in pairs} for side in (0, 1))
    named = {n: rule_values(values.get(n)) for n in kept | others}
    spans = _time_spans(times or {}, sorted(kept | others))
    in_time = TIME_RULES[order]
    nodes = {n: (named[n], spans[n]) for n, _ in pairs}
    partners = {p: (named[p], spans[p]) for _, p in pairs}
    if len(set(nodes.values())) * len(partners) > RULE_MAX_PLACES:
        raise ChanceError("This rule has too many distinct values for this many partners to "
                          "compare. Use coarser ones, such as years for days.")

    def fits(node: tuple[frozenset[str], Span | None], partner: tuple[frozenset[str], Span | None]
             ) -> bool:
        (held, when), (offered, then) = node, partner
        return ((not held or not offered or not held.isdisjoint(offered))
                and (when is None or then is None or in_time(when, then)))

    # Nodes of the same kind share one list, so a large graph is not listed node by node.
    open_to = {node: [p for p, partner in partners.items() if fits(node, partner)]
               for node in set(nodes.values())}
    allowed = {n: open_to[held] for n, held in nodes.items()}
    within = {held: set(listed) for held, listed in open_to.items()}
    broken = [f"{n} in {p}" for n, p in pairs if p not in within[nodes[n]]]
    if broken:
        raise ChanceError(
            f"{len(broken):,} recorded membership(s) break the rule ({'; '.join(broken[:3])}"
            f"{'; ...' if len(broken) > 3 else ''}), so it is not the rule that decided who "
            "could belong. Correct the column, or give those nodes every value that applies, "
            'separated by "|".')
    if all(len(listed) == len(partners) for listed in open_to.values()):
        raise ChanceError("This rule forbids nothing: every node could belong to every partner. "
                          "Both kinds of node need values in its column; if they have them, leave "
                          "the rule out.")
    return allowed


class _PermittedWalk:
    """Memberships shuffled under a rule, one walk at a time.

    A walk takes one membership out, which leaves its node loose and a gap at its partner. The
    loose node picks one of the partners it could belong to. If it is already there, nothing
    happens; if that is the partner with the gap, it fills it and the walk ends; otherwise it
    takes the place of one member, who is then loose.

    Every permitted table is equally likely in the long run. Weigh a finished table by its number
    of memberships and an unfinished one by the number of partners its loose node could belong
    to: each step is then as likely as its reverse. A walk past `limit` steps is undone, which
    keeps that true, because a walk and its reverse have the same length. The model is
    formal/GephiModel/Walk.lean.
    """

    def __init__(self, pairs: list[Membership], allowed: Allowed) -> None:
        self.partners = [p for _, p in pairs]
        self.nodes = [n for n, _ in pairs]
        self.present = set(pairs)
        self.allowed = allowed
        self.places: dict[str, list[int]] = {}
        for i, partner in enumerate(self.partners):
            self.places.setdefault(partner, []).append(i)
        # Any two tables differ by closed trails of at most this many steps.
        self.limit = 1000 + 10 * len(pairs)
        self.gap = -1
        self.loose = ""

    def ties(self) -> list[Membership]:
        return list(zip(self.nodes, self.partners, strict=True))

    def take_out(self, i: int) -> None:
        self.gap, self.loose = i, self.nodes[i]
        self.present.remove((self.loose, self.partners[i]))

    def settle(self, partner: str, i: int) -> bool:
        """The loose node goes to `partner`, displacing the member at place `i` unless the gap is
        there. True when that ends the walk."""
        if (self.loose, partner) in self.present:
            return False
        self.present.add((self.loose, partner))
        if partner == self.partners[self.gap]:
            self.nodes[self.gap] = self.loose
            return True
        displaced = self.nodes[i]
        self.nodes[i] = self.loose
        self.present.remove((displaced, partner))
        self.loose = displaced
        return False

    def walk(self, rng: random.Random) -> bool:
        """One walk; whether it was finished and changed the table."""
        self.take_out(int(rng.random() * len(self.nodes)))
        before = {self.gap: self.nodes[self.gap]}
        for _ in range(self.limit):
            open_to = self.allowed[self.loose]
            partner = open_to[int(rng.random() * len(open_to))]
            places = self.places[partner]
            i = places[int(rng.random() * len(places))]
            before.setdefault(i, self.nodes[i])
            if self.settle(partner, i):
                now = {(self.nodes[j], self.partners[j]) for j in before}
                return now != {(n, self.partners[j]) for j, n in before.items()}
        self.present -= {(self.nodes[j], self.partners[j]) for j in before}
        for j, node in before.items():
            self.nodes[j] = node
        self.present |= {(n, self.partners[j]) for j, n in before.items()}
        return False


def _rule_walks(pairs: list[Membership], allowed: Allowed) -> dict[str, int]:
    """Walks before the first shuffle under a rule, and between one and the next. A walk moves
    about as many memberships as its nodes have partners to choose from. The numbers are fixed
    beforehand: stopping by the steps taken would favour tables that long walks lead to."""
    steps = sum(len(allowed[n]) for n, _ in pairs) / len(pairs)
    burn_in, between = RULE_LEAST_WALKS
    return {"burn_in": max(burn_in, math.ceil(RULE_BURN_IN * len(pairs) / steps)),
            "between": max(between, math.ceil(RULE_BETWEEN * len(pairs) / steps))}


def _permitted_shuffles(pairs: list[Membership], count: int, rng: random.Random,
                        allowed: Allowed) -> Iterator[list[Membership]]:
    chain = _PermittedWalk(pairs, allowed)
    walks = _rule_walks(pairs, allowed)
    if not sum(chain.walk(rng) for _ in range(walks["burn_in"])):
        raise ChanceError(
            "There is no comparison to make: no permitted rearrangement of these memberships was "
            "found. Under this rule, with each node keeping its number and each partner its size, "
            "they may be the only ones possible.")
    for i in range(count):
        if i:
            for _ in range(walks["between"]):
                chain.walk(rng)
        yield chain.ties()


def shuffled_memberships(pairs: list[Membership], count: int, seed: int | random.Random,
                         allowed: Allowed | None = None) -> Iterator[list[Membership]]:
    """`count` shuffles of who belongs to what: every node keeps its number of memberships,
    every partner its number of members, and no membership is repeated.

    The chain of `rewired` for directed ties, node to partner: a swap trades the partners of two
    memberships. Each end carries its side, so one name used on both sides stays two things.

    With `allowed`, only memberships it lists are drawn, by `_PermittedWalk`.
    """
    if allowed is not None:
        rng = seed if isinstance(seed, random.Random) else random.Random(seed)
        yield from _permitted_shuffles(pairs, count, rng, allowed)
        return
    g = nx.DiGraph()
    g.add_edges_from(((0, node), (1, partner)) for node, partner in pairs)
    try:
        for chain in _rewirings(g, count, seed):
            yield [(chain.nodes[a][1], chain.nodes[b][1]) for a, b in chain.ties]
    except ChanceError:
        raise ChanceError(_UNSHUFFLABLE) from None


def shared_ties(kept: list[str], pairs: list[tuple[str, str]]) -> nx.Graph:
    """The projection: `kept` nodes, tied when they share a partner."""
    g = nx.Graph()
    g.add_nodes_from(kept)
    members: dict[str, list[str]] = {}
    for node, partner in pairs:
        members.setdefault(partner, []).append(node)
    for present in members.values():
        g.add_edges_from(combinations(present, 2))
    return g


def most_shared_ties(pairs: list[tuple[str, str]]) -> int:
    """The most ties a projection of these memberships can hold, however they are shuffled:
    every pair at every partner, none of them met twice."""
    sizes: dict[str, int] = {}
    for _, partner in pairs:
        sizes[partner] = sizes.get(partner, 0) + 1
    return sum(k * (k - 1) // 2 for k in sizes.values())


def shared_structure(kept: list[str], pairs: list[Membership], *, rewirings: int,
                     seed: int | None, allowed: Allowed | None = None) -> dict[str, Any]:
    """Average clustering and Louvain modularity of a projection, against projections of
    shuffled memberships. The share counts shuffles scoring at least the observed value.

    With `allowed`, `chance` holds the shuffles that obey the rule and `without_rule` the ones
    that ignore it, which are those a run without the rule draws from the same seed.
    `never_moved` counts the recorded memberships found in every shuffle that obeys the rule."""
    check_range("rewirings", rewirings, REWIRINGS_RANGE)
    seed = draw_seed(seed)
    rng = random.Random(seed)
    g = shared_ties(kept, pairs)
    observed = {"clustering": _clustering(g), "modularity": _modularity(g, rng)}

    unmoved = set(pairs)

    def compared(rule: Allowed | None) -> dict[str, Any]:
        clustering, modularity = [], []
        for drawn in shuffled_memberships(pairs, rewirings, rng, rule):
            if rule is not None:
                unmoved.intersection_update(drawn)
            h = shared_ties(kept, drawn)
            clustering.append(_clustering(h))
            modularity.append(_modularity(h, rng))
        return {
            "clustering": entry(observed["clustering"], np.array(clustering), two_sided=False),
            "modularity": entry(observed["modularity"], np.array(modularity), two_sided=False),
        }

    against: dict[str, Any] = {"chance": compared(None)}
    swaps = {"burn_in": BURN_IN_PER_EDGE * len(pairs), "between": BETWEEN_PER_EDGE * len(pairs)}
    if allowed is not None:
        against = {"chance": compared(allowed), "without_rule": against["chance"],
                   "never_moved": len(unmoved)}
        swaps = _rule_walks(pairs, allowed)
    return {
        "graph": {"nodes": g.number_of_nodes(), "ties": g.number_of_edges(), "directed": False},
        "memberships": len(pairs),
        "observed": observed,
        **against,
        "rewirings": rewirings,
        "swaps": swaps,
        "seed": seed,
    }


# ─── The sentence ─────────────────────────────────────────────────────────────

#: Above this share, a pattern is reported as within what chance produces.
REPORT_SHARE = 0.05


def _gloss(measure: str, value: float) -> str:
    if measure == "ei":
        return ("ties mostly inside groups" if value < 0 else
                "ties mostly between groups" if value > 0 else
                "as many ties between groups as inside them")
    if measure == "assortativity":
        return ("like tends to tie to like" if value > 0 else
                "ties tend to join unlike nodes" if value < 0 else "no tendency either way")
    return ""


_NAMES = {"ei": "E-I index", "assortativity": "Assortativity",
          "clustering": "Average clustering", "modularity": "Modularity"}


def _beside_no_rule(share: float, without: float, shuffles: int) -> str:
    """What the rule changed, from the share under it and the share without it."""
    if (share > REPORT_SHARE) == (without > REPORT_SHARE):
        return f"The reading is the same without the rule (share {without:.3f})."
    # Twice the standard error of the difference between two shares near 0.05.
    if abs(share - without) < 2 * math.sqrt(2 * REPORT_SHARE * (1 - REPORT_SHARE) / shuffles):
        return (f"Without the rule the share is {without:.3f}, on the other side of "
                f"{REPORT_SHARE}, but too close to this one to say that the rule matters; more "
                "rewirings may settle it.")
    if share > without:
        return (f"Shuffles that ignore the rule make it look unlikely (share {without:.3f}), so "
                "the rule accounts for what stood out.")
    return (f"Shuffles that ignore the rule hid this (share {without:.3f}): it shows only "
            "against what the rule allows.")


def sentence(result: dict[str, Any]) -> str:
    """The comparison in words: each measure, its chance range, the count, and the share.

    A share above 0.05 is reported as within what chance produces, and never as a difference.
    """
    if "memberships" in result:
        n = result["rewirings"]
        obeying = " as the rule allows" if "without_rule" in result else ""
        how = (f"in {n:,} projections with the memberships shuffled{obeying}, each node keeping "
               "its number and each partner its size")
        nothing = f"within what shuffled memberships produce{obeying and ' under the rule'}"
        extreme = "as high"
    elif "rewirings" in result:
        n = result["rewirings"]
        how = f"in {n:,} rewired graphs that keep every node's degree"
        nothing = "within what rewiring that keeps every degree produces"
        extreme = "as high"
    else:
        n = result["permutations"]
        numeric = "ei" not in result["observed"]
        how = (f"with the column's values shuffled across the nodes {n:,} times" if numeric else
               f"with the group labels shuffled {n:,} times")
        nothing = ("within what shuffled values produce" if numeric else
                   "within what shuffled labels produce")
        extreme = "as far from their mean"
    parts = []
    for measure, entry in result["chance"].items():
        name = _NAMES[measure]
        if entry["observed"] is None:
            parts.append(f"{name} is undefined for this graph.")
            continue
        value = f"{name} {entry['observed']:.2f}"
        gloss = _gloss(measure, entry["observed"])
        if gloss:
            value += f" ({gloss})"
        # Chance values where the measure is undefined are not compared, so the count is out
        # of those that were.
        compared = entry.get("compared", n)
        k = round(entry["share"] * (compared + 1)) - 1
        spread = (f"95% of values fell between {entry['low']:.2f} and {entry['high']:.2f}, and "
                  f"{k:,} of {compared:,} were {extreme} (share {entry['share']:.3f})")
        if compared < n:
            unit = "rewired graphs" if "rewirings" in result else "shuffles"
            spread += f"; {n - compared:,} {unit} where it was undefined were left out"
        if entry["share"] > REPORT_SHARE:
            parts.append(f"{value} is {nothing}: {how}, {spread}.")
        else:
            parts.append(f"{value}. {how[0].upper()}{how[1:]}, {spread}, so a value like this is "
                         "unlikely from chance alone.")
        if "without_rule" in result:
            parts.append(_beside_no_rule(
                entry["share"], result["without_rule"][measure]["share"], compared))
        if measure == "modularity" and entry["share"] <= REPORT_SHARE:
            where = " on the projection" if "memberships" in result else ""
            parts.append("That the graph is divided does not show that the groups found are the "
                         f"right ones: run gephi_community_stability{where} before naming any.")
    return " ".join(parts)
