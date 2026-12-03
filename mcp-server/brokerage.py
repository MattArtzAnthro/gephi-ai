"""Who brokers: structural holes and Gould-Fernandez brokerage roles.

Betweenness counts shortest paths through a node; it says nothing about whether the node's
contacts are otherwise unconnected, or which groups it joins. Burt's constraint and effective
size measure the first: how far a node's contacts are tied to each other. Gould and Fernandez's
roles measure the second: for each open two-step path a -> v -> c (a and c not tied), which groups
a, v and c belong to.
"""

from __future__ import annotations

import math
from typing import Any

import networkx as nx
import numpy as np
from scipy import sparse

#: Rows listed per ranking unless the caller asks for another number.
TOP = 10


class BrokerageError(ValueError):
    """A measurement that cannot be made as asked; the message says why."""


def build_graph(node_ids: list[Any], edges: list[dict[str, Any]], directed: bool
                ) -> tuple[nx.Graph, dict[str, int]]:
    """One tie per pair with the weights of repeated ties added, and self-loops dropped.

    Constraint is defined on one tie per pair, so repeated ties merge the way Gephi merges them
    on import. A directed tie each way is two ties, not a repeat.
    """
    g: nx.Graph = nx.DiGraph() if directed else nx.Graph()
    g.add_nodes_from(str(n) for n in node_ids)
    loops = repeats = 0
    for e in edges:
        s, t = str(e["source"]), str(e["target"])
        weight = 1.0 if e.get("weight") is None else float(e["weight"])
        if s == t:
            loops += 1
        elif g.has_edge(s, t):
            repeats += 1
            g[s][t]["weight"] += weight
        else:
            g.add_edge(s, t, weight=weight)
    return g, {"self_loops": loops, "repeated_ties": repeats}


def _defined(value: float) -> float | None:
    return None if value is None or math.isnan(value) else float(value)


HOLE_MEASURES = ("constraint", "effective_size")


def holes(g: nx.Graph, *, weighted: bool, measures: tuple[str, ...] = HOLE_MEASURES
          ) -> dict[str, dict[str, float | None]]:
    """Each node's Burt constraint (networkx's) and effective size (Burt's); None for a
    node with no ties, where both are undefined (never 0). `measures` names the ones wanted, for
    a caller that needs one of them and not the cost of both."""
    weight = "weight" if weighted else None
    if weighted:
        # Both measures are built from shares of a node's tie strength, which a negative or
        # non-finite weight takes outside 0 to 1.
        for s, t, w in g.edges(data="weight"):
            if not math.isfinite(w) or w < 0:
                raise BrokerageError(
                    f"The tie {s} to {t} has weight {w:g}. Weighted constraint and effective "
                    "size read a weight as tie strength, which needs weights of zero or more. "
                    "Use weighted=false to measure the ties without their weights.")
    compute = {"constraint": nx.constraint, "effective_size": _effective_size}
    found = {name: compute[name](g, weight=weight) for name in measures}
    return {n: {name: _defined(found[name][n]) for name in measures} for n in g}


def _effective_size(g: nx.Graph, weight: str | None) -> dict[str, float]:
    """Burt's effective size for every node, on sparse matrices.

    On mutual weights (a tie's weight plus its reverse's): a node's contacts, less each
    contact's redundancy, the sum over third parties of the node's share of weight on the third
    party times the contact's weight on it over the contact's own strongest tie. This is what
    networkx's effective_size gives asked one node at a time; asked for every node at once,
    networkx 3.7 scales by the third party's strongest tie instead, which differs on weighted or
    directed graphs. A contact needs positive tie strength, and incoming ties count, so a
    directed node with only incoming ties has a measure. Only the contacts' cells of the
    nodes-by-nodes product are kept, so memory grows with the ties and not with the square of
    the nodes.
    """
    mutual = nx.adjacency_matrix(g, weight=weight)
    mutual = (mutual + mutual.T).tocsr().astype(float)
    total = mutual.sum(axis=1)
    largest = mutual.max(axis=1).toarray().ravel()
    by_total = sparse.diags_array(_inverse(total)) @ mutual
    by_largest = sparse.diags_array(_inverse(largest)) @ mutual
    contact = by_total > 0
    redundancy = (by_total @ by_largest.T).multiply(contact).sum(axis=1)
    size = contact.sum(axis=1) - redundancy
    # No measure for a node with no ties but to itself, as in networkx.
    size[total - mutual.diagonal() == 0] = np.nan
    return dict(zip(g, size.tolist(), strict=True))


def _inverse(x: np.ndarray) -> np.ndarray:
    """1 / x, and 0 where x is 0 (a node with no ties has no weights to divide)."""
    return np.divide(1.0, x, out=np.zeros(len(x)), where=x != 0)


def lowest_constraint(values: dict[str, dict[str, float | None]], top: int
                      ) -> list[dict[str, Any]]:
    """The nodes whose contacts are least tied to each other, lowest constraint first."""
    rows = [{"id": n, **v} for n, v in values.items() if v["constraint"] is not None]
    rows.sort(key=lambda row: (row["constraint"], row["id"]))
    return rows[:top]


# ─── Gould-Fernandez roles ────────────────────────────────────────────────────

ROLES_DIRECTED = ("coordinator", "itinerant", "representative", "gatekeeper", "liaison")
#: Without direction, carrying a group's ties out and controlling what enters it are one path read
#: both ways, so the two roles are one.
ROLES_UNDIRECTED = ("coordinator", "itinerant", "representative_or_gatekeeper", "liaison")


def _role(ga: str, gv: str, gc: str, directed: bool) -> str:
    if ga == gv == gc:
        return "coordinator"
    if ga == gc:
        return "itinerant"
    if ga == gv:
        return "representative" if directed else "representative_or_gatekeeper"
    if gv == gc:
        return "gatekeeper" if directed else "representative_or_gatekeeper"
    return "liaison"


def _group(value: Any) -> str | None:
    text = None if value is None else str(value).strip()
    return text or None


def roles(g: nx.Graph, groups: dict[str, Any], *, column: str = "the column"
          ) -> dict[str, Any]:
    """Each node's count of open two-step paths a -> v -> c in each role.

    A path is open when a and c are different nodes and not tied (a -> c, when directed).
    Undirected, each pair {a, c} counts once per broker. A path with no group at a, v or c is
    left out and counted. Nodes with no group have no row.
    """
    group = {n: _group(groups.get(n)) for n in g}
    if not any(group.values()):
        raise BrokerageError(f"No node has a value in {column}. Check the column name with "
                             "gephi_get_columns.")
    directed = g.is_directed()
    names = ROLES_DIRECTED if directed else ROLES_UNDIRECTED
    counts = {n: dict.fromkeys(names, 0) for n in g if group[n]}
    left_out = 0
    for v in g:
        if directed:
            sources, targets = list(g.predecessors(v)), list(g.successors(v))
        else:
            sources = targets = list(g.neighbors(v))
        for a in sources:
            for c in targets:
                if a == c or (not directed and a > c) or g.has_edge(a, c):
                    continue
                ga, gv, gc = group[a], group[v], group[c]
                if ga is None or gv is None or gc is None:
                    left_out += 1
                    continue
                counts[v][_role(ga, gv, gc, directed)] += 1
    for row in counts.values():
        row["total"] = sum(row.values())
    return {"counts": counts, "roles": list(names), "left_out": left_out}


def top_per_role(counts: dict[str, dict[str, int]], names: list[str], top: int
                 ) -> dict[str, list[dict[str, Any]]]:
    """For each role and for the total, the nodes with the most paths, highest first; nodes
    with none in a role are not listed for it."""
    out = {}
    for role in [*names, "total"]:
        rows = sorted(((n, row[role]) for n, row in counts.items() if row[role] > 0),
                      key=lambda item: (-item[1], item[0]))
        out[role] = [{"id": n, "count": c} for n, c in rows[:top]]
    return out
