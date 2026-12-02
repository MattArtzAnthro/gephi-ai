# Design Document

## Overview

One new tool, `gephi_brokerage`, computed in the server from one read of the whole graph:

```
gephi_brokerage(group_column=None, weighted=False, top=10, write_columns=False, overwrite=False)
```

- Structural holes, always: each node's Burt constraint and effective size, from networkx [R1].
- Brokerage roles, when `group_column` names a node column of groups: each node's count of
  open two-step paths in each Gould-Fernandez role [R2].
- Optionally, one node column per measure written back to Gephi for sizing and colouring [R3].

A new module, `brokerage.py`, holds the measures so they can be tested without Gephi. The tool
reads the graph with the `_read_whole_graph` helper that the edge-sensitivity and chance tools
share, so a partial read is refused in one place [R3.4]. `gephi_edge_sensitivity` gains the
measures as metrics, so a broker claim can be tested across tie definitions [R4.1-R4.3].

Key decisions:
- **networkx is the reference for constraint; Burt's definition for effective size.**
  `constraint` is called directly. Effective size is computed on sparse matrices: networkx's
  all-nodes path fills a table of every pair of nodes, which at 50,000 nodes is 20 GB, and in
  networkx 3.7 it scales a contact's tie to a third party by the third party's strongest tie,
  not the contact's, which departs from Burt on weighted or directed graphs. The tool scales by
  the contact's strongest tie, as networkx does asked one node at a time. Two rules differ from
  that one-node path, and the tool keeps Burt's: incoming ties count, so a directed node with
  only incoming ties has a measure, and a weight-0 tie is not a contact. The tests hold
  constraint to networkx and effective size to a loop written from Burt's definition, itself
  checked against networkx's one-node path and a hand count, within 1e-9 on random graphs,
  directed and undirected, weighted and unweighted, with isolates [R1.1 to R1.3], and guard the
  graph that is passed in (repeated ties merged, self-loops dropped, weights carried).
- **Repeated ties merge, weights add.** Gephi can hold several edges between one pair; constraint
  is defined on one tie per pair, so repeated ties become one tie whose weight is their sum, the
  way Gephi merges them on import. Self-loops are dropped. Both are counted and reported.
- **Roles are counted from neighbour pairs, not from all triples.** For each broker v, every
  in-neighbour a and out-neighbour c with a != c and no tie a -> c is one open path. The cost is
  the sum over nodes of in-degree times out-degree, far inside 30 seconds for 2,000 nodes and
  10,000 edges [R2.6].
- **Undirected graphs merge two roles.** With no direction, "carries its group's ties out" and
  "controls what enters its group" are the same path read both ways, so they are reported as one
  role, `representative_or_gatekeeper`, and each unordered pair {a, c} counts once [R2.3].
- **Columns are written only on request, and never over an existing column without
  `overwrite`** [R3.2, R3.3]. Undefined values (an isolate's constraint) are left empty, never 0.

## Architecture

```mermaid
flowchart LR
  T[gephi_brokerage] --> R[_read_whole_graph]
  E[gephi_edge_sensitivity] --> R
  R -->|GET /graph/nodes, GET /graph/edges| G[(Gephi plugin)]
  T --> H[brokerage.holes]
  T --> B[brokerage.roles]
  E --> H
  E --> B
  T -->|only when write_columns| W[GET /graph/columns, POST /graph/nodes/attributes]
  T --> L[(LEDGER analyses)]
```

## Components and Interfaces

### `mcp-server/brokerage.py` (new)

```python
class BrokerageError(ValueError): ...

ROLES_DIRECTED = ("coordinator", "itinerant", "representative", "gatekeeper", "liaison")
ROLES_UNDIRECTED = ("coordinator", "itinerant", "representative_or_gatekeeper", "liaison")
TOP = 10

def build_graph(node_ids, edges, directed) -> tuple[nx.Graph | nx.DiGraph, dict]
    """One tie per pair, weights summed; returns {"self_loops", "repeated_ties"} too."""

def holes(graph, *, weighted: bool) -> dict[str, dict[str, float | None]]
    """{node: {"constraint", "effective_size"}}; None for a node with no ties [R1.4]."""

def lowest_constraint(values, top: int) -> list[dict]       # [R1.5]

def roles(graph, groups: dict[str, Any]) -> dict
    """{"counts": {node: {role: n, "total": n}}, "left_out": n, "roles": [...]} [R2.1-R2.4]"""

def top_per_role(counts, roles, top: int) -> dict[str, list[dict]]   # [R2.5]
```

Role of an open path a -> v -> c, from the groups g(a), g(v), g(c):

| Role | Groups |
|---|---|
| coordinator | g(a) = g(v) = g(c) |
| itinerant | g(a) = g(c) != g(v) |
| representative | g(a) = g(v) != g(c) |
| gatekeeper | g(v) = g(c) != g(a) |
| liaison | all three differ |

A path with no group value at a, v or c is left out and counted [R2.4]. Groups are compared as
text, so `1` and `1.0` from a numeric column are kept distinct only if Gephi sends them so.

### Tool (in `gephi_mcp.py`)

1. Check `top` (1 to 1,000).
2. Read the graph: `_read_whole_graph(columns="label" or group_column, BROKERAGE_MAX_EDGES)`.
   `BROKERAGE_MAX_EDGES = 100_000`; above it the tool refuses, naming the limit.
3. Build the graph, run `holes` (and `roles` when a group column is named) in a worker thread.
4. With `write_columns`: read the node columns (`GET /graph/columns`); refuse if any target
   column exists and `overwrite` is false, naming each; otherwise send the values in one
   `POST /graph/nodes/attributes`, leaving undefined values out [R3.1-R3.3].
5. Record the run in the ledger [R4.5].

Column names: `constraint`, `effective_size`, and per role `broker_<role>` plus `broker_total`.

The tool is listed read-only only when nothing is written; since an annotation is static, it is
annotated as a write tool (not destructive), and the docstring says it reads unless
`write_columns` is set.

### `edge_sensitivity.py`

`METRICS` gains `effective_size` and `constraint` [R4.1, R4.2], and a claim may name a role as
`{"metric": "brokerage", "role": "<role>", "group_column": "<column>"}` [R4.3]. `_metric`
computes each on the variant graph; a `LOWER_IS_HIGHER = {"constraint"}` set reverses the ranking
for constraint. The edge-sensitivity tool asks for the group column in its node read when a
claim names one.

### Ledger and docs

`_ANALYSES` gains `brokerage`, recorded with the measures run, the group column, `weighted`, and
`columns_written` [R4.5]. The claim-verifier agent, the Codex verify-claim skill, both
`claim-verification.md` copies and both SKILL.md files route broker claims to `gephi_brokerage`
and say betweenness alone does not show brokerage between groups [R4.4]. Both `tool-reference.md`
copies document the tool [R4.6].

## Data Models

| Item | Shape |
|---|---|
| result | `{success, graph: {nodes, ties, directed}, weighted, holes: {node: {constraint, effective_size}}, lowest_constraint: [{id, label, constraint, effective_size}], roles?: {node: {role: n, total}}, top_per_role?: {role: [{id, label, count}]}, role_names?, group_column?, left_out_paths?, set_aside, columns_written, notes}` |
| ledger entry | `{operation: "brokerage", measures, group_column, weighted, columns_written}` |

## State and Invariants

- No request other than GET reaches Gephi unless `write_columns` is true [R3.2].
- An existing column is never overwritten without `overwrite` [R3.3].
- A result describes the whole graph, or there is no result [R3.4].
- An isolate's constraint and effective size are never 0 [R1.4].
- No counted path has a tie between its ends, or the same node at both ends [R2.2].

## Error Handling

| Criterion | Condition | User sees |
|---|---|---|
| R3.3 | a target column exists, no `overwrite` | "Columns constraint, effective_size already exist. Pass overwrite=true to replace them, or leave write_columns off." |
| R3.4 | partial read | the shared whole-graph message |
| — | over the edge limit | "The graph has N edges; this measure handles up to M. Measure a component or an ego network in its own workspace." |
| R2.4 | no node has a group value | "No node has a value in column X. Check the column name with gephi_get_columns." |
| — | `top` out of range | "top must be between 1 and 1,000." |
| — | edge-sensitivity role claim with no group column | "A brokerage claim needs group_column and role." |

## Testing Strategy

The spec marker is `Spec: specs/brokerage`. Unit tests use networkx as the reference for
structural holes, hand-counted small graphs for roles, and an independent brute-force count over
all ordered triples as a second reference for roles. Tool tests use a Recorder double of the
plugin's endpoints.

| Criterion | Layer | What the test checks |
|---|---|---|
| R1.1 | unit | constraint equals networkx's within 1e-9, directed and undirected |
| R1.2 | unit | effective size equals Burt's definition within 1e-9: a written-out reference, networkx's one-node path, and a hand count |
| R1.3 | unit | weighted equals networkx with `weight="weight"`; repeated ties sum their weights |
| R1.4 | unit | an isolate gets None for both |
| R1.5 | unit | lowest constraint first, `top` long, default 10 |
| R2.1 | unit | hand-counted roles on a small directed graph with three groups |
| R2.2 | unit (property) | on random graphs, counts equal a brute force that skips closed and degenerate paths |
| R2.3 | unit | undirected: one merged role, each pair once |
| R2.4 | unit | a node with no group: its paths left out and counted |
| R2.5 | unit | per-node totals and top per role |
| R2.6 | unit | 2,000 nodes and 10,000 edges within 30 s |
| R3.1 | unit (tool) | write_columns sends one batch holding the reported values |
| R3.2 | unit (tool) | without write_columns every request is a GET |
| R3.3 | unit (tool) | an existing column is refused by name; `overwrite` replaces it |
| R3.4 | unit (tool) | a short node or edge read is refused |
| R4.1 | unit | effective_size claim ranks highest first |
| R4.2 | unit | constraint claim ranks lowest first |
| R4.3 | unit | a role claim ranks by that role's count in each tie definition |
| R4.4 | unit (docs) | the agent's tool list and both claim-verification copies route broker claims here |
| R4.5 | unit (tool) | the receipt entry holds measures, group column and columns_written |
| R4.6 | unit (docs) | the tool and each parameter appear in both tool-reference copies |

A live run in a second Gephi checks the tool, including a column write, against the real plugin
before release.
