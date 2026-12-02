# Implementation Plan

## Progress Summary
- **Total Tasks**: 6
- **Completed**: 0
- **Remaining**: 6
- **Progress**: 0%

---

## Completed Tasks ✔

_No tasks completed yet. Tasks will be moved here as they are implemented._

---

## Pending Tasks

### Phase 1: What goes into the file

- [ ] 1. `web_map.select`: the payload and the column choice
  - Test first: tests/test_web_map.py::test_r3_3_unchosen_values_and_ids_never_reach_the_payload (fails: no module yet)
  - Sequential node keys, labels or "Node n" when anonymous, only the included columns, edges with weight and colour only
  - Refuse an empty graph, a graph laid out at one point, and unknown columns (listing the existing ones)
  - Requirements: [R1.1], [R1.5], [R3.1], [R3.2], [R3.3], [R3.4], [R3.5], [R3.6]

- [ ] 2. `web_map.render` and the page template
  - Test first: tests/test_web_map.py::test_r1_2_the_page_loads_nothing_from_the_network (fails: no template yet)
  - `gephi_mcp_viewer/web_map.html` with the vendored scripts inlined and the payload as escaped JSON
  - Search with an accessible label, details panel, neighbour highlight, caption, trimming note, legend slot
  - Refuse a blank caption
  - Requirements: [R1.2], [R2.4], [R4.1]

### Phase 2: The tool

- [ ] 3. Share the legend resolution and record exports in the ledger
  - Test first: tests/test_web_map.py::test_r6_1_the_receipt_records_what_was_shared (fails: the ledger drops `web_map`)
  - Move partition-colour resolution out of `gephi_export_legend` into `_resolved_legend_items()`
  - `_EXPORTS` in `session_ledger.py`, reported under `exports`
  - Requirements: [R6.1]

- [ ] 4. `gephi_export_web_map`
  - Test first: tests/test_web_map.py::test_r1_7_the_map_holds_what_a_gexf_export_holds (fails: no tool yet)
  - Caption check before any request, GEXF to a temp file, size limit and trimming, atomic write
  - Legend filtered to included columns and the edge weight, with what was left out named
  - Result with the columns written; ledger entry after the file is in place
  - Requirements: [R1.6], [R1.7], [R3.7], [R4.3], [R4.4], [R4.5], [R5.1], [R5.2], [R5.4], [R6.2]

### Phase 3: The page in a browser, and the docs

- [ ] 5. Browser tests of the page
  - Test first: tests/browser_web_map_test.py::test_r1_3_every_node_is_drawn_offline (fails: depends on the page behaving)
  - Playwright on headless Chromium, with every request off the page aborted and logged
  - Pan and zoom, search, click details, neighbour highlight, restore, Tab focus, caption, trimming note, hostile label
  - A gate test that imports the browser test module
  - Requirements: [R1.3], [R1.4], [R2.1], [R2.2], [R2.3], [R2.5], [R4.2], [R5.3]

- [ ] 6. Documentation and counts
  - Test first: tests/test_repo_docs.py::test_every_registered_tool_is_documented_in_the_tool_reference (fails once the tool is registered and undocumented)
  - Both `tool-reference.md` copies, the skill's export guidance, README category counts, every stated tool count, CHANGELOG
  - Requirements: [R6.3]
