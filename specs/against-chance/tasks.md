# Implementation Plan

## Progress Summary
- **Total Tasks**: 9
- **Completed**: 9
- **Remaining**: 0
- **Progress**: 100%

---

## Completed Tasks ✔

_Completed tasks are ticked in place below._

---

## Pending Tasks

### Phase 1: The statistics

- [x] 1. `chance.simple_graph` and `chance.mixing`
  - Test first: tests/test_chance.py::test_r1_1_two_triangles_and_a_bridge_have_the_hand_e_i_index (fails: no module yet)
  - E-I overall and per group, categorical and numeric assortativity, missing values, refusals
  - Vectorised label shuffles with a reported seed, chance entries, two-sided share
  - Requirements: [R1.1], [R1.2], [R1.3], [R1.4], [R1.5], [R1.6], [R2.1], [R2.2], [R2.3], [R2.4], [R2.5], [R4.3]

- [x] 2. `chance.structure`
  - Test first: tests/test_chance.py::test_r3_1_every_rewired_graph_keeps_every_degree (fails: no function yet)
  - A chain of degree-preserving rewirings, directed and undirected; clustering and Louvain modularity against them
  - Requirements: [R3.1], [R3.2], [R3.3], [R3.4], [R3.5], [R3.6], [R3.7]

- [x] 3. The reporting sentence
  - Test first: tests/test_chance.py::test_r5_2_a_share_above_0_05_is_never_called_different_from_chance (fails: no sentence yet)
  - Requirements: [R5.1], [R5.2]

### Phase 2: The tools

- [x] 4. `_read_whole_graph`, `gephi_group_mixing` and `gephi_compare_to_random`
  - Test first: tests/test_chance_tools.py::test_r4_1_only_get_requests_reach_gephi (fails: no tools yet)
  - Move the whole-graph read out of `gephi_edge_sensitivity`; edge limits; ledger entries
  - Requirements: [R4.1], [R4.2], [R4.4], [R5.3]

- [x] 5. The claim-verifier and the docs
  - Test first: tests/test_chance_tools.py::test_r5_4_the_claim_verifier_routes_group_and_cluster_claims_here (fails: not documented yet)
  - Agent tool list and prose, Codex verify-claim skill, both claim-verification and tool-reference copies, counts, CHANGELOG
  - Requirements: [R5.4], [R5.5]

### Phase 3: Two-mode data

- [x] 6. `chance.shared_structure` and the `mode_column` and `keep` arguments
  - Test first: tests/test_chance_two_mode.py::test_r6_1_one_big_event_is_not_more_clustered_than_chance (fails: no function yet)
  - Membership shuffles from the directed swap chain, the sentence, the refusals, the note on a projection
  - Requirements: [R6.1], [R6.2], [R6.3], [R6.4], [R6.5], [R6.6], [R6.7]

### Phase 4: Rules and right groups

- [x] 7. `chance.membership_rule`, `_PermittedWalk` and the `rule_column` argument
  - Test first: tests/test_chance_rules.py::test_r7_1_r7_2_every_shuffle_obeys_the_rule_and_keeps_the_counts (fails: no function yet)
  - Walks along permitted partners, both comparisons, the sentence, the refusals, the Lean model, the docs
  - Requirements: [R7.1], [R7.2], [R7.3], [R7.4], [R7.5], [R7.6], [R7.7]

- [x] 8. The warning that divided is not correctly divided
  - Test first: tests/test_chance_rules.py::test_r8_1_divided_is_not_said_to_be_rightly_divided (fails: no warning yet)
  - Requirements: [R8.1]

- [x] 9. `chance.time_span` and the `time_column` and `time_rule` arguments
  - Test first: tests/test_chance_rules.py::test_r7_8_times_fit_as_the_rule_says (fails: no time rule yet)
  - Requirements: [R7.8], [R7.9], [R7.10]
