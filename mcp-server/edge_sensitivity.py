"""Does a structural claim survive a change in what counts as a tie?

A claim about a network ("x bridges the two groups", "a and b sit in one cluster") rests on one
definition of an edge: every coded tie, at any weight, of any type, however sure the coder was.
Each of those is a decision someone made. This module rebuilds the graph under the other
defensible definitions and re-measures the claim in each, so the finding can be stated with its
dependence on those decisions: "holds in 4 of 5 edge definitions, breaks when ties below weight 2
are dropped" rather than "x is a bridge".

The definitions:

- all ties: the graph as loaded, the reference every other definition is compared with;
- weight cuts: ties below a weight dropped (given cuts, or, when the weights vary, the ties at the
  lowest weight dropped and the ties below the median dropped). The weight is that of the pair
  of nodes, every tie between them added, as in every measure here;
- uncertain ties dropped: ties whose certainty column holds a named value, or falls below a
  threshold. Ties with no value in that column are kept and counted;
- each edge type alone, and each edge type removed, from an attribute column, the edge label,
  or Gephi's own edge type ("type", sent by plugin 1.8.0 and later). A column with the name
  wins over the edge field.

A definition that drops no tie or every tie is not used, and one that keeps exactly the same ties
as an earlier one is not listed twice. Each is recorded in the notes.

Everything is recomputed here, on the full graph too, with one implementation (NetworkX), so the
definitions are compared like for like. Betweenness counts shortest paths without weights, as
Gephi's does; groups come from Louvain over several seeds, with both directions of a directed tie
added together. A row where the seeds disagree is flagged (seeds_split_in), so seed noise is
reported rather than mistaken for an effect of the definition. Values within floating-point
rounding of each other count as tied.
"""

from __future__ import annotations

import math
import numbers
import random
from collections import Counter, defaultdict
from collections.abc import Callable
from functools import cached_property
from typing import Any

import networkx as nx

import brokerage
import chance

METRICS = ("degree", "weighted_degree", "betweenness", "effective_size", "constraint",
           "brokerage")
#: Ranked lowest first: a low constraint is the broker's position.
LOWER_IS_HIGHER = frozenset({"constraint"})
#: Measured on the tie structure the way gephi_brokerage measures it.
BROKERAGE_METRICS = ("effective_size", "constraint", "brokerage")
KINDS = ("top_rank", "higher", "connected", "cut_node", "same_group")

#: Exact betweenness costs nodes x edges per definition; past this many nodes it is refused.
BETWEENNESS_NODE_CAP = 3000
#: Constraint and the role counts grow with each node's degree squared, per definition.
BROKERAGE_EDGE_CAP = 100_000
#: Edge types checked one by one, most frequent first.
MAX_TYPES = 8
#: Louvain runs per definition for a same_group claim.
DEFAULT_SEEDS = 5

NO_VALUE = "(no value)"

Edge = dict[str, Any]
#: (name, family, indexes of the edges kept, extra fields for the report)
Definition = tuple[str, str, frozenset[int], dict[str, Any]]


class SensitivityError(ValueError):
    """The request cannot be answered as asked; the message says what to change."""


def _num(x: float) -> str:
    return f"{x:g}"


def _same(x: float, y: float) -> bool:
    """Equal up to floating-point rounding. Betweenness and weight sums reach equal values by
    different orders of addition (6.800000000000001 against 6.8), and a claim must not turn on
    that."""
    return math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-12)


def _above(x: float, y: float) -> bool:
    return x > y and not _same(x, y)


def _heavier(x: float, y: float) -> bool:
    """A larger weight by more than rounding. Tighter than _above and relative only: a weight is
    a short sum, and real weights can be as close as 2000000000 and 2000000001, or tiny."""
    return x > y and not math.isclose(x, y, rel_tol=1e-12)


# ── Claim ────────────────────────────────────────────────────────────────────

def _resolver(nodes: list[dict[str, Any]], edges: list[Edge]) -> Callable[[Any], str]:
    ids = {str(n["id"]) for n in nodes}
    ids |= {str(e["source"]) for e in edges} | {str(e["target"]) for e in edges}
    by_label: dict[str, list[str]] = {}
    for n in nodes:
        label = n.get("label")
        if label is not None:
            by_label.setdefault(str(label).casefold(), []).append(str(n["id"]))

    def resolve(ref: Any) -> str:
        ref = str(ref)
        if ref in ids:
            return ref
        matches = by_label.get(ref.casefold(), [])
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise SensitivityError(
                f"label {ref!r} names {len(matches)} nodes ({', '.join(matches[:5])}); "
                "give the node id instead")
        raise SensitivityError(f"no node with id or label {ref!r}")

    return resolve


def _check_claim(claim: dict[str, Any], resolve: Callable[[Any], str]) -> dict[str, Any]:
    kind = claim.get("kind")
    if kind not in KINDS:
        raise SensitivityError(f"unknown claim kind {kind!r}; use one of {', '.join(KINDS)}")

    def need(field: str) -> Any:
        if claim.get(field) in (None, ""):
            raise SensitivityError(f"claim {kind!r} needs {field!r}")
        return claim[field]

    out: dict[str, Any] = {"kind": kind}
    if kind in ("top_rank", "higher"):
        metric = need("metric")
        if metric not in METRICS:
            raise SensitivityError(f"unknown metric {metric!r}; use one of {', '.join(METRICS)}")
        out["metric"] = metric
        if metric == "brokerage":
            if claim.get("role") in (None, "") or claim.get("group_column") in (None, ""):
                raise SensitivityError("A brokerage claim needs group_column and role.")
            out["role"] = claim["role"]
            out["group_column"] = claim["group_column"]
    if kind in ("top_rank", "cut_node"):
        out["node"] = resolve(need("node"))
    if kind == "top_rank":
        top = need("top")
        if not isinstance(top, int) or isinstance(top, bool) or top < 1:
            raise SensitivityError(f"'top' must be a whole number of at least 1, not {top!r}")
        out["top"] = top
    if kind in ("higher", "connected", "same_group"):
        out["a"] = resolve(need("a"))
        out["b"] = resolve(need("b"))
    if kind == "same_group":
        seeds = claim.get("seeds", DEFAULT_SEEDS)
        if not isinstance(seeds, int) or isinstance(seeds, bool) or seeds < 1:
            raise SensitivityError(f"'seeds' must be a whole number of at least 1, not {seeds!r}")
        out["seeds"] = seeds
    return out


# ── Definitions ──────────────────────────────────────────────────────────────

#: Fields of the edge itself that a type or uncertainty rule may name, when no column has that
#: name: the label, and Gephi's own edge type, which plugin 1.8.0 and later send as `type`.
EDGE_FIELDS = ("label", "type")


def _type_of(edge: dict[str, Any], column: str) -> str:
    attrs = edge.get("attributes") or {}
    if column in attrs:
        return str(attrs[column])
    if column in EDGE_FIELDS and edge.get(column) is not None:
        return str(edge[column])
    return NO_VALUE


def _carries(edge: dict[str, Any], column: str) -> bool:
    return column in (edge.get("attributes") or {}) or (
        column in EDGE_FIELDS and edge.get(column) is not None)


def _as_number(value: Any) -> float | None:
    """A number, or text holding one (a numeric column imported from CSV as text); else None."""
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    if isinstance(value, numbers.Real) and not isinstance(value, bool):
        return float(value)
    return None  # a boolean is a yes or no, not a measure


def _pair_weights(edges: list[Edge], directed: bool) -> list[float]:
    """Each tie's weight as every measure here reads it: the combined weight of all the ties
    between its two nodes (both ways round when the graph is undirected), as _collapse adds them."""
    def pair(e: Edge) -> tuple[str, ...]:
        ends = (str(e["source"]), str(e["target"]))
        return ends if directed else tuple(sorted(ends))
    combined: defaultdict[tuple[str, ...], float] = defaultdict(float)
    for e in edges:
        combined[pair(e)] += float(e.get("weight", 1.0))
    return [combined[pair(e)] for e in edges]


def _weight_cuts(pair_weights: list[float], given: list[float] | None,
                 notes: list[str]) -> list[float]:
    if given:
        return sorted({float(c) for c in given})
    weights = sorted(pair_weights)
    if not _heavier(weights[-1], weights[0]):
        notes.append(f"every tie has weight {_num(weights[0])}, so no weight cut applies")
        return []
    # Drop the ties at the lowest weight, then the ties below the median. The first always drops
    # something when weights vary, even when most ties sit at the minimum and the median is the
    # minimum too (a heavy-tailed or repeated-tie network).
    above_min = min(w for w in weights if _heavier(w, weights[0]))
    median = weights[len(weights) // 2]
    return [above_min] + ([median] if _heavier(median, above_min) else [])


def _uncertain_rule(edges: list[Edge], rule: dict[str, Any]
                    ) -> tuple[str, Callable[[Edge], bool | None]]:
    column = rule.get("column")
    if not column:
        raise SensitivityError("the uncertainty rule needs a 'column'")
    if not any(_carries(e, column) for e in edges):
        raise SensitivityError(f"no edge carries a {column!r} value; check the column name "
                               "with gephi_get_columns")
    if rule.get("values"):
        texts = {str(v).casefold() for v in rule["values"]}
        nums = {n for n in map(_as_number, rule["values"]) if n is not None}
        name = f"without uncertain ties ({column} in {', '.join(map(str, rule['values']))})"

        def is_uncertain(e: Edge) -> bool | None:
            if not _carries(e, column):
                return None
            attrs = e.get("attributes") or {}
            raw = attrs[column] if column in attrs else e.get(column)
            number = _as_number(raw)
            # Gephi sends a Double column's 0 as 0.0, so a number matches a number.
            return (str(raw).casefold() in texts
                    or (number is not None and any(_same(number, n) for n in nums)))
        return name, is_uncertain
    if rule.get("below") is not None:
        below = float(rule["below"])
        name = f"without uncertain ties ({column} < {_num(below)})"

        def is_below(e: Edge) -> bool | None:
            value = _as_number((e.get("attributes") or {}).get(column))
            return None if value is None else value < below
        if all(is_below(e) is None for e in edges):
            raise SensitivityError(f"no edge has a number in {column!r}, so a threshold cannot "
                                   "apply; use 'values' for a text column")
        return name, is_below
    raise SensitivityError("the uncertainty rule needs 'values' (the values that mark a tie as "
                           "uncertain) or 'below' (a threshold on a numeric column)")


def _definitions(edges: list[Edge], *, directed: bool, drop_weight_below: list[float] | None,
                 uncertain: dict[str, Any] | None, type_column: str | None, max_types: int,
                 notes: list[str]) -> list[Definition]:
    """(name, family, kept edge indexes, extra fields) for every definition, the full graph first."""
    everything = frozenset(range(len(edges)))
    defs: list[Definition] = [
        ("all ties", "full", everything, {})]

    # A cut reads the weight between two nodes, all their parallel ties added, since that is
    # the weight every measure here uses; cut tie by tie, two ties of weight 1 would fall below
    # a cut at 2 that the pair they make clears.
    pair_weights = _pair_weights(edges, directed)

    def by_weight(cut: float) -> None:
        keep = frozenset(i for i, w in enumerate(pair_weights) if not _heavier(cut, w))
        defs.append((f"weight >= {_num(cut)}", "weight", keep, {}))

    # Cuts the person named come first. Automatic cuts come last, so when one keeps the same
    # ties as a definition the person asked for, theirs is the one listed.
    cuts = _weight_cuts(pair_weights, drop_weight_below, notes)
    if drop_weight_below:
        for cut in cuts:
            by_weight(cut)

    if uncertain is not None:
        name, test = _uncertain_rule(edges, uncertain)
        verdicts = [test(e) for e in edges]
        keep = frozenset(i for i, v in enumerate(verdicts) if not v)
        defs.append((name, "uncertain", keep,
                     {"edges_without_value": sum(v is None for v in verdicts)}))

    if type_column is not None:
        if not any(_carries(e, type_column) for e in edges):
            if type_column == "type":
                raise SensitivityError(
                    "no edge carries a type: Gephi's own edge type is sent by the Gephi AI plugin "
                    "from 1.8.0 (update it in Gephi's Tools > Plugins), and edges added without "
                    "edge_type have none; a type kept in a column is read by that column's name")
            raise SensitivityError(f"no edge carries a {type_column!r} value; check the column "
                                   "name with gephi_get_columns, or use 'label' or 'type'")
        counts = Counter(_type_of(e, type_column) for e in edges)
        if len(counts) < 2:
            notes.append(f"every tie has one value of {type_column!r}, so there are no edge types "
                         "to compare")
        else:
            ranked = [t for t, _ in counts.most_common()]
            checked, skipped = ranked[:max_types], ranked[max_types:]
            if skipped:
                notes.append(f"{len(skipped)} more edge types not checked one by one: "
                             f"{', '.join(skipped)}")
            for t in checked:
                keep = frozenset(i for i, e in enumerate(edges) if _type_of(e, type_column) == t)
                defs.append((f"only {type_column} = {t}", "type_only", keep, {}))
            for t in checked:
                keep = frozenset(i for i, e in enumerate(edges) if _type_of(e, type_column) != t)
                defs.append((f"without {type_column} = {t}", "type_without", keep, {}))

    if not drop_weight_below:
        for cut in cuts:
            by_weight(cut)

    used: list[Definition] = []
    seen: dict[frozenset[int], str] = {}
    for name, family, keep, extra in defs:
        if family != "full" and not keep:
            notes.append(f"{name} drops every tie, so it is not used")
        elif family != "full" and keep == everything:
            notes.append(f"{name} drops no tie, so it is not used")
        elif keep in seen:
            notes.append(f"{name} keeps the same ties as {seen[keep]}, so it is listed once")
        else:
            seen[keep] = name
            used.append((name, family, keep, extra))
    return used


# ── Measurement ──────────────────────────────────────────────────────────────

class _Graphs:
    """The graphs one edge definition is measured on, each built when a measure first asks for
    it: on a large graph, building one costs as much as measuring it."""

    def __init__(self, node_ids: list[str], edges: list[Edge], keep: frozenset[int],
                 directed: bool) -> None:
        self.directed = directed
        self._args = (node_ids, edges, keep, directed)

    @cached_property
    def multi(self) -> nx.MultiGraph:
        """Every kept tie, repeats and self-loops included."""
        node_ids, edges, keep, directed = self._args
        multi = nx.MultiDiGraph() if directed else nx.MultiGraph()
        multi.add_nodes_from(node_ids)
        for i in sorted(keep):
            e = edges[i]
            multi.add_edge(str(e["source"]), str(e["target"]), weight=float(e.get("weight", 1.0)))
        return multi

    @cached_property
    def simple(self) -> nx.Graph:
        """One weighted tie per pair."""
        return _collapse(self.multi, nx.DiGraph() if self.directed else nx.Graph())

    @cached_property
    def undirected(self) -> nx.Graph:
        """One weighted tie per pair of nodes, whichever way the ties between them point."""
        return _collapse(self.multi, nx.Graph()) if self.directed else self.simple

    @cached_property
    def plain(self) -> nx.Graph:
        """One tie per pair, without weights or self-loops: what constraint, effective size and
        the brokerage roles are measured on."""
        node_ids, edges, keep, directed = self._args
        plain = nx.DiGraph() if directed else nx.Graph()
        plain.add_nodes_from(node_ids)
        pairs = ((str(edges[i]["source"]), str(edges[i]["target"])) for i in sorted(keep))
        plain.add_edges_from((s, t) for s, t in pairs if s != t)
        return plain


def _in_order(g: nx.Graph) -> nx.Graph:
    """The same undirected graph with its ties added in sorted order.

    Louvain breaks its draws by the order it meets nodes and ties, so without this the verdict
    could follow the order Gephi listed them in. Sums of the same weights in another order can
    differ in the last digit, which would do the same.
    """
    ordered = nx.Graph()
    ordered.add_nodes_from(sorted(g))
    ordered.add_weighted_edges_from(sorted(
        (min(u, v), max(u, v), float(f"{w:.12g}")) for u, v, w in g.edges(data="weight")))
    return ordered


def _collapse(multi: nx.MultiGraph, simple: nx.Graph) -> nx.Graph:
    """One edge per pair, weights added: parallel ties, and on an undirected target both
    directions of a two-way tie, count once with their combined weight."""
    simple.add_nodes_from(multi.nodes)
    for u, v, w in multi.edges(data="weight"):
        if simple.has_edge(u, v):
            simple[u][v]["weight"] += w
        else:
            simple.add_edge(u, v, weight=w)
    return simple


def _metric(claim: dict[str, Any], graphs: _Graphs, groups: dict[str, Any]
            ) -> dict[str, float | None]:
    name = claim["metric"]
    if name == "degree":
        return dict(graphs.multi.degree())
    if name == "weighted_degree":
        return dict(graphs.multi.degree(weight="weight"))
    if name == "betweenness":
        return nx.betweenness_centrality(graphs.simple, normalized=False)
    plain = graphs.plain
    if name in ("effective_size", "constraint"):
        holes = brokerage.holes(plain, weighted=False, measures=(name,))
        return {n: v[name] for n, v in holes.items()}
    try:
        counts = brokerage.roles(plain, groups, column=f"column {claim['group_column']}")["counts"]
    except brokerage.BrokerageError as refused:
        raise SensitivityError(str(refused)) from refused
    return {n: counts[n][claim["role"]] if n in counts else None for n in plain}


def _rank_key(metric: str, value: float | None) -> float:
    """Larger ranks higher. Constraint is reversed; a node with no value ranks below all."""
    if value is None:
        return -math.inf
    return -value if metric in LOWER_IS_HIGHER else value


def _measure(claim: dict[str, Any], graphs: _Graphs, groups: dict[str, Any]) -> dict[str, Any]:
    kind = claim["kind"]
    if kind == "top_rank":
        values = _metric(claim, graphs, groups)
        mine = values[claim["node"]]
        if mine is None:
            # No value (no ties, or no group): the node is not ranked, so it is in no top k.
            return {"holds": False, "value": None, "rank": None, "tied_with": 0}
        keys = [_rank_key(claim["metric"], v) for v in values.values()]
        key = _rank_key(claim["metric"], mine)
        rank = 1 + sum(1 for k in keys if _above(k, key))
        # Holds only if the node is in the top k even when ties are counted against it: when
        # every node scores 0, none of them is "the" top node.
        at_or_above = sum(1 for k in keys if not _above(key, k))
        return {"holds": at_or_above <= claim["top"], "value": mine, "rank": rank,
                "tied_with": at_or_above - rank}
    if kind == "higher":
        values = _metric(claim, graphs, groups)
        a, b = values[claim["a"]], values[claim["b"]]
        holds = a is not None and _above(_rank_key(claim["metric"], a),
                                         _rank_key(claim["metric"], b))
        return {"holds": holds, "values": {claim["a"]: a, claim["b"]: b}}
    undirected = graphs.undirected
    if kind == "connected":
        return {"holds": nx.has_path(undirected, claim["a"], claim["b"])}
    if kind == "cut_node":
        node = claim["node"]
        return {"holds": node in set(nx.articulation_points(undirected)),
                "degree": graphs.multi.degree(node)}
    seeds = claim["seeds"]
    ordered = _in_order(undirected)
    together = 0
    for seed in range(seeds):
        # networkx's louvain_communities(ordered, weight="weight", seed=seed), found faster.
        found = chance._louvain(ordered, random.Random(seed))
        # Louvain places every node in exactly one group.
        together += claim["b"] in next(g for g in found if claim["a"] in g)
    return {"holds": together * 2 > seeds, "together_in": f"{together} of {seeds} seeds",
            "seeds_split": 0 < together < seeds}


def _summary(variants: list[dict[str, Any]]) -> dict[str, Any]:
    full = variants[0]["holds"]
    held = [v["name"] for v in variants if v["holds"]]
    broke = [v["name"] for v in variants if not v["holds"]]
    k, n = len(held), len(variants)
    split = [v["name"] for v in variants if v.get("seeds_split")]
    if not full:
        sentence = (f"The claim does not hold on the full graph; it holds in {k} of {n} edge "
                    "definitions.")
    elif not broke:
        sentence = f"Holds in every edge definition tested ({k} of {n})."
    else:
        sentence = f"Holds in {k} of {n} edge definitions; breaks with: {'; '.join(broke)}."
    if split:
        # A split across seeds is the algorithm's noise, not the definition's effect: a row
        # that moves from 3 of 5 seeds to 2 of 5 has not shown the claim depends on the ties.
        sentence += (f" Louvain seeds disagreed in: {'; '.join(split)}; a verdict there is the "
                     "majority of a split, not a firm result.")
    return {"holds_on_full_graph": full, "holds_in": k, "out_of": n,
            "breaks_in": broke, "seeds_split_in": split, "sentence": sentence}


def run(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], claim: dict[str, Any], *,
        directed: bool, drop_weight_below: list[float] | None = None,
        uncertain: dict[str, Any] | None = None, type_column: str | None = None,
        max_types: int = MAX_TYPES, groups: dict[str, Any] | None = None,
        betweenness_node_cap: int = BETWEENNESS_NODE_CAP,
        brokerage_edge_cap: int = BROKERAGE_EDGE_CAP) -> dict[str, Any]:
    """Measure `claim` under every edge definition and report where it holds.

    nodes: [{"id", "label"?}]; edges: [{"source", "target", "weight"?, "label"?, "attributes"?}],
    as Gephi's /graph/nodes and /graph/edges return them. groups maps node id to the value of a
    brokerage claim's group column. Raises SensitivityError for a request that cannot be
    answered as asked.
    """
    if not edges:
        raise SensitivityError("the graph has no edges, so there is no edge definition to vary")
    resolve = _resolver(nodes, edges)
    checked = _check_claim(claim, resolve)
    node_ids = sorted({str(n["id"]) for n in nodes}
                      | {str(e["source"]) for e in edges} | {str(e["target"]) for e in edges})
    if checked.get("metric") == "betweenness" and len(node_ids) > betweenness_node_cap:
        raise SensitivityError(
            f"exact betweenness on {len(node_ids)} nodes, once per edge definition, is past the "
            f"{betweenness_node_cap}-node limit; use degree, or check the claim on a subgraph "
            "(an ego network or one component)")
    if checked.get("metric") in BROKERAGE_METRICS and len(edges) > brokerage_edge_cap:
        raise SensitivityError(
            f"{checked['metric']} on {len(edges)} edges, once per edge definition, is past the "
            f"{brokerage_edge_cap:,}-edge limit; check the claim on a subgraph (an ego network "
            "or one component)")
    if checked.get("metric") == "brokerage":
        roles = [*(brokerage.ROLES_DIRECTED if directed else brokerage.ROLES_UNDIRECTED),
                 "total"]
        if checked["role"] not in roles:
            kind = "a directed" if directed else "an undirected"
            raise SensitivityError(f"unknown role {checked['role']!r} for {kind} graph; use one "
                                   f"of {', '.join(roles)}")

    notes: list[str] = []
    variants = []
    for name, family, keep, extra in _definitions(
            edges, directed=directed, drop_weight_below=drop_weight_below, uncertain=uncertain,
            type_column=type_column, max_types=max_types, notes=notes):
        graphs = _Graphs(node_ids, edges, keep, directed)
        variants.append({"name": name, "family": family, "edges_kept": len(keep),
                         "edges_dropped": len(edges) - len(keep), **extra,
                         **_measure(checked, graphs, groups or {})})
    return {"claim": checked,
            "graph": {"nodes": len(node_ids), "edges": len(edges), "directed": directed},
            "variants": variants, "summary": _summary(variants), "notes": notes}
