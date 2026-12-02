"""Is a network pattern more than chance would produce?

Two comparisons, both from a graph read once from Gephi:

- Group mixing. The E-I index, (external − internal) / (external + internal) ties, and the
  assortativity coefficient say how far ties stay inside groups. A large group has mostly internal
  ties even when ties form at random, so each whole-graph value is compared with the same value
  after shuffling the group labels across the nodes, keeping every tie and every group's size.
- Structure. Average clustering and Louvain modularity are compared with graphs rewired so that
  every node keeps its degree, because a graph with a few hubs shows clustering and communities
  whatever made its ties.

Each comparison gives the observed value, the mean and the middle 95% of the chance values, and
the share of chance values at least as extreme, (k + 1) / (n + 1), which is never 0.
"""

from __future__ import annotations

import math
import random
import secrets
from collections.abc import Iterator
from typing import Any

import networkx as nx
import numpy as np

#: Label shuffles for a mixing comparison, and the range a caller may ask for.
PERMUTATIONS = 1000
PERMUTATIONS_RANGE = (100, 10_000)

#: Degree-preserving rewirings for a structure comparison, and the range a caller may ask for.
REWIRINGS = 100
REWIRINGS_RANGE = (20, 1000)

#: Swaps before the first rewired graph, and between one and the next, per edge of the graph.
BURN_IN_PER_EDGE = 10
BETWEEN_PER_EDGE = 1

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


def _ei(labels: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """E-I index per row of labels."""
    internal = (labels[:, u] == labels[:, v]).sum(axis=1)
    return (u.size - 2 * internal) / u.size


def _categorical_r(labels: np.ndarray, u: np.ndarray, v: np.ndarray, out_deg: np.ndarray,
                   in_deg: np.ndarray, groups: int) -> np.ndarray:
    """Newman's categorical assortativity per row of labels.

    Undirected ties count in both directions, as networkx counts them; out_deg and in_deg are
    then both the degree, and the tie count doubles.
    """
    ties = out_deg.sum()
    same = (labels[:, u] == labels[:, v]).sum(axis=1) / u.size
    out = np.empty(labels.shape[0])
    for i, row in enumerate(labels):
        a = np.bincount(row, weights=out_deg, minlength=groups) / ties
        b = np.bincount(row, weights=in_deg, minlength=groups) / ties
        ab = float(a @ b)
        out[i] = (same[i] - ab) / (1 - ab) if ab < 1 else np.nan
    return out


def _numeric_r(values: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Pearson correlation of the values at the two ends of each tie, per row of values."""
    a, b = values[:, x], values[:, y]
    a = a - a.mean(axis=1, keepdims=True)
    b = b - b.mean(axis=1, keepdims=True)
    denom = np.sqrt((a * a).sum(axis=1) * (b * b).sum(axis=1))
    # A row whose values do not vary at either end has no correlation: NaN, not a division by 0.
    return np.divide((a * b).sum(axis=1), denom, out=np.full(len(denom), np.nan),
                     where=denom > 0)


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
    h = g.subgraph(valued)
    if h.number_of_edges() == 0:
        raise ChanceError("No tie joins two nodes that have a value in the column.")
    order = list(h)
    index = {n: i for i, n in enumerate(order)}
    u = np.array([index[s] for s, _ in h.edges()])
    v = np.array([index[t] for _, t in h.edges()])
    directed = h.is_directed()
    # Undirected ties are counted in both directions, as networkx counts them for assortativity.
    x, y = (u, v) if directed else (np.concatenate([u, v]), np.concatenate([v, u]))
    rng = np.random.default_rng(seed)
    batch = max(1, _BATCH_CELLS // max(len(order), x.size))
    result: dict[str, Any] = {
        "graph": {"nodes": len(order), "ties": int(u.size), "directed": directed},
        "left_out": {"nodes": g.number_of_nodes() - len(order),
                     "ties": g.number_of_edges() - h.number_of_edges()},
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
    codes = np.array([code[valued[n]] for n in order])
    out_deg = np.bincount(x, minlength=len(order)).astype(float)
    in_deg = np.bincount(y, minlength=len(order)).astype(float)
    observed_ei = float(_ei(codes[None, :], u, v)[0])
    observed_r = float(_categorical_r(codes[None, :], x, y, out_deg, in_deg, len(names))[0])
    ei_samples, r_samples = [], []
    for rows in _shuffles(codes, permutations, rng, batch=batch):
        ei_samples.append(_ei(rows, u, v))
        r_samples.append(_categorical_r(rows, x, y, out_deg, in_deg, len(names)))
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
    graphs with these degrees. A graph where no attempt in the burn-in succeeds is refused.
    """
    rng = seed if isinstance(seed, random.Random) else random.Random(seed)
    edges = g.number_of_edges()
    chain = _Chain(g)
    if not chain.attempt(BURN_IN_PER_EDGE * edges, rng):
        raise ChanceError(_UNREWIRABLE)
    for _ in range(count):
        yield chain.graph()
        chain.attempt(BETWEEN_PER_EDGE * edges, rng)


class _Chain:
    """A graph as a list of ties between numbered nodes, for fast double-edge swaps.

    Undirected, the move is networkx's double_edge_swap: two uniformly drawn ties u-v and x-y,
    each read in a random direction, become u-x and v-y. Directed, ties u -> v and x -> y become
    u -> y and x -> v, which keeps every in- and out-degree; unlike networkx's three-edge
    directed swap it needs no directed path of three steps, so two-mode graphs (people to
    organisations) can be rewired. Either way a move that would make a self-loop or a repeated
    tie is refused. Each move is its own reverse and equally likely both ways, so counting every
    attempt, refused or not, makes the chain's resting distribution uniform.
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
        made = 0
        for _ in range(attempts):
            i, j = rng.randrange(m), rng.randrange(m)
            u, v = ties[i]
            x, y = ties[j]
            if directed:
                # u -> v, x -> y become u -> y, x -> v. Drawing one tie twice gives u == x and
                # v == y, so its new ties are the old ones, refused below as repeats.
                if u == y or x == v or y in adjacent[u] or v in adjacent[x]:
                    continue
                adjacent[u].remove(v)
                adjacent[x].remove(y)
                adjacent[u].add(y)
                adjacent[x].add(v)
                ties[i], ties[j] = (u, y), (x, v)
            else:
                if rng.random() < 0.5:
                    u, v = v, u
                if rng.random() < 0.5:
                    x, y = y, x
                # u == x or v == y would make a self-loop; a tie already there would repeat. Two
                # draws of one tie always fail one of these, so they need no test of their own.
                if u == x or v == y or x in adjacent[u] or y in adjacent[v]:
                    continue
                adjacent[u].remove(v)
                adjacent[v].remove(u)
                adjacent[x].remove(y)
                adjacent[y].remove(x)
                adjacent[u].add(x)
                adjacent[x].add(u)
                adjacent[v].add(y)
                adjacent[y].add(v)
                ties[i], ties[j] = (u, x), (v, y)
            made += 1
        return made

    def graph(self) -> nx.Graph:
        h: nx.Graph = nx.DiGraph() if self.directed else nx.Graph()
        h.add_nodes_from(self.nodes)
        h.add_edges_from((self.nodes[a], self.nodes[b]) for a, b in self.ties)
        return h


def _clustering(g: nx.Graph) -> float:
    """Average clustering over every node, 0 for a node with fewer than two ties, as networkx's
    average_clustering counts it. Undirected graphs use sparse matrices: twice a node's triangles
    is the sum of its row of (A @ A) * A."""
    if g.is_directed():
        return float(nx.average_clustering(g))
    a = nx.to_scipy_sparse_array(g, weight=None, dtype=float, format="csr")
    degree = np.asarray(a.sum(axis=1)).ravel()
    closed = np.asarray((a @ a).multiply(a).sum(axis=1)).ravel()
    pairs = degree * (degree - 1)
    local = np.divide(closed, pairs, out=np.zeros_like(closed), where=pairs > 0)
    return float(local.mean())


def _modularity(g: nx.Graph, rng: random.Random) -> float:
    communities = nx.community.louvain_communities(g, seed=rng)
    return float(nx.community.modularity(g, communities))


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
    for h in rewired(g, rewirings, rng):
        clustering.append(_clustering(h))
        modularity.append(_modularity(h, rng))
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


def sentence(result: dict[str, Any]) -> str:
    """The comparison in words: each measure, its chance range, the count, and the share.

    A share above 0.05 is reported as within what chance produces, and never as a difference.
    """
    if "rewirings" in result:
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
    return " ".join(parts)
