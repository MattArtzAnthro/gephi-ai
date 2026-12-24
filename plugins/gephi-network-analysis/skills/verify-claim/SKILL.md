---
name: verify-claim
description: Independently verify one plain-language structural claim about the loaded Gephi graph and report confirmed, refuted, or cannot tell with measurements and live-graph receipts. Use for claims about centrality, connectivity, comparison, grouping, or robustness, including whether a claim depends on how the ties were defined.
---

# Verify a Structural Claim

Verify one claim against the live graph. Independence is the point: do not try
to make the claim true; determine whether the graph supports it.

Follow the `gephi` skill's rules throughout; this workflow repeats only the ones
it is most likely to break. Read `../gephi/references/claim-verification.md`
before choosing the method.

## Rules this workflow must keep

- **Asking.** When a step says to ask, ask once. If the person cannot answer, is away, or asked for a finished product, use the default named in that step and remove or overwrite nothing. At the end, give one short line for each choice that changed the result, under "Choices I made"; leave the section out when every step used its obvious default. If there is no input to work on, stop and say what is needed.
- **Session start.** Start with `gephi_health_check`. Then check which workspace is open (`gephi_list_workspaces`) and whether a filter is active (`filter_active` in replies): a filter from an earlier conversation stays on, and exports and checks then see only what it shows.
- **Ranking.** To rank nodes on a metric, call `gephi_query_nodes` with `sort_by` set to the metric, `columns` set to the few columns you need, and `limit` about 10: nodes are ordered before paging, so the first page is the top of the whole graph. Without `columns`, every attribute of every node comes back and a long listing can overflow.
- **Stability.** Run `gephi_community_stability` before naming, captioning, or colouring by groups, and say how stable they are.

## Workflow

1. Call `gephi_health_check`. If it fails, tell the user to start Gephi and stop.
   Call `gephi_list_workspaces`; if `filter_active` is true, the verdict covers
   only the visible nodes, and the caveat says so.
2. If the user did not provide a claim, ask for it in one sentence. There is no
   default claim: without one, stop and say what is needed.
3. Preserve the claim verbatim and classify it as comparison, connectivity,
   centrality, grouping, robustness, paths, or change over time.
4. Match the measurement to the claim's words:
   - comparison, such as "X is more central than Y": compute the named metric,
     then call `gephi_compare_nodes`;
   - connectivity: use `gephi_visual_qa` with the claimed grouping, or count
     cross-group edges with `gephi_query_edges`; for "these groups keep to
     themselves", call `gephi_group_mixing` on the group column, since a large
     group keeps most ties inside even at random;
   - importance: compute the metric the word implies (bridge means betweenness,
     reach may mean degree or PageRank) and rank the relevant nodes with the
     ranking rule. Gephi's eigenvector centrality can rank nodes differently from
     a standard calculation, so never rest a verdict on it alone; compare it with
     PageRank;
   - brokerage, such as "she is a broker" or "he links the teams": call
     `gephi_brokerage` without `write_columns`. Betweenness alone does not show
     brokerage: it counts shortest paths, not whether the node's contacts are
     otherwise unconnected (low constraint, high effective size) or which groups
     it joins (the Gould-Fernandez roles, with `group_column`). Rank on
     constraint lowest first; for "links the groups", read the liaison,
     representative and gatekeeper counts;
   - grouping, such as "these accounts form a tight cluster": compute
     modularity, then `gephi_community_stability`; a group that does not stay
     together across runs is not a tight cluster. For "the network is clustered"
     or "it splits into communities", call `gephi_compare_to_random`: hubs alone
     produce both, so the claim needs a share at or below 0.05. If the ties come
     from shared events or papers, run it in the two-mode workspace with
     `mode_column` and `keep`: shared events alone make a projection clustered. If a
     rule decided who could join what, name it with `rule_column` (about
     time: `time_column` and `time_rule`) and report the comparison with and without it;
   - robustness: call `gephi_whatif`, which edits and deletes a scratch workspace
     while leaving the real graph unchanged. Also remove the next comparable node,
     and credit the effect to X only if it clearly exceeds that comparison;
   - paths, such as "A reaches B only through C": call `gephi_find_shortest_path`;
     one direct tie refutes "only through C"; `equally_short_paths` above 1 means
     C is not the only route, and `gephi_whatif` removing C shows whether any path
     survives;
   - change over time: slice each period with `gephi_time_slice`, run the same
     statistic in each, switch back to the original workspace, and name the
     windows in the verdict;
   - counts under several conditions: `gephi_apply_filters` with `dry_run: true`
     counts without hiding anything.
5. If the claim is vague, measure the two or three plausible meanings and report
   them separately. Do not silently choose the result most favorable to the claim.
6. Choose exactly one verdict: `confirmed`, `refuted`, or `cant_tell`.
7. When the graph has varying weights, a column recording how certain each tie
   is, or more than one kind of tie, run `gephi_edge_sensitivity` on the claim
   and report the verdict with its dependence ("holds in 4 of 5 edge
   definitions; breaks when ties below weight 2 are dropped"). A claim that holds
   on the full graph but breaks in most definitions is weaker than its verdict
   alone suggests: say so. A broker claim passes `"metric": "constraint"` (ranked
   lowest first), `"effective_size"`, or `"brokerage"` with `role` and
   `group_column`.

## Guardrails

- Give the actual number, not just a verdict.
- Never turn `cant_tell` into `refuted`.
- Flag small or skewed samples even when the measured result is confirmed.
- Computing statistic columns is allowed; recoloring, relayout, filtering, and
  graph edits are not. Use `gephi_apply_filters` only with `dry_run: true`.
- Never assert scale-free or power-law structure from a heavy tail.

## Verified Record

Call `gephi_claim_record` with the verbatim claim, classification, verdict,
metric or node column, every supporting node ID, the values read for those nodes,
other numeric evidence (including `holds_in` and `out_of` from an edge-sensitivity
check), the caveat (naming any edge definition the claim breaks under), and an export path when requested. The tool
re-reads the live graph and checks the values; other numeric evidence is kept as
given and never re-read. A grouping or connectivity claim has values too: cite each
node's `Modularity Class` or `Component ID` as the metric.

If the result says `verified: false`, read `checks.status`. On `mismatch`,
remeasure and call it again. On `nothing_checked`, cite the node values the verdict
rests on; if it rests only on whole-graph figures, return the record as it is. Do
not present unverified numbers as checked.

Return the structured record, its caption, and one clear sentence stating the
verdict, metric, evidence, and caveat. Keep working notes out of the handoff.
