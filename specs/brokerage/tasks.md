# Implementation Plan

## Progress Summary
- **Total Tasks**: 5
- **Completed**: 5
- **Remaining**: 0
- **Progress**: 100%

---

## Completed Tasks ✔

_Completed tasks are ticked in place below._

---

## Pending Tasks

### Phase 1: The measures

- [x] 1. `brokerage.build_graph`, `brokerage.holes` and `brokerage.lowest_constraint`
  - Test first: tests/test_brokerage.py::test_r1_1_constraint_matches_networkx (fails: no module yet)
  - One tie per pair with weights summed, networkx's constraint and effective size, None for isolates
  - Requirements: [R1.1], [R1.2], [R1.3], [R1.4], [R1.5]

- [x] 2. `brokerage.roles` and `brokerage.top_per_role`
  - Test first: tests/test_brokerage.py::test_r2_1_hand_counted_roles_on_three_groups (fails: no function yet)
  - Open two-step paths from neighbour pairs, five roles directed and four undirected, left-out count
  - Requirements: [R2.1], [R2.2], [R2.3], [R2.4], [R2.5], [R2.6]

### Phase 2: The tool

- [x] 3. `gephi_brokerage`
  - Test first: tests/test_brokerage_tool.py::test_r3_2_without_write_columns_only_get_requests_reach_gephi (fails: no tool yet)
  - Whole-graph read, edge limit, optional column write with the overwrite guard, ledger entry
  - Requirements: [R3.1], [R3.2], [R3.3], [R3.4], [R4.5]

- [x] 4. Brokerage metrics in `gephi_edge_sensitivity`
  - Test first: tests/test_edge_sensitivity.py::test_r4_2_a_constraint_claim_ranks_lowest_first (fails: unknown metric)
  - effective_size and constraint metrics, role claims with a group column, the group column in the tool's read
  - Requirements: [R4.1], [R4.2], [R4.3]

- [x] 5. The claim-verifier and the docs
  - Test first: tests/test_brokerage_tool.py::test_r4_4_the_claim_verifier_routes_broker_claims_here (fails: not documented yet)
  - Agent tool list and prose, Codex verify-claim skill, both claim-verification, SKILL and tool-reference copies, counts, CHANGELOG
  - Requirements: [R4.4], [R4.6]
