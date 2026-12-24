# Design Document

## Overview

Two read-only tools, computed in the server from one read of the whole graph:

- `gephi_group_mixing(column, numeric=False, permutations=1000, seed=None)`: the E-I index, overall
  and per group, plus assortativity. Each whole-graph measure is compared with the same measure
  after shuffling the group labels across nodes [R1, R2].
- `gephi_compare_to_random(rewirings=100, seed=None)`: average clustering and Louvain modularity
  compared with graphs rewired so that every node keeps its degree [R3].

A new module, `chance.py`, holds the statistics, so they can be tested without Gephi. It uses
networkx for the graph and as the reference, numpy for the label shuffles, and scipy's sparse
matrices for clustering and numeric assortativity. All three are already runtime dependencies.
Louvain is networkx's, run on numbered nodes in lists instead of networkx's graph objects; the
tests hold it to networkx for the same seed (the same communities, the same modularity within
1e-9, the same draws from the random generator). The rewiring chain is described below. The
mixing comparison reads nodes and ties in the graph's own order, never a set's, so a seed gives
the same result in every Python process. The tools reuse the whole-graph read that
`gephi_edge_sensitivity` already performs. That read moves into a shared helper,
`_read_whole_graph`, so the refusal of a partial read [R4.2] is written once.

Key decisions:
- **Shuffles are vectorised.** The ties are fixed, so each shuffle only relabels the two ends of
  each tie. With the ends as numpy index arrays, a shuffle costs one permutation and a few array
  operations, and 10,000 shuffles of a 10,000-tie graph take well under a second.
- **Observed values come from the same code as the shuffles.** The observed E-I index and
  assortativity are computed by the vectorised functions, and the tests hold those to networkx's
  own functions within 1e-9 [R1.3, R1.4]. Any error in the vectorised version therefore shows up
  as a mismatch with networkx.
- **Rewired graphs form one chain.** The first rewired graph comes after a burn-in of 10 × E swap
  attempts, and each later one after another E attempts from the one before. This is the standard
  way to sample degree-preserving graphs, and it meets the 60-second budget [R3.7], where 10 × E
  fresh attempts per graph would not. An attempt draws two ties and trades their ends (undirected:
  u-v, x-y become u-x, v-y, each tie read in a random direction; directed: u -> v, x -> y become
  u -> y, x -> v), and is refused when it would make a self-loop or a repeated tie [R3.3]; in- and
  out-degrees are kept [R3.2]. A refused attempt leaves the graph as it was and still counts:
  counting only accepted swaps would weight each graph by how many swaps it allows, and draw a
  biased sample. The directed move needs no directed path of three steps, so a two-mode graph
  (people to organisations) can be rewired. A graph where no burn-in attempt succeeds is refused.
- **The share is never 0.** It is reported as (k + 1) / (n + 1), where k counts the chance results
  at least as extreme as the observed one [R2.3].

## Architecture

```mermaid
flowchart LR
  T1[gephi_group_mixing] --> R[_read_whole_graph]
  T2[gephi_compare_to_random] --> R
  E[gephi_edge_sensitivity] --> R
  R -->|GET /graph/nodes, GET /graph/edges| G[(Gephi plugin)]
  T1 --> C1[chance.mixing]
  T2 --> C2[chance.structure]
  C1 --> L[(LEDGER analyses)]
  C2 --> L
```

Only GET requests reach Gephi [R4.1].

## Components and Interfaces

### `mcp-server/chance.py` (new)

```python
class ChanceError(ValueError): ...

def simple_graph(node_ids, edges, directed) -> tuple[nx.Graph | nx.DiGraph, dict]
    """A simple graph, with self-loops and repeated ties set aside and counted [R4.3]."""

def mixing(graph, values: dict[str, Any], *, numeric: bool, permutations: int,
           seed: int) -> dict
def structure(graph, *, rewirings: int, seed: int) -> dict
```

`mixing` drops nodes with no value, and the ties touching them, and counts both [R1.5]. It refuses
fewer than two groups, or fewer than two distinct numbers [R1.6], and a numeric column holding
something that is not a number. It returns:
- `observed`: `ei` and `assortativity` (categorical), or `assortativity` (numeric);
- `groups`: per-group E-I, internal and external tie counts, and size [R1.2];
- `chance`: per measure `{observed, mean, low, high, share, compared}` [R2.2, R2.3];
- `left_out`: the counts of nodes and ties with no value.

`structure` returns `chance` entries for `clustering` and `modularity` [R3.4, R3.5], plus the
number of swaps made.

Defaults and bounds live in the module: `PERMUTATIONS = 1000` (100 to 10,000) [R2.4] and
`REWIRINGS = 100` (20 to 1,000) [R3.6]. A seed is always used and reported: when none is given,
one is drawn and returned, so any run can be repeated [R2.5].

### Tools (in `gephi_mcp.py`)

Each tool:
1. checks its bounds;
2. reads the graph with `_read_whole_graph(node_columns=[column] or [])`;
3. refuses above the edge limit [R4.4]: `CHANCE_MAX_EDGES = 200_000` for mixing,
   `STRUCTURE_MAX_EDGES = 20_000` for rewiring, the size at which 100 rewirings stay near a minute;
4. builds the simple graph, runs the module, and adds the reporting sentence [R5.1, R5.2];
5. records the run in the ledger [R5.3].

A group value is found on a node by the column's id or title, normalised the same way the viewer
matches columns. The plugin keys attributes by title, while a caller may pass either.

### Reporting sentence (`chance.sentence`)

Mixing example: "E-I index −0.42 (ties mostly inside groups). With the group labels shuffled 1,000
times, 95% of values fell between −0.11 and 0.09; 1 in 1,001 was as far from the shuffled mean
(share 0.001)." When the share is above 0.05, the sentence instead says the value "is within what
shuffled labels produce" and never calls the pattern different from chance [R5.2].

### Ledger and docs

`_ANALYSES` gains `group_mixing` and `random_comparison`, each recorded with its column, count,
seed and shares [R5.3]. The claim-verifier agent's tool list and prose, the Codex verify-claim
skill, and both copies of `claim-verification.md` route "groups keep to themselves" claims to
`gephi_group_mixing`, and claims about clustering or communities to `gephi_compare_to_random`
[R5.4]. Both copies of `tool-reference.md` document both tools [R5.5].

## Data Models

| Item | Shape | Rule |
|---|---|---|
| chance entry | `{observed, mean, low, high, share, compared}` | `low` and `high` are the 2.5th and 97.5th percentiles of the chance values; `share` is (k + 1) / (n + 1), where n is `compared`, the chance values where the measure is defined |
| mixing share | two-sided | k counts chance values with \|v − mean\| ≥ \|observed − mean\| |
| structure share | one-sided | k counts rewired values ≥ observed |
| result | `{success, column?, numeric?, graph: {nodes, ties, directed}, observed, groups?, chance, permutations or rewirings, seed, left_out?, set_aside, notes, sentence}` | |

## State and Invariants

The only state kept is the ledger entry, appended after a successful run. Nothing in Gephi is
written. Invariants:
- no request other than GET reaches Gephi [R4.1];
- a result describes the whole graph, or there is no result [R4.2];
- every rewired graph has the observed graph's degree sequence (in and out separately when
  directed), with no self-loop and no parallel edge [R3.1, R3.2, R3.3];
- the share is in (0, 1] [R2.3];
- the same graph and seed give the same numbers [R2.5].

## Error Handling

| Criterion | Condition | User sees |
|---|---|---|
| R1.6 | fewer than two groups, or two distinct numbers, among valued nodes | "Column X has one group among the measured nodes, so mixing between groups is undefined." |
| — | numeric column holds a non-number | "Column X holds values that are not numbers (e.g. 'north'); measure it as categories (numeric=false)." |
| — | no node has a value | "No node has a value in column X. Check the column name with gephi_get_columns." |
| R2.4 | permutations outside 100 to 10,000 | "permutations must be between 100 and 10,000." |
| R3.6 | rewirings outside 20 to 1,000 | "rewirings must be between 20 and 1,000." |
| R4.2 | partial read | the existing edge-sensitivity message |
| R4.4 | over the edge limit | "The graph has N edges; this comparison handles up to M. Compare a component or an ego network in its own workspace." |
| — | graph too small or too dense to rewire | "This graph cannot be rewired while keeping every degree (too few edges, or too dense), so there is no comparison to make." |

## Testing Strategy

Unit tests use small graphs whose answers can be worked out by hand, and networkx as the reference
implementation. Tool tests use the edge-sensitivity `Recorder` double for the plugin's two GET
endpoints. The spec marker is `Spec: specs/against-chance`.

| Criterion | Layer | What the test checks |
|---|---|---|
| R1.1 | unit | two triangles joined by one tie, groups by triangle: E-I = (1 − 6) / 7 |
| R1.2 | unit | per-group E-I on the same graph equals the hand values |
| R1.3 | unit | categorical assortativity equals networkx's within 1e-9, undirected and directed |
| R1.4 | unit | numeric assortativity equals networkx's within 1e-9 |
| R1.5 | unit | a node with no value: it and its ties are left out and counted |
| R1.6 | unit | one group refused; one distinct number refused |
| R2.1 | unit (property) | every shuffle keeps each group's size, and the shuffled labels are a permutation of the observed |
| R2.2 | unit | the result carries observed, mean and the 2.5 to 97.5 percentile range of the shuffles |
| R2.3 | unit | a perfectly sorted graph gets the minimum share 1 / (n + 1), never 0 |
| R2.4 | unit | 99 and 10,001 refused; 1,000 is the default |
| R2.5 | unit | same seed, same numbers; a drawn seed is reported and repeats |
| R3.1 | unit (property) | each rewired graph keeps every node's degree |
| R3.2 | unit (property) | directed: in-degree and out-degree kept |
| R3.3 | unit (property) | no self-loop and no parallel edge in any rewired graph |
| R3.4 | unit | a ring lattice's clustering is far above the rewired graphs', with share 1 / (n + 1) |
| R3.5 | unit | two dense groups: modularity above the rewired graphs'; the entry has observed, mean, low, high and share |
| R3.6 | unit | 19 and 1,001 refused; 100 is the default |
| R3.7 | unit | 2,000 nodes and 10,000 edges, 100 rewirings, under 60 s |
| R4.1 | unit (tool) | every request is a GET |
| R4.2 | unit (tool) | a short node or edge read is refused |
| R4.3 | unit | self-loops and repeated ties are set aside and counted |
| R4.4 | unit (tool) | over the limit: refused, naming the limit |
| R5.1 | unit | the sentence holds the observed value, the range and the count |
| R5.2 | unit | at share 0.3 the sentence says "within what shuffled labels produce" |
| R5.3 | unit (tool) | the receipt's analyses entry has the test, column, count, seed and share |
| R5.4 | unit (docs) | the agent's tool list holds both tools, and both claim-verification copies name each tool beside its claim |
| R5.5 | unit (docs) | each tool and each of its parameters appears in both tool-reference copies |

No user-facing surface beyond the tool result, so no browser or app verification is needed. A live
run in a second Gephi checks both tools against the real plugin before release.

## Two-mode data [R6]

`gephi_compare_to_random(mode_column=..., keep=...)` reads the two-mode graph, takes its
memberships with `bipartite.memberships` (the same reading `project_bipartite` uses), and compares
the projection with projections of shuffled memberships.

- **The chain is the directed one.** A membership is a tie from node to partner. Trading the heads
  of two such ties keeps every node's number of memberships and every partner's size, so no second
  algorithm is needed. Each end carries its side, so a name used on both sides stays two nodes.
- **The limit counts the ties a projection could hold**, the sum of k(k-1)/2 over partners. A
  shuffle can hold more ties than the observed projection and never more than this.
- **Why not rewire the projection.** On 31 real two-mode networks, rewiring found every one more
  clustered than chance at 0.05; shuffled memberships agreed on 15.
- **Prior work.** Newman, Strogatz and Watts (2001) show that a projection's clustering follows
  from its memberships; Robins and Alexander (2004) and Opsahl (2013) define clustering on the
  two-mode network itself, which this does not compute.

## Rules about who could belong to what [R7]

`rule_column` names a column both kinds of node carry. It has a nodes request of its own, because
`_column_value` can tell a value's column only when one was asked for; the two reads must name the
same nodes. `chance.membership_rule` turns the values into a test on one node and one partner.

`_PermittedWalk` takes one membership out, so its node is loose and its partner has a gap. The loose
node picks one of the partners it could belong to and takes the place of a member there, who is then
loose, until one of them picks the partner with the gap. Plain swaps are not enough: they can leave
the permitted tables cut off from each other. Trades of k memberships picked at random reach
everything in theory, but long ones are almost never picked. On a roster where each crew may work its
own site or the next, that version stayed at the recorded table and put the pattern down to the rule.

Uniform: weigh a finished table by its number of memberships m, and an unfinished one by A, the number
of partners its loose node could belong to. Taking a membership out has probability 1/m and filling
the gap 1/A, so both flows are 1. A step to a partner of size s has probability 1/(A s) and its
reverse 1/(A' s), so both flows are 1/s. Every finished table therefore has the same weight. A walk
past its limit is undone; its reverse has the same length, so this favours nothing. Reach: two tables
with the same counts differ by closed trails that alternate between them, and a walk can follow each
one within the limit. The number of walks is fixed beforehand, because stopping by steps taken would
favour the tables long walks lead to.

What is proved, for every size (`formal/GephiModel/Walk.lean`): counts kept, nothing repeated, the
rule obeyed, every step can be taken back. What is checked on the shipped code, for the 130 rules with
up to three forbidden places on a 3 by 3 table: the weights balance every step exactly (one shape of
table for each size up to three memberships), and every permitted table is drawn (every shape up to
four). TLA+ adds nothing here: the tool only reads, behind the read gate already modelled.

The run without the rule comes first and draws what a run without `rule_column` draws from the same
seed. The result carries both, because the question is which rule is enough to explain the pattern.
The walks before the first shuffle move about 20 memberships for each recorded one, and 2 between
shuffles. When the two shares fall on different sides of 0.05 but differ by less than twice their
standard error, the sentence says they are too close to tell apart.

A time rule is the same thing with a different test: `time_span` turns a cell into its first and last
day, and `TIME_RULES` compares two spans. The sampler and its proofs hold for any rule, so they do not
change. `time_rule` has no default, because the wrong direction would be a silent error.

## Divided is not correctly divided [R8]

In planted networks that this comparison calls divided, Louvain's groups can still be nearly
unrelated to the planted ones. Low `gephi_community_stability` separated those cases, so the
sentence names that tool whenever modularity is above chance.
