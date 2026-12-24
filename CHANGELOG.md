# Changelog

Notable changes to **gephi-ai**. Versions apply across the Gephi plugin
(`gephi-ai-plugin/`), the MCP server (`mcp-server/`), and the Claude/Codex workflow
packages. Format follows [Keep a Changelog](https://keepachangelog.com).

## MCP server 1.28.0 / workflow packages 1.27.0

### Added
- **`gephi_compare_to_random` tests two-mode data properly.** Everyone at one event is tied to
  everyone else there, so a projection (people by shared events, authors by shared papers) is
  clustered whoever attended. Rewiring its ties reported that as a finding. With `mode_column` and
  `keep`, run in the two-mode workspace, the projection is compared with projections of shuffled
  memberships instead: every person keeps their number of events and every event its size. On 31
  real two-mode networks the two comparisons disagreed about clustering on 16.
- **`gephi_compare_to_random` can obey a rule about who could belong to what.** Men and women enter
  different gymnastics events, so shuffles that mix them make the split between the two look like a
  finding. With `rule_column`, a node is placed only with a partner that shares a value in that
  column, and the result gives the comparison with the rule and without it. On 22 real networks
  with rules of this kind, the verdict on clustering or modularity changed on 9, and on one more the
  rule left nothing to shuffle.
- **The rule can be about time.** `time_column` and `time_rule` place a node only with a partner that
  is no later (`not_later`), no earlier (`not_earlier`) or present at the same time (`overlap`). A
  time is a year, a month, a day or a range such as `1990/2005`. It works alone or with
  `rule_column`.
- **`gephi_extract_backbone` can keep the network in one piece.** `connected=true` also keeps the
  strongest ties that hold each component together, so no node loses its last tie.
  `stats.nodes_without_ties` now says how many nodes the filter left with none.

### Changed
- When modularity is above chance, `gephi_compare_to_random` now says this does not show that the
  groups found are the right ones, and to run `gephi_community_stability` before naming any.
- `gephi_bipartite_projection` returns a `note` saying where to run the comparison with chance.

### Tests
- The live workflow test checks both kinds of rule against the values Gephi returns.
- Laws that must hold whatever the network: renaming the nodes, reordering the rows or changing the
  unit of weight does not change a projection, a backbone, brokerage or a comparison of groupings.
- `formal/GephiModel/Walk.lean` proves that shuffling under a rule keeps every count, repeats
  nothing, never breaks the rule, and that each step can be taken back. Tests check on small tables
  that the shuffles reach every permitted table and favour none.

## Java plugin 1.9.2 / MCP server 1.27.1 / workflow packages 1.26.1

### Fixed
- **Ordinary failures no longer reach Gephi's crash reporter as bugs.** Gephi's crash reporter
  sends every exception that is logged. A port another program holds, a file that cannot be read
  or written, and a client that closed its connection are now logged as a plain line. The caller
  still gets the reason, and for a file that is now the file's own error, where Gephi's export
  wraps it in another. Any other failure is still logged with its stack trace. Contributed by
  Mathieu Bastian (gephi/gephi-plugins#390).

### Tests
- **The network guard holds behind a proxy.** With `HTTPS_PROXY` pointing at a proxy on this
  machine, as in a sandbox, a request went to 127.0.0.1, which the guard allows, and the proxy
  looked the name up, so no test saw it. The guard now takes the proxy variables away while it
  is on, and a test plants such a proxy to prove it.
- **The `ci-green.sh` tests run the script's own `--jq` filters** through real jq, so a wrong
  field name or column order fails them.

### Changed
- **The similarity layout is quicker on large networks with a dense core and long chains.** Its
  positions are the same.
- **The server's libraries have upper limits.** A new major version of httpx, pydantic,
  defusedxml, numpy or Pillow is no longer installed before it has been tested here.
  `requirements.txt`, which had fallen behind, lists the same libraries as the package.
- **The Java plugin's build and libraries are current.** Gson 2.15.0, which ships in the plugin,
  and the build and test tools. The NetBeans version stays with Gephi's, and Dependabot no longer
  proposes it. `GephiControlService` holds private locks, which the newer SpotBugs asks for.
- **CI builds the plugin it tests.** It ran `mvn test`, which stops before the `.nbm` is packaged
  and before SpotBugs. CI and `scripts/check.sh` now run `mvn verify`.

## Java plugin 1.9.1 / MCP server 1.27.0 / workflow packages 1.26.0

### Added
- **The paper, cited.** The README links the paper that sets out the method,
  *Gephi AI: Conversational Network Analysis Through Large Language Models*
  (https://doi.org/10.2139/ssrn.7788262), and its Citation section gives the paper for the
  method and the Zenodo DOI for the software. A new `CITATION.cff` turns on GitHub's "Cite this
  repository" button with the paper as the preferred citation.
- **A stamp for the formal models.** `formal/check.sh` now runs both provers and records the files
  they passed on in `formal/stamp.json`; `scripts/check.sh` and CI fail when a model has changed
  since.

### Fixed
- **`gephi_extract_backbone` counts the nodes a node is tied to, not its ties.** A two-way tie, or
  ties of two types between the same nodes, counted as two contacts, which could prune a node's
  only contact and leave it with none. All the ties between two nodes are now one contact, judged
  on their combined weight and kept or removed together. **Results change** on a graph where
  some pair of nodes has more than one tie, or a node a tie to itself; other graphs keep the same
  backbone.
- **`gephi_extract_backbone` leaves in Gephi the edges it reports.** With ties of two types
  between the same nodes it could report a tie as removed and leave it in the graph.
- **`gephi_edge_sensitivity` no longer drops a tie over a rounding error.** Parallel ties of 0.7,
  0.1 and 0.1 add up to 0.8999999999999999, which fell below a cut at 0.9. The automatic cuts had
  the same fault, and could list a cut that only separated weights equal but for rounding.
- **`gephi_similarity_layout` uses edge weights.** Its spectral basis was documented as weighted
  but read every tie as 1. **Results change** on every graph whose ties differ in weight; the role
  basis, and graphs whose ties all weigh the same, keep their layout. A tie of weight 0 now draws
  nothing together, and a negative weight is refused with a message.
- **`gephi_similarity_layout` places every node.** On a graph of more than 1,500 nodes it placed
  only the 1,500 with the most ties and left the others where they were, without saying so.
- **`gephi_find_shortest_path` counts and compares paths correctly.** Two ties between the same
  nodes counted as two equally short paths. Lengths closer than 0.000000001 counted as equal,
  so with very small lengths, or very large strengths, it could return a longer path.
- **`gephi_edge_sensitivity` gives one answer to a `same_group` claim.** It could depend on the
  order in which Gephi listed the ties.
- **`gephi_claim_record` verifies only what it checked.** A record that cited no value, or a
  metric the graph does not have, came back `verified: true`. It now takes at least one value
  under `values` that matches the live graph. A new `checks.status` separates `mismatch` from
  `nothing_checked`, and the caption marks `numbers` as given, not re-read.
- **`gephi_merge_nodes` is described as it works.** Its description said column values were merged;
  only the surviving node's are kept, and a tie it already has is dropped with its weight.
- **`gephi_compare_to_random` no longer fails on Python 3.11 when the ties weigh nothing.** A
  graph with no ties, or with weights that add up to 0, now reports modularity 0. Python 3.11
  installs networkx 3.6, whose modularity divided by the total weight; 3.7 returns 0.
- **Lemmatization in text networks no longer needs WordNet just to name a part of speech.** The
  probe read WordNet's part-of-speech letters from the WordNet data, so the test suite passed
  only on a machine that had the data installed.

### Changed
- **CI tests the versions in `uv.lock`**, which the Desktop bundle ships and `scripts/check.sh`
  tests with, rather than the newest release of every dependency. A new weekly workflow,
  Latest dependencies, tries the newest releases on Python 3.11 and 3.14 and never blocks a push.
  Dependabot now proposes `uv.lock` and Maven updates as pull requests, a week after each
  release; Gephi's own libraries are left to a Gephi release.
- **CI builds the Java plugin on Java 17 and 21**; `scripts/check.sh` builds with 21.
- **The test suite sees no nltk data**, as CI sees none, and refuses the network except in a test
  marked `@pytest.mark.network`, which gates itself on an opt-in variable. The real bundle build
  is one, and it had been refused since the network guard landed.
- **Releases wait for CI.** `scripts/ci-green.sh` runs CI on the pushed release branch and fails
  unless every job passed; RELEASING.md runs it before the PyPI step.
- The Lean model of the methods record follows the server: a record of a shared file is kept
  beyond the limit of 20. A test holds the two together.
- Two Java tests no longer depend on the machine: the preview-font test uses a font every JVM
  has, and the filter-to-workspace test waits for the workspace to be listed.

## Java plugin 1.9.0 / MCP server 1.26.0 / workflow packages 1.25.0

### Added
- **`gephi_export_web_map`: a map to share.** It writes the current map as one HTML file that
  opens offline in any browser. A reader can pan, zoom, search labels, and click a node to see its
  ties and the columns you chose to share, so collaborators, participants and readers of
  supplementary materials can explore a network without Gephi. What goes in is your choice: node
  ids never do, only the columns you name carry values, and `anonymous` replaces every label with
  a number. The caption is required and shown on the page. The legend is `gephi_export_legend`'s,
  limited to shared columns. Graphs over 5,000 nodes are refused unless you allow trimming to the
  highest-degree nodes, and then the page says how much it shows; it does the same when a Gephi
  filter is on. A node with no label of its own is shown as "Node n", never by its id. The legend
  is drawn from the same read of the graph as the map, so it lists only the groups the file
  shows. `file` must be an absolute path. Each export is listed under `exports` in
  `gephi_session_receipt`, and a record that holds one is kept however many graphs follow.
- **`gephi_group_mixing` and `gephi_compare_to_random`: is a pattern more than chance?** A large
  group keeps most of its ties inside even when ties form at random, and a few hubs produce
  clustering and communities whatever made the ties. `gephi_group_mixing` measures the E-I index
  (overall and per group) and assortativity, categorical or numeric, against the same graph with
  its group labels shuffled 1,000 times. `gephi_compare_to_random` measures average clustering and
  Louvain modularity against 100 graphs rewired so every node keeps its degree. Each reports the
  middle 95% of the chance values, the share at least as extreme, and a sentence that never calls
  a share above 0.05 a difference. Both are read-only, take a seed so a run can be repeated, and
  are recorded in `gephi_session_receipt`; the claim-verifier routes "groups keep to themselves"
  and "it is clustered" claims to them.
- **`gephi_brokerage`: who brokers?** Betweenness counts shortest paths; it does not say whether a
  node's contacts are otherwise unconnected or which groups it joins. `gephi_brokerage` reports
  every node's Burt constraint (networkx's) and effective size (by Burt's definition, which
  networkx 3.7 follows only when asked one node at a time), with repeated ties merged and
  self-loops set aside, lowest constraint first, and, given a group column, each node's count of
  open two-step paths in each Gould-Fernandez role: coordinator, itinerant, representative,
  gatekeeper and liaison (representative and gatekeeper merge on an undirected graph). It reads
  only, unless `write_columns` writes `constraint`, `effective_size` and `broker_<role>` columns
  for sizing or colouring the map, and it refuses to replace an existing column without
  `overwrite`. `gephi_edge_sensitivity` takes `effective_size`, `constraint` and `brokerage` role
  claims, and the claim-verifier routes broker claims here rather than to betweenness alone.

### Fixed
- **`gephi_profile_graph` calls `clustering_vs_random` a rough ratio.** It divides Gephi's average
  clustering (each node's own, averaged) by the clustering a random graph with the same degrees
  is expected to have overall, two measures that part ways on graphs with hubs, yet it was
  described as "the verdict". The profile now carries `clustering_vs_random_note` saying so, and
  the docstring and skill send a test of clustering against chance to `gephi_compare_to_random`.
- **`gephi_compare_nodes` refuses a true/false column.** Python counts true as 1, so a node marked
  true was named "higher" than one marked false, and than a node with a real score of 0.5. A yes
  or no is not a measure; the tool now says the column is not numeric.
- **`gephi_compare_partitions` reports a tie for the most common value.** When two known values
  were held by equally many members of a detected group, it named the later one by name as what
  the group "mostly" holds, a winner the data does not pick. A tied group now lists every tied
  value under `tied`, and `mostly` is the first by name.
- **`gephi_text_to_network` flags no word from two documents.** With two documents every word is
  in at least half of them, so the default threshold listed the whole vocabulary as
  self-referential, and `exclude_self_referential` emptied the graph. The check now needs at
  least three documents, as it already needed more than one.
- **`gephi_edge_sensitivity` cuts on the weight between two nodes.** Every measure adds the
  weights of the ties between two nodes, but a weight cut was applied tie by tie: two ties of
  weight 1 between the same people, which every measure read as one tie of weight 2, were both
  dropped at "weight >= 2". A cut now reads the combined weight, both ways round when the graph
  is undirected, and the automatic cuts are drawn from those combined weights.
- **A legend's size key shows the column's values, not the drawn sizes.** `gephi_export_legend`
  and `gephi_export_figure` wrote the node sizes, 10 to 100 by default, under the column's name,
  where they read as its values: a degree ranking from 1 to 34 was keyed "10 to 100". The key now
  shows the lowest and highest values Gephi ranked, up to the cap when there is one. Where the
  values are unknown, and for edge width, which Gephi does not report, it says "low to high".
- **`gephi_compare_to_random` says what its directed rewiring can reach.** It said the rewired
  graphs are drawn uniformly from every graph with the same degrees. A swap of two directed ties
  cannot reverse a three-node cycle, so in theory a graph with those degrees can be out of reach;
  it now says the draw is uniform over the graphs the swaps reach. A new test shows a directed
  chain reaching all 23 graphs of one degree class, a reversed cycle among them, about equally
  often.
- **`gephi_visual_qa` calls a grouping "strong" only when it beats chance.** Clearing 60% of ties
  inside groups was enough, but with one large group chance alone puts most ties inside it: nine
  nodes in one group and one in another expect 82%, so 80% was called a strong match. A strong
  verdict now also needs at least 1.5 times the chance share; 3 times chance is still strong on
  its own.
- **Legends now key ranking colour, edge colour and edge width.** `gephi_color_by_ranking`,
  `gephi_color_edges_by_partition` and `gephi_edge_thickness_by_weight` were never recorded, so
  `gephi_export_legend` and `gephi_export_figure` left them out, or refused for want of any
  mapping. A ranking is keyed as a bar from its low colour to its high one, edge colours as
  swatches read back from the edges, and edge width as thin and thick lines on the weights.
  Gephi's exports blend each edge's colour from its two nodes unless the preview setting
  `edge.color` is `original`, so `gephi_color_edges_by_partition` now sets it (and says so in
  `preview_note`), and a legend or figure keys edge colours only while it holds;
  `gephi_set_preview_settings` adds `edge_colour_note` when a later setting (such as the usual grey
  edges) would paint over them. A
  shared map (`gephi_export_web_map`) keeps an edge-colour key out and says why, since it would
  name an edge column's values.
- `gephi_export_legend` and `gephi_export_figure` read group colours from the named column only.
  Before, a column whose name differed only in spaces, underscores or case (`secret role` beside
  `SecretRole`) could supply the swatches, and its values, in place of the one mapped.
- A column named exactly is the one read, by every tool that takes a column name. Before,
  `interview notes` could resolve to an `interview_notes` column declared before it; a loose name
  that fits two columns now matches neither, and two columns with one title keep their own
  values (keyed `title (id)`) instead of merging.
- Legends read swatches from colours with an alpha channel (`rgba(...)`); such a group was left
  without a swatch.
- `gephi_export_figure` no longer draws a long subtitle over the map. Room was set aside for two
  subtitle lines (three on the detail page), and a subtitle that wrapped further ran into the
  map or under the magnified crops; the map now moves down by each extra line.
- The update check reads a short version as having zeros for its missing parts, so `1` is the
  same as `1.0.0`; before, `1` counted as older than `1.0.0` and an update was announced.
- `gephi_whatif` no longer deletes its scratch copy when the person's own workspace was closed
  while it ran. The copy was then the current workspace and possibly the last copy of the
  graph. It is now kept and renamed `what-if copy, edited: <name>`, and `cleanup.scratch_kept`
  and `cleanup.note` say it carries the what-if edits.
- `gephi_text_to_network` reports lemmatization as available only when it works. It used to
  judge by which NLTK data files were present: the zipped corpora `python -m nltk.downloader`
  leaves were reported as `unavailable`, omw-1.4 (which English does not use) was required, and
  a tagger under the name nltk 3.8 used was reported as available on nltk 3.9 and later, which
  then failed on the first text. It now tags and lemmatizes three words once and checks the
  result. The server now needs nltk 3.9 or later, which reads its tagger from JSON where 3.8
  unpickled it (CVE-2024-39705); the download command is
  `python -m nltk.downloader wordnet averaged_perceptron_tagger_eng`.
- **Batch tools read node ids written as numbers.** `gephi_add_nodes`, `gephi_add_edges`,
  `gephi_bulk_remove_nodes`, `gephi_batch_set_positions`, `gephi_batch_set_node_attributes`,
  `gephi_batch_set_node_colors` and `gephi_merge_nodes` failed with "Double cannot be cast to
  String" when an id in the list was a JSON number such as `7`, though the tools that take one
  node read the same id. Removing edges in one request counted such an edge as not found. A
  numeric label in `gephi_add_nodes` failed the same way. (Gephi plugin)
- **`gephi_create_regex_column` refuses a name that is taken.** Asked for a column whose name
  already existed, it answered "Created boolean match column" although Gephi had created
  nothing, so the next step read the old column as if it held the matches. (Gephi plugin)
- **`gephi_merge_nodes` keeps the node it merges into.** The merge made a new node with the id
  `0`, no label and no values, and removed every node named, so `into` did not pick the id that
  survives and a merge of labelled nodes left an unlabelled one. The node named by `into`, or the
  first id given, now survives with its id, label, values, position and colour, and takes the
  others' edges with their weight, direction, label, colour and values. An edge that would repeat
  one the survivor already has is dropped, and the reply counts `edges_moved` and
  `edges_dropped`. A merge that names fewer than two different nodes is refused; it used to
  replace the one node with an empty one. (Gephi plugin)
- **The similarity layout gives the same positions every time.** On a graph with a connected
  piece of more than 1,500 nodes the solver started from a random vector, so each run placed
  the nodes slightly differently, and a graph with repeated eigenvalues (a ring, a star, a
  grid) could come back turned or reshaped. The solver now starts from a vector hashed from the
  node ids, and its own restarts are seeded.
- **The order of nodes and edges no longer reaches the layout at all.** Two exports of the same
  graph in different orders now get identical positions, to the last digit, on both bases. They
  used to differ in the last digits, and on a graph with repeated eigenvalues in the whole
  drawing. A repeated eigenvalue still has no single drawing: which one a graph gets follows
  its node ids, so renaming nodes can turn it.
- **A large ring or grid gets its true eigenvectors.** The Lanczos solver finds one eigenvector
  per distinct eigenvalue, so the second copy of each repeated eigenvalue is now looked for
  after the first solve.
- **A similarity layout never runs for minutes.** Every eigen-solver now has a fixed allowance
  of work. A connected piece that exhausts it is placed by an approximate embedding from a fixed
  number of block iterations, and the result carries an `embedding_note` that names the piece
  and how far from an eigenvector it stopped. None of the shapes tried at 50,000 nodes needs
  it.
- **`gephi_open_project` keeps the open project when the file is not one.** Given a file that is
  not a Gephi project, the tool closed the project that was open and then failed, so the work in
  it was gone from the session. The file is now checked before anything is closed, and the reply
  says it is not a Gephi project file. (Gephi plugin)
- **A batch with an entry that cannot be read changes nothing.** `gephi_add_nodes`,
  `gephi_add_edges`, `gephi_batch_set_positions`, `gephi_batch_set_node_attributes`,
  `gephi_batch_set_node_colors`, `gephi_bulk_remove_nodes`, `gephi_merge_nodes` and removing
  edges in one request applied the entries before a bad one and then failed with a Java error, so
  the graph was left part-way through the batch. Every entry is now read before any is applied.
  An entry that is not an object, lacks a coordinate or colour channel, or holds a value of the
  wrong kind is named by its place in the list, as in `positions[1]: 'x' must be a number`, and
  nothing is changed. An entry whose node is not in the graph is still counted, not refused.
  (Gephi plugin)
- **Values that make no sense for their field are refused.** These were accepted: an empty or
  blank node id in `gephi_add_node` and `gephi_add_nodes`, which made a node no later call could
  name; a size below zero in `gephi_set_node_size` and `gephi_reset_appearance`; a `min_size`
  below zero or above `max_size` in `gephi_size_by_ranking`; and an empty name in
  `gephi_rename_workspace`. Text or a list sent where an object belongs was passed over, so the
  request ran as if nothing had been sent: `attributes` in `gephi_add_node`, `colors` in
  `gephi_color_by_partition` and `gephi_color_edges_by_partition`, `params` in
  `gephi_run_statistic` and `properties` in `gephi_run_layout`. Each is now refused with a
  message naming the field, and nothing is changed. (Gephi plugin)

- `gephi_health_check` no longer reports an update for a version it cannot read. A plugin or
  server version with no number in it (a development build, say) compared as older than every
  release, so the health check said an update was waiting. It now says nothing about versions it
  cannot compare. The modularity guard still treats a Gephi whose version it cannot read as one
  without the convergence fix.
- `gephi_export_figure` places its detail crops correctly when nodes are large for the layout.
  The step that maps node positions onto the exported image approached its answer in four passes
  and stopped wherever it was. Once the largest node was about 40% as wide as the layout (a
  handful of nodes sized by a ranking is enough) the result was off by tens of pixels, and from
  about 100% the passes moved further away each time and put node centres outside the image, so
  the detail page was dropped or cut around the wrong area. The position is now solved directly.
  An image too narrow to hold the largest node yields no detail page instead of a misplaced one.
- The unit tests no longer contact GitHub. `gephi_health_check` looks up the latest published
  versions, and a test that called it without standing in for that lookup made a real request to
  raw.githubusercontent.com. Every test now starts with the lookup switched off, and any name
  lookup or connection that leaves the machine during a test is refused and fails that test,
  even when the code under test swallows the refusal.
- `gephi_profile_graph` reports the median degree as the median. With an even number of nodes it
  gave the lower of the two middle degrees, so a path of four nodes (degrees 1, 2, 2, 1) read 1
  where the median is 1.5. `gephi_whatif`'s `median_degree` follows.
- `gephi_profile_graph`'s degree centralization stays between 0 and 1. It counted every tie at a
  node, so a star whose ties were stored in both directions scored 2.0, and repeated ties and
  self-loops pushed other graphs past 1. It now counts each node's distinct contacts, which is
  what Freeman's measure is defined on; a graph with one tie per pair and no direction reads as
  before.
- `gephi_profile_graph`'s `top_5pct_edge_share` is the share of ties that touch the
  best-connected 5% of nodes, as its name, the hub flag and the statistics guide say. It was
  those nodes' share of tie ends, which is about half as large: a star's hub touches every tie
  and read 50%, and the karate club's best-connected member touches 17 of 78 ties and read 11%
  where it now reads 22%. The hub flag fires on the same graphs as before and now states the
  share of ties.
- `gephi_visual_qa`'s median node size is the median. With an even number of nodes it reported
  the upper of the two middle sizes, so four nodes sized 10, 10, 30 and 30 read 30 where the
  median is 20.
- `gephi_extract_backbone` refuses a graph with more edges than `max_edges`. It read the first
  `max_edges` edges and pruned them, judging each tie against a total weight that left out the
  unread ties on the same nodes, so it removed ties the filter keeps. It also refuses a negative
  or non-numeric weight, which gave a share of weight outside 0 to 1, and no longer stops with
  a division by zero on a node whose ties all weigh nothing: those ties are judged from their
  other end.
- `gephi_compare_workspaces` leaves a node out of the comparison when its value in the compared
  column is NaN on either side, which is how Gephi writes a statistic it could not compute for
  that node. Such a node was listed as unchanged and counted as comparable.
- `gephi_brokerage` with `weighted=true` refuses a graph that has a negative weight and names
  the tie. Constraint and effective size read a weight as a share of a node's tie strength, so
  a negative weight gave numbers that are not Burt's measures: a node with two contacts could
  read an effective size of 2.83. `weighted=false` measures the same graph.
- `gephi_whatif` no longer reports a small change as none. Deltas were rounded to four
  decimals, so removing one tie from a 1,000-node graph read a density delta of -0.0 beside a
  before and an after that differ. A delta that rounds to zero is now given to four significant
  figures (-0.000002002).
- `gephi_bipartite_projection` counts only nodes of the other mode as shared partners. A node with
  no value in the mode column was counted as one, so two people each tied to such a node were
  joined as though they had shared an event: Ann and Bo, with one event in common and one tie
  each to an unlabelled node, got weight 2 where they share 1, and 0.5 under `jaccard` where it
  is 1. Edges touching a node with no mode are now ignored, counted in `edges_without_mode` and
  named in the warning, and a tie between two such nodes is no longer reported as a tie inside
  a mode.
- `gephi_compare_nodes` gives no verdict when either value is NaN (a statistic that is undefined
  for that node). Every comparison with NaN is false, so node a at NaN against node b at 0.5
  came back as `higher: b`, and so did 0.5 against NaN. It now refuses and names the node.
- `gephi_profile_graph`'s `clustering_expected_random`, and with it `clustering_vs_random`, counts
  each node's distinct neighbours. It counted every stored tie, so a network whose ties were
  written once in each direction had every degree doubled and its expectation more than
  doubled: the karate club read 0.294 stored once and 0.677 stored both ways, which turned
  "about twice as clustered as chance" into "less clustered than chance". Repeated ties and
  self-loops moved it too. A graph with one tie per pair and no direction reads as before.
- `gephi_visual_qa` no longer calls a column with one group a `strong` match to the topology.
  With every node in one group, every tie is inside it and chance says the same (a within-group
  share of 100% against a baseline of 100%), and that passed the "60% of ties inside" test. The
  verdict is now `undetermined`, with a warning that the column has no groups to judge.
- `gephi_text_to_network` given one document no longer lists every word in
  `self_referential_candidates`. A single string is one document, so every word was in 1 of 1
  and was flagged at a `document_ratio` of 1.0 as a word present in most documents, and
  `exclude_self_referential` then dropped the whole vocabulary ("No words survived"). A share of
  documents needs more than one: with one, nothing is flagged and nothing is dropped.
- `gephi_text_to_network` with `merge_phrases` counts both words of a merged phrase as kept. A
  phrase is one node made of two words, and each merge was counted as one word kept and one
  filtered: a text with no stopwords in which "machine learning" was merged three times reported
  `words_filtered: 3` where nothing was filtered. `kept_word_count` and `words_filtered` now add
  up to `raw_word_count` in words of the text.

### Changed

- The MCP server's tests now run 99.6% of its lines, up from 95.9%: tests for the requests each
  tool sends, refused outputs, steps that fail part-way, the colour key's sources, the comparison
  tools' refusals and the viewer's readers. The coverage floor rises from 91% to 98%, below the
  measured figure because CI measures it on Linux.
- Faster server-side measures, each returning exactly what it returned before (checked against the
  earlier code on random and edge-case graphs, to the last bit of every number):
  - `gephi_compare_to_random` on 2,000 nodes and 10,000 ties with 20 rewirings takes 5.6 s where
    it took 7.3 s (24% less; 29% less on a directed graph). Louvain keeps each node's weight
    toward its neighbouring communities between visits when the weights are whole numbers, and
    each rewired graph is measured from its list of ties without building a graph for it. A seed
    gives the same rewirings, communities and chance values as before.
  - `gephi_edge_sensitivity`: a `same_group` claim on 2,000 nodes and 10,000 ties under nine edge
    definitions takes 5.0 s where it took 9.5 s (47% less), using the same Louvain as
    `gephi_compare_to_random`, which finds networkx's groups for each seed. A degree or weighted
    degree claim on 20,000 nodes and 100,000 ties takes 2.3 s where it took 4.0 s (42% less): the
    graph of merged ties is built only for a claim that reads it.
  - `gephi_text_to_network` with `context_snippets`: the excerpts for 60 flagged words in a corpus
    of 400 documents and a million words take 0.3 s where they took 7.1 s. The corpus is read once
    for all the words, where it was searched once for each. End to end, a corpus of 300 documents
    and 240,000 words takes 9.1 s where it took 10.8 s (16% less); the rest is NLTK's tagger.
- **`gephi_community_stability` scores each kind of node once (#25, rmdes).** Nodes that share a
  community in every run, and are missing from the same runs, are interchangeable, so they are
  scored as one and weighted by their number. On a follower graph, where most nodes are leaves
  that go wherever their one neighbour goes, the pairwise step no longer grows with the square of
  the node count: 20 runs take 0.2 s where they took 2.0 s at 8,000 nodes, and 0.4 s where they
  took 33 s at 32,000. Groups and stable cores are the same as before, and so is every score on a
  graph with no two nodes alike, which takes as long as it did. Where nodes are merged, a score
  whose exact value lies halfway between two four-place numbers (0.21875, say) can round the
  other way; the sums agree to 15 places.
- The Gephi plugin's tests now run 87.4% of its lines and 81.1% of its branches, up from 67.2%
  and 58.1%: each endpoint is called over a real connection and its status, reply and the graph
  afterwards are checked, including every missing or unreadable field, the workspace lifecycle,
  graph edits, columns, filters, preview settings, exports and the server panel's start and stop.
  The coverage floors rise from 58% to 86% for lines and from 50% to 79% for branches, below the
  measured figures because CI measures them on Linux.
- **The similarity layout draws a graph differently than before.** Making it reproducible (see
  Fixed) changed which of the equally valid spectral drawings a graph gets, so a layout made
  with an earlier version will not come back the same. The reading is unchanged: proximity
  still means structurally close.
- **The similarity layout is quick on large graphs.** 10,000 nodes and 50,000 edges took about
  a minute and now take under a second; 50,000 nodes and 250,000 edges take a few seconds. The
  former solver factorized the Laplacian of every large piece, which is quick for a tree or a
  mesh and very slow for a well-knit graph. A well-knit piece is now solved by Lanczos on the
  normalized adjacency matrix, which factorizes nothing. Hanging trees and chains are what make
  Lanczos crawl, so a piece that has them (a core with chains, a barbell, a lollipop, a
  caterpillar, a tree) has them eliminated first, exactly, and only the core that is left is
  solved; a narrow band such as a mesh is factorized as a band. Each of these shapes takes
  about 10 seconds or less at 50,000 nodes and 250,000 edges, and the eigenvectors are those of
  the whole piece. Trees and meshes, which were already quick, take longer than before: at
  50,000 nodes a tree takes 0.5 to 0.9 seconds where it took 0.4, a mesh about 2 seconds where it
  took 0.6.
- The MCP server needs scipy 1.17 or later (and below 2), the first release whose sparse
  eigen-solver takes a seed for its restarts. It was 1.10 or later.

## Java plugin 1.8.0 / MCP server 1.25.0 / workflow packages 1.24.0

### Added
- **`gephi_edge_sensitivity`: does a claim depend on how the ties were defined?** A finding rests
  on one definition of a tie: every coded edge, at any weight, of any type, however sure the coder
  was. The tool reads the graph once and re-measures a claim under the other definitions: weak
  ties dropped (given cuts, or the ties at the lowest weight and the ties below the median),
  uncertain ties dropped (`uncertain`, by named values or a threshold), and each edge type alone
  and removed (`type_column`: an edge column, the label, or `"type"` for Gephi's own edge type,
  which plugin 1.8.0 sends; with an older plugin the tool says to update it). Claims: a node in the top k on degree,
  weighted degree or betweenness, one node above another, two nodes connected, a node holding the
  network together, two nodes in one Louvain group. It reports how many definitions the claim
  holds in and which ones it breaks under ("holds in 1 of 2 edge definitions; breaks with: weight
  >= 2"), and flags rows where the Louvain seeds disagreed. Read-only; nothing in Gephi changes.
  It complements `gephi_community_stability` and `gephi_whatif`. It works with plugin 1.7.0;
  only `type_column: "type"` needs 1.8.0. The server now depends on `networkx`.
- **The claim-verifier agent and the verify-claim workflow check the edge definition** when a
  graph has varying weights, a certainty column, or more than one kind of tie, and report the
  verdict with its dependence. `claim-verification.md` gains the section "Does it depend on how
  the ties were defined?".
- **The live workflow test checks the new tool against a real Gephi** (`edge_sensitivity_reads`):
  it reads every node and edge, measures degree as networkx does, and tries weight cuts exactly
  when the weights vary.
- **The plugin's edge listing names each edge's Gephi type** (`type`, on typed edges only), so
  `gephi_query_edges` and `gephi_edge_sensitivity` can read the type that `gephi_add_edges`'
  `edge_type` sets.

### Fixed
- **An untyped directed edge no longer takes the first named edge type** (plugin). The plugin
  stored untyped directed edges as type 1, the id Gephi gives the first named type, so after
  `gephi_add_edges` with `edge_type` the untyped directed edges read back as that type, and adding
  an untyped edge beside a typed one between the same pair was refused as a duplicate. Untyped
  edges are now type 0 whatever their direction. In a project saved with an older plugin, an
  untyped directed edge keeps the type it was stored under, so the listing shows it as type `1`
  (or as the first named type, when one existed before it); add such edges again to clear it.
- **Removing or reweighting an edge finds it whatever its type** (plugin). The lookup tried only
  type ids 1 and 0, so an edge of the second named type and beyond could not be removed,
  reweighted or focused on. The untyped edge between a pair is still the one it finds first.
- **An undirected edge opposite a directed one of the same type is skipped, not fatal**
  (plugin). Gephi refuses it; `gephi_add_edge` used to report Gephi's exception, and
  `gephi_add_edges` stopped at that edge and dropped the rest of the batch. Both now treat it as
  an existing edge: the single add says so, and the batch counts it as skipped and goes on.

## Java plugin 1.7.0 / MCP server 1.24.3 / workflow packages 1.23.3

### Changed
- **`gephi_extract_backbone` removes its edges in one request.** The plugin gains
  `POST /graph/edges/remove`, which takes `{edges: [{source, target}]}` and answers
  `{removed, not_found}`. With a plugin that lacks it the tool removes one edge per request as
  before. A removal Gephi refuses is reported.

### Added
- **Formal models of the Gephi plugin** (`formal/`): a Lean 4 proof for the plugin's layout name
  matching, and TLA+ models of its staged layout settings and its record of running statistics.

### Fixed
- **Staged layout settings survive a refused run.** `gephi_set_layout_properties` followed by a
  `gephi_run_layout` that answered "Layout already running" threw the staged settings away, and
  the next run used the layout's defaults. Only a run that starts takes them now. (Gephi plugin)
- **Staged layout settings follow the layout, not its spelling.** Settings staged for
  "forceatlas2" were dropped by a run of "ForceAtlas 2". (Gephi plugin)
- **A statistic still running stays stoppable.** When a request gave up on a statistic that kept
  running in Gephi (at the one-hour wait cap, or when it ignored the stop at its deadline),
  `gephi_stop_statistic` answered that nothing was running and a second run of it could start.
  It now stays recorded as running until it ends. (Gephi plugin)
- **A stop that arrives as a statistic ends no longer reports it as stopped.** (Gephi plugin)

## MCP server 1.24.2 / workflow packages 1.23.2

### Changed
- **The tree-like flag gives its measure and a prediction to check, not a certainty.** It fires on
  any graph with two ties per node or fewer, and said force layouts "will NOT separate" its
  communities "no matter how long they run". On a sparse graph with four planted communities
  (1.85 ties per node) ForceAtlas 2 separated them to 0.485, so the claim held for star-and-branch
  networks like reply networks but not for sparsity as such. The flag now states the ties per node
  and says force layouts often cannot separate such communities, and to compare
  `gephi_community_layout` with a force layout by `gephi_visual_qa`'s partition separation. The
  skill, the layout guide, the tool reference, the community layout's description, and the
  `/explore` and `/import-and-explore` workflows (Claude Code and Codex) now run both layouts on a
  flagged graph and keep the one with the clearer separation.

- **Every tool call is faster.** The server made a new HTTP client for each request to Gephi, and
  each one rebuilt its TLS settings from the certificate bundle on disk, which took longer than
  the request. The settings are now built once, which saves tens of milliseconds on each
  request and more on a busy machine.
- **`gephi_label_clusters` sends its labels in one request.** It sent one per node, so a graph of
  a few thousand nodes took minutes. A 3,000-node graph now takes about a second, and `restore`
  less. A node's saved original and its new label are written together, and a write Gephi
  refuses is reported instead of passed over.

### Added
- **Formal models of the server's workspace, layout and locking rules** (`formal/`): Lean 4 proofs
  for the endpoint classification, the choice of a duplicate's copy and the session record, and
  TLA+ models of the undo snapshot, `gephi_undo`, what-if, workspace comparison, layout stop and
  the read gate. `formal/README.md` says how to run them and when.

### Fixed
- **`gephi_undo` no longer deletes an unrelated workspace.** It deleted whichever workspace was
  on screen. After a switch to another workspace, or an import that opened a new one, undo removed
  that graph for good and left the changed one in place. It now removes the workspace the snapshot
  was copied from (also when the snapshot itself is on screen), keeps any other, and names the kept
  one in `note`. A new or opened project forgets the source. For a snapshot taken before
  the server restarted, the workspace on screen is removed only when it has the snapshot's name.
- **A destructive tool does not run when its failed undo snapshot left another workspace on
  screen.** If Gephi could not switch back from the snapshot's copy and the cleanup failed too,
  the removal ran on whatever was showing, with no undo. The tool now reports that it was not run.
- **A layout stopped with `gephi_stop_layout` is recorded as stopped.** Only a `sync` run was
  marked, so the session receipt reported a stopped background layout as having run every
  requested iteration.
- **A `sync` layout stopped at the moment it was polled is reported as stopped.** The run decided
  before the stop request was answered and could report `completed`.
- **`gephi_compare_workspaces` says when it could not switch back.** The result carries
  `workspace_warning`, also when a read failed, and the session record starts anew, since another
  workspace may be on screen.
- **The Claude Code plugin's Gephi check no longer hangs on a frozen Gephi.** The PreToolUse
  hook waited without limit when something accepted the connection and never answered, then said
  Gephi was not running. It now gives up after 3 seconds (the hook itself has a 5-second
  timeout) and says Gephi did not answer, which may mean it is frozen or busy.
- **A test now checks every tool the hook guards.** It used to check five of the ten names, so
  a rename could drop a tool from the hook without failing anything.

## MCP server 1.24.1 / workflow packages 1.23.1

### Fixed
- **Comparing workspaces no longer ends the methods record.** `gephi_compare_workspaces` switches
  to each workspace to read it and switches back, but the receipt treated the switch as a new
  graph and filed the layout record as an earlier section. The switches no longer count.
- **Switching to the workspace already on screen, or deleting one that is not on screen, keeps
  the methods record.** The server reads which workspace is on screen first. If it cannot read
  the list, it ends the record as before.
- **The server instructions no longer promise an undo snapshot that is not taken.**
  `gephi_remove_node`, `gephi_remove_edge`, and `gephi_apply_filter` or `gephi_apply_filters`
  with `action="column"` take none, and the instructions, the skills, and the README now say so
  and tell the agent to call `gephi_snapshot` first. A test reads the sentence against the tools.
- **`gephi_apply_filters` no longer offers the action `visible`.** The plugin refuses it with
  "Unknown action: visible". `gephi_apply_filter` still takes it.
- **`gephi_compare_workspaces` shortens long added and removed lists whatever the overlap.** One
  shared node id used to bring back every other id in full. When the graphs overlap, a list
  longer than 200 now shows its first 200 entries and its `_count`; shorter lists stay whole.
- **`gephi_compare_workspaces` no longer calls a label a candidate key unless one node on each
  side carries it.** `nodes.label_overlap` adds `unique_on_both_sides`, and the warning says when
  overlapping labels cannot tell nodes apart.
- **A layout request that fails because Gephi's UI thread is unresponsive now says the layout may
  still start.** The result carries `guidance`: call `gephi_get_layout_status` before retrying,
  and do not retry while it reports running.
- **A failed undo snapshot is logged.** The warning, with its traceback, goes to the server log
  instead of being dropped.

## MCP server 1.24.0 / workflow packages 1.23.0

### Added
- **The profile says what kind of network the structure suggests.** `gephi_profile_graph` now
  returns `type_signals`: two modes (the nodes split into two sets with ties only between them),
  every directed tie returned (usually mutual ties stored both ways), negative weights,
  self-loops, a time dimension, and, for any weighted graph, the question of whether a larger
  weight means a stronger tie or a greater distance. Each signal carries its evidence, a reading
  and one question for the person; none is stated as a fact. The skill has a table of what each
  answer changes.
- **An import says what Gephi decided.** `gephi_import_file` and `gephi_import_csv` add
  `merged_rows_note` when repeated rows were merged into weighted ties, with the number of rows
  and ties in `merged_rows` when the file can be read, and `direction_note` on a spreadsheet edge
  list that has no Type column, because Gephi reads it as directed by default.
- **The time signal says where the times are.** Its evidence counts the nodes and ties that have
  a time on the timeline and names the columns that hold times. When Gephi reads a graph as
  timed and nothing is on the timeline, which is what remains after a date column is converted
  to text, the signal says so and points to `gephi_set_time_from_columns`.

### Changed
- **Two flags no longer mislead on two-mode data.** The hub-and-spoke and "mostly one-way" flags
  are not raised when the two-mode signal is present. The "mostly one-way" flag now says that
  direction may be Gephi's import default, and the "very dense" flag ties its weak-tie advice to
  knowing what the weight means.

### Fixed
- **Exports and imports work with the server in WSL and Gephi on Windows.** A WSL path such as
  `/tmp/qa.gexf` reached Gephi as `C:\tmp\qa.gexf`, so exports landed where the server never
  looked and `gephi_visual_qa`, `gephi_label_clusters` and `gephi_view_graph` failed. `/health`
  now reports Gephi's `os`, and under WSL the server rewrites each file path for a Windows Gephi
  (`/mnt/c/...` to `C:\...`, other paths to `\\wsl$\<distro>\...`). The rewriting needs a Gephi
  plugin that reports `os`: it takes effect with the next Java plugin release, and until then
  paths are passed as before. (#18, thanks @rmdes)
- **`scripts/verify-artifact.sh` no longer leaves an old publish marker behind a failed run,
  and says why it stopped.** A step that failed early (the build, the venv) ended the script
  before the cleanup that removes `.artifact-verified`, so a marker from an earlier passing run
  still let the publish gate through. The marker is now removed first. On Debian and Ubuntu
  without `python3-venv`, the venv step's explanation was sent to `/dev/null` and the run ended
  with no message; it is now shown. (#22, thanks @rmdes)
- **Another program on Gephi's port is named as such.** When something else answered at
  `GEPHI_API_URL` (8080 is a common default), the Claude Code hook said Gephi was not running and
  the server passed on that program's own error page, for example `{"detail": "Not Found"}`. Both
  now say something other than the Gephi plugin answered and point at `GEPHI_API_URL`. (#21, thanks @rmdes)
- **`gephi_compare_partitions` and the bipartite tools find a column by the id
  `gephi_get_columns` reports.** They matched names against column titles only, so a statistic
  whose id differs from its title (the Inferred Class plugin's `stat_inf_class`, titled
  "Inferred Class") was reported as having no values. Names now resolve through the same
  id-or-title lookup the graph view uses. (#20, thanks @rmdes)
- **`gephi_community_stability` no longer runs out of memory on large graphs.** It scored pairs
  in fixed-size blocks but kept every agreed pair from every block, so memory grew with the
  square of the largest community: a 112,000-node follower graph took the server down. Each
  block is now folded into the groups as it is scored, and peak memory stays near 370 MB from
  2,000 to 20,000 nodes in one community. (#19, thanks @rmdes)
- **A graph with a date column no longer breaks every tool that reads it.** A CSV edge list with
  a date column imports with an attribute column that holds a set of times. Gephi's GEXF exporter
  cannot write such a column and produces an empty file, which the plugin reports as a success.
  `gephi_profile_graph`, `gephi_visual_qa`, `gephi_view_graph`, `gephi_export_gexf` and the other
  tools that read the graph then failed with `FileNotFoundError: ''` or an XML parse error. They
  now report a failed export that names the column and says how to change it:
  `gephi_edit_column` with `action="convert", type="string"`, or `action="delete"`. Gephi's own
  time column is not affected.

### Development
- **Four more network types** in `mcp-server/tests/network_types.py`: two modes with no column
  naming them, mutual ties stored as directed, signed weights, and weights that measure
  distance. `event_log_rows()` gives a dated edge list, and `live_workflow_test.py` imports it
  as CSV to check the fix above against a real Gephi (`event_log_read`).

## MCP server 1.23.2 / workflow packages 1.22.2

### Fixed
- **The edge-weight caveat also survives a computed layout.** `gephi_community_layout`,
  `gephi_similarity_layout` and `gephi_bipartite_layout` move nodes and the camera, which were
  counted as edits to the graph, so after any of them betweenness on a weighted graph came back
  without the caveat. Node positions and the view no longer clear what is known about the graph.
- **The receipt gives the resolution of the partition in the column.** When
  `gephi_community_stability` puts your partition back, its own runs are no longer recorded as the
  modularity run behind that column; they stay in the receipt under `analyses`. Before, a partition
  computed at resolution 0.5 was described as computed at the stability run's 2.0.
- **A cancelled or failed stability run, or profile, still puts your partition back.** The restore
  ran only when the runs returned, so stopping a long stability run from the chat left one of its
  randomized runs in `modularity_class`.
- **The edge-weight caveat fires again after a profile or a stability run.** The caveat that
  Gephi's centralities ignore edge weights (gephi#557) needs to know that the graph's weights
  vary, which `gephi_profile_graph` establishes. Since 1.23.0 the profile and
  `gephi_community_stability` write your partition back to the graph, and every write to node
  values or a new column was treated as an edit that might change the graph, so the fact was
  forgotten and betweenness on a weighted graph came back without the caveat. Writing node values
  and adding columns no longer clears what is known about the graph; edits to nodes, edges and
  edge weights still do.

### Development
- **A live workflow test** (`mcp-server/tests/live_workflow_test.py`) checks, against a second
  Gephi, what holds across calls on several kinds of network: the partition, the receipt, the
  caveats, claims and undo. The unit suite replaces the HTTP client and the smoke test makes one
  call per tool, so neither could see the defects fixed in this release and in 1.23.1. RELEASING.md
  makes it a step of every server release.

## MCP server 1.23.1 / workflow packages 1.22.1

### Fixed
- **`gephi_community_stability` randomizes every run.** Gephi runs Louvain with Randomize off,
  and from Gephi 0.11.4 a run with it off gives the same answer every time on a graph such as
  Les Miserables, so twenty runs reported one partition and a stability of 1.0 without having
  sampled anything. Each run now switches Randomize on, through the generic statistics route
  (no plugin change), so the nodes are visited in a new order each time; measured live, the same
  graph gives four distinct partitions and a mean stability of 0.926. If Gephi does not accept the
  setting, the reply carries `randomize_warning` instead of presenting identical runs as stable
  communities. `gephi_compute_modularity` is unchanged and runs as Gephi's own button does.

## MCP server 1.23.0 / workflow packages 1.22.0

### Added
- **`SECURITY.md`:** report a vulnerability privately through the repository's Security tab;
  what is in scope, and which versions get fixes.
- **A bug report form and `CONTRIBUTING.md`.** The form asks for what `gephi_health_check`
  returns, the Gephi version, the operating system, and Gephi's log; `CONTRIBUTING.md` lists the
  checks to run before a pull request.

### Changed
- **Updates to the Gephi plugin come through Gephi's plugin center.** Gephi AI is listed in
  Gephi's own plugin center (Tools > Plugins > Available Plugins) from plugin 1.6.1. The README's
  install steps and the update advice from `gephi_health_check` now point there, with the `.nbm`
  from Releases kept for a release the center does not list yet.
- **The MCP server and the Desktop bundle need Python 3.11 or newer.** Python 3.10 reached end of
  life in October 2026, and Pillow 13, which fixes the open Pillow advisories, no longer supports
  it. The lockfiles now resolve Pillow 13.0.0 on every supported Python, and CI tests 3.11 to 3.14.

### Fixed
- **The update notice follows a plugin updated mid-session.** `gephi_health_check` checked for
  updates once per server process, so after the Gephi plugin was updated it went on reporting the
  old version as installed and an update as waiting. The check now runs again when the plugin or
  Gephi version it sees changes.
- **`gephi_community_stability` and `gephi_profile_graph` no longer replace the partition you
  had.** Each modularity run rewrites `modularity_class`, and neither tool put it back, so after
  `gephi_community_stability` the column held the last of its runs (34 communities before, 35 of
  different sizes after two runs, measured), although its description promised the run you
  already had survives (gephi#2590). Both now read the column first and write it back after their
  runs, also when a run fails partway; the reply says it was restored, or carries
  `modularity_class_restore_failed` when it could not be. `gephi_community_stability` reads it
  before running anything and refuses when it cannot. On a graph with no partition before, the
  column keeps the last run, and the stability reply says so. Gephi's Statistics panel still
  shows the score of the last run.
- **`gephi_session_receipt` names the layout that placed the nodes.** Only `gephi_run_layout`
  was recorded, so after `gephi_community_layout`, `gephi_similarity_layout` or
  `gephi_bipartite_layout` the receipt still named the layout that ran before (Fruchterman
  Reingold, 1000 iterations, for a map drawn by `gephi_community_layout`). Each now records
  itself and its settings when it has moved the nodes: the partition column, smallest disc and
  Noverlap pass; the basis, the projection asked for and the one used, depth and Noverlap pass;
  the mode column, separation and spacing.
- **Setting up Claude Desktop no longer loosens the permissions of its settings file.** The
  installer replaced the file with a new one, so a file set to owner-only access became readable
  by other users. The new file is now written owner-only and then given the original's
  permissions; a settings file the installer creates stays owner-only.
- **Gemini CLI is registered at the release the installer checked,** as Claude Desktop already
  was, instead of at whatever `uvx` fetches next.
- **A pre-release Gephi version no longer passes or confuses the version check.** `0.11.3-rc`
  counts as 0.11.3 and is too old for a plugin that needs 0.11.4; a version that is not numeric is
  treated as not new enough.
- **On macOS, the installer recognizes Gephi by its Java process,** so an editor or a shell with
  a file inside `Gephi.app` on its command line is no longer taken for Gephi or force-quit. A Gephi
  set to run on another Java in `gephi.conf` is still recognized.
- **On Windows, a Gephi folder not named `Gephi-<version>` no longer reads as too old.** Its
  version counts as unknown and the plugin installs, as it does on Linux. On both, a pre-release
  folder such as `Gephi-0.11.3-rc1` reads as that version, so the version check still applies.
- **The installers wait 5 seconds for Gephi's health check instead of 2,** so a stalled Gephi,
  whose full check takes longer, is no longer reported as not running.
- **The installer workflow pins the release it tests,** so a release published between the first
  install and the re-run no longer fails the "re-run changes nothing" check. Unit tests for both
  installers (`scripts/test-installer.sh`, and a Pester file with a PowerShell parse check) run in
  CI, with Pester and PSScriptAnalyzer pinned to exact versions.
- **A server release updates `mcp-server/uv.lock` too.** The 1.22.1 release left the lock at
  1.22.0, so running the server from a checkout with `uv run` rewrote it.
- **`/explore` and `/import-and-explore` no longer end in a fixed recipe.** Their step on letting
  the intake and profile guide what follows said not to run a fixed recipe, and then the style and
  layout steps always colored by `modularity_class`, sized by degree, and ran ForceAtlas 2, the
  layout the profile's tree-like flag says cannot separate reply, retweet, and mention networks. Now
  they color by the attribute the person named when it passes the partition baseline, size by the
  metric their interest picked, and use `gephi_community_layout` when the profile flags a tree-like
  graph, with ForceAtlas 2 as the default otherwise. The same change is in the Codex skills
  `explore-network` and `import-and-explore`, and a package test holds all four to it.

### Security
- **The installers no longer install the Gephi plugin without a checksum.** When GitHub's API was
  unavailable (its hourly limit, a proxy), they read the version file instead, which had no
  checksum, and installed the plugin with only a warning. `latest.json` now carries `nbm_sha256`,
  the installers use it as a second source, and with no checksum from either source they stop and
  say how to go on: try again later, or pass `--allow-unverified` (`-AllowUnverified` or
  `GEPHI_AI_ALLOW_UNVERIFIED=1` on Windows). They refuse before closing Gephi or removing an old
  "Gephi AI (MCP)" plugin, so a refusal leaves the installed plugin as it was.
- **A release can no longer carry a checksum the released plugin does not match.**
  `scripts/bump-version.sh` takes the digest only from `--nbm-file`, which must be named for the
  plugin version being released, never from a stray local rebuild; `scripts/check-drift.sh` and
  the Installers workflow compare `latest.json` with the digest GitHub records for the attached
  `.nbm`. The workflow now also runs when a release is published, and installs that release.
- `install.sh` fetches over https only, including after a redirect.

## MCP server 1.22.1 / Java plugin 1.6.1 / workflow packages 1.21.1

### Fixed
- **A layout setting no longer falls back to its default on the first run in a workspace.** In a
  workspace with no saved settings for the layout, Gephi's Layout panel answers the selection by
  queuing a load of the default preset, which resets the layout to its defaults. That reset ran
  after Gephi AI's settings, so `gephi_run_layout` with `gravity: 5` could run ForceAtlas 2 at
  gravity 1.0 (in 5 of 10 runs measured, and 3 of 6 eval trials), and sometimes partway through
  a run that had started with the right value. The selection and the settings now go to Gephi's
  event thread as two tasks, so the reset lands first. `applied` caught it every time.

### Changed
- **Comparing two workspaces that share no node ids also checks their labels.**
  `gephi_compare_workspaces` adds `nodes.label_overlap` (count and examples) and says in its
  warning whether the labels match, so the same nodes under different ids show up without reading
  each workspace by hand. Its description now says it answers whether two workspaces share nodes.

## MCP server 1.22.0 / Java plugin 1.6.0 / workflow packages 1.21.0

### Added
- **`gephi_generate_graph` makes model graphs with Gephi's own generators.** Preferential
  attachment (Barabasi-Albert, new in Gephi 0.11.4) or random (Erdos-Renyi), in a new workspace
  named after the model, for teaching, for trying a layout or statistic on a graph of known
  shape, and as a null model the size of a real network. Preferential attachment always reports
  its seed, so it can be made again; Gephi's random generator takes no seed, and the reply says
  so. Needs Gephi AI plugin 1.6.0.
- **One-command installers.** `install.sh` (macOS, Linux) and `install.ps1` (Windows) set up
  Claude Code, Codex, Gemini CLI and Claude Desktop, install uv when it is missing, add the Gephi
  plugin when Gephi does not already have it (checked against GitHub's published checksum), and
  remove the old Gephi AI (MCP) plugin after backing it up. They show their plan first, take
  `--dry-run` and `--uninstall`, and running one again updates what is behind. A Claude Desktop
  settings file that is a symlink is written through, and an entry that runs your own command is
  never replaced or removed. See the README's Install section.
- **A role option for the similarity layout.** `basis="role"` places nodes by twelve role
  features (degree, neighbours' degree, clustering, triangles, two-hop reach, and the
  neighbour average of each), so a hub can sit next to a hub it shares no neighbours with.
  On a test graph of hub-and-leaf communities it puts the hubs together, where the spectral
  basis keeps each hub among its own leaves. Similar-role nodes can still be directly
  connected (hubs that link to hubs), so its reading note says "similar role", never
  "unconnected". It counts ties and ignores edge weights. Spectral stays the default.
- **`gephi_health_check` reports whether Gephi is still drawing the graph.** `renderer.state` reads
  Gephi 0.11.4's frame and world-update counters: `stalled` means frames are still drawn but the
  graph is no longer updated, the freeze where the screen looks fine while Gephi is hung, which
  the graph-lock probe alone does not show. `not_started` means the graph view has not opened.

### Changed
- **The Gephi plugin (1.6.0) needs Gephi 0.11.4 or newer.** Gephi 0.11.4 fixes modularity runs
  that never finished and corrects how modularity weighs communities, so communities and
  modularity values can differ from 0.11.3; rerun before comparing with a saved partition. The
  installers, the README and the skill's version notes name the new minimum.

### Fixed
- **Density and average degree on directed graphs.** `gephi_get_graph_stats` and the profile in
  `gephi_profile_graph` used the undirected formula for every graph, so a directed graph read
  twice as dense as Gephi's own Density statistic reports. A directed graph now counts ordered
  pairs, edges / (n(n-1)), and its average degree is edges per node, as Gephi counts them.
- **Generated graphs are undirected.** `gephi_generate_graph` loaded both models as directed,
  with every edge pointing from the newer node to the older one, so in-degree, reciprocity,
  paths and density read wrongly on a null model meant for undirected data. The reply now says
  `directed: false`.
- **The workspace list gives the index the other workspace tools take.** `gephi_list_workspaces`
  returned only Gephi's `id`, while switch, delete, rename, duplicate and compare take a
  zero-based position, so an agent passing the id acted on the wrong workspace or failed
  ("Could not read workspace 22"). Each entry now carries `index`, and that error now says the
  index is expected, not the id.
- **Comparing two workspaces that share no nodes no longer floods the reply.**
  `gephi_compare_workspaces` warned that two graphs with no nodes in common are far more often a
  mismatched identifier than real turnover, then listed every node and edge as added and
  removed anyway: about 300,000 characters for two 1,000-node graphs, too large for an agent to
  read. The lists now keep five examples each, with the totals in `added_count` and
  `removed_count`.
- **A layout run reports the settings it used.** `gephi_run_layout` returns `applied`, each
  matched setting read back from the layout (with `applied_note` saying so, since agents took a
  bare value for an echo of the request), and `gephi_get_layout_status` keeps the last run
  under `last_run`; `gephi_set_layout_properties` echoes what it staged. Before, the only
  evidence a setting took was the absence of `unapplied_params`, and agents spent several calls
  trying to confirm it. `gephi_get_layout_properties` now gives each property's short `key` (the
  name `gephi_run_layout` takes) and says in its reply that its values are defaults. The tool
  reference no longer says `gephi_set_layout_properties` runs the layout.
- **Resetting filters also turns them off in Gephi's Filters panel.** `gephi_reset_filters`
  restored the full graph but left the panel showing the filter (or selection) as active, so the
  panel and the graph disagreed and a refresh could bring the filter back. It now clears them
  through Gephi's filter controller, as the panel's own Filter button does.
- **A statistic the plugin runs itself no longer overflows on a deep graph.** When Gephi's
  Statistics panel is not available, the plugin ran the statistic on its request thread, whose
  small stack a deep recursion (connected components along a long directed path) could exhaust.
  It now runs on a worker with the 128 MB stack Gephi 0.11.4 gives its own statistics.
- **`gephi_export_screenshot` waits for the graph view to start drawing.** Right after Gephi
  opened, it failed with Gephi's "No rendering engine available"; it now waits up to 10 seconds
  and otherwise says to show the Overview tab.
- **A statistic Gephi's Statistics panel never reports on no longer holds the request for an
  hour.** On Gephi 0.11.4 with the Statistics window in use, a run occasionally ended without
  the panel calling back; the request waited the full hour and every later run of that
  statistic was refused as "already running". The plugin now follows the panel's own running
  mark through its change events: a run the panel never took is run directly, and a run that
  ended without a callback is reported within seconds as unconfirmed ("run it again"), never as
  a success and never run a second time.
- **Filters on the visible graph answer as soon as Gephi has applied them.** The plugin used
  to guess, waiting until the visible count stopped changing, so a filter that removed nothing
  waited out the whole 1.5-second budget, and a slow one could report counts that were still
  moving. It now waits for Gephi 0.11.4 to say the filter's result is applied.
- **On Gephi 0.11.4 a stopped modularity run is reported, not repeated.** The repeat existed
  for Gephi's modularity runs that never finished (gephi#1630), which 0.11.4 fixes, so there a
  stop means the 45-second deadline was too short for the graph and the error says how to
  lengthen it (`GEPHI_MODULARITY_DEADLINE`). On older Gephi a stopped run is still repeated
  once, and when it stops again the error says that Gephi 0.11.4 fixes it.
- **"Graph is busy" says what holds the graph.** The message now ends with the lock's state
  (read holds, whether the write lock is held, threads waiting), so a leaked read hold, which
  needs Gephi restarted, can be told from a long statistic, which only needs waiting for. A
  write that timed out also stops wrapping its message in "Could not acquire write lock:
  java.lang.RuntimeException:".
- **`gephi_set_preview_settings` sets text settings that plugin renderers register**, such as
  Shape by Partition's shape column and legend title. String-typed properties were listed by
  `gephi_get_preview_settings` but reported as unapplied when set.
- **Community stability no longer compares each run with itself.** A node's stability is the
  chance that a node grouped with it in one run is grouped with it in a different run, but the
  sum counted every run against itself too, which always agrees, so scores were overstated by
  up to 1/runs (on 20 runs, up to five points). Two runs whose groups share nothing now score 0,
  not 0.5. Pairs seen together in fewer than two runs no longer count towards stability.
- **Saving into a new folder works.** Every tool that writes a file (the exports, the legend,
  the figure, the session receipt, project save) failed with "No such file or directory" when
  the folder did not exist yet. The server now creates it first, for absolute paths; a relative
  path resolves against Gephi's working directory, so it is passed through untouched. The
  plugin creates the folder too, so a relative path or an older server also works.
- **The similarity layout no longer claims to show roles.** It embeds nodes with
  normalized-Laplacian eigenmaps, which by construction place closely linked nodes together,
  so nearby nodes are often directly connected. Its description, its `reading_note`, and the
  skill now say "structurally close, often connected, not a role map", and point role
  questions to `basis="role"`.
- **The similarity layout no longer depends on the order the nodes arrive in.** On a graph in
  several pieces, two orders of the same nodes gave unrelated layouts: each piece adds a zero
  eigenvalue, and the solver returned those in an arbitrary mix. Each piece is now laid out on
  its own and the pieces packed in rows, largest first, with eigenvector signs fixed so a
  reordered graph is not mirrored. A piece with symmetries (a ring, a star) can still come out
  mirrored or turned, as any spectral layout allows. Pieces under five nodes (isolated nodes,
  pairs) are gathered into one compact block rather than strung out in a row.
- **`projection: "auto"` says when it fell back to spectral.** Without umap-learn and
  scikit-learn, `auto` always meant spectral; the result now carries a `projection_note` with
  the command that enables UMAP and t-SNE.
- **The session receipt no longer loses earlier work.** Any workspace call (switch, new,
  rename, import, even a project save) wiped the record, so a session spread over several
  workspaces ended with an empty receipt. When the graph on screen changes, the record so far
  is now kept under `earlier`, labelled with what ended it (an import, another workspace, a
  time slice), and a new record starts; the 20 most recent are kept. Renaming a workspace and
  saving the project no longer end the record.
- **Comparisons are in the receipt.** `gephi_compare_partitions` and
  `gephi_community_stability` were never recorded; the receipt's new `analyses` list carries
  each run with its headline numbers.
- **`visual_qa` no longer calls a category palette a gradient.** After
  `gephi_color_by_partition` gave more than twelve groups their own colours, it warned that
  the colours "look like a continuous gradient". Colours that follow the column they were set
  from (or the `partition_column` being checked) are now treated as categories; past eight
  groups it says to label them instead.
- **`visual_qa` judges a grouping on ties it can judge.** Ties to nodes with no value in the
  column counted as ties between groups, so a grouping that held among the labelled nodes
  could read as "does not match". Only ties whose two ends both carry a value count now, and
  `edges_left_out` says how many were set aside.
- **`gephi_reset_appearance` keeps node sizes.** It set every node to size 10, so a colour
  reset undid a size ranking. Sizes now stay unless `size` is given (plugin and server), and
  the legend drops the mappings a reset undid.

### Also in this release (left out of the notes when 1.22.0 was released)
- **An import or a generated graph no longer deletes an empty workspace the person named.** Only
  an empty workspace still under Gephi's default name ("Workspace N") is tidied away.
- **Parameters with a fixed set of values list them in the schema** (23 parameters across 18
  tools), so an agent sees the allowed values instead of learning them from an error. The schema
  lists the documented lowercase forms; the plugin also accepts some case variants and the aliases
  `int` and `bool`, which the schema no longer offers.
- **The server sends its working rules to every MCP host** as server instructions, so a host
  without the plugin's skill (Codex, Gemini, a bare `uvx` setup) still gets them.
- **Every tool description says when to use it rather than its sibling.** Two were wrong:
  `gephi_set_layout_properties` only stages settings for the next `gephi_run_layout`, and
  `gephi_create_project` replaces the current project and discards unsaved work.
- **An interrupted request stops the statistic it started,** instead of leaving it running and
  writing columns while a retry runs alongside it.
- **A filter reset waits for a filter still being computed,** so the graph no longer stays
  filtered with the Filters panel off.
- **The plugin watches the Statistics panel from Gephi's interface thread and never starts a
  statistic late,** closing three routes to a statistic running twice or after its request failed.
- **`renderer.state` reports `stalled` only after 2 seconds without a graph update,** so one slow
  update or a screenshot no longer reads as a frozen Gephi.
- **A generated preferential-attachment graph is capped at 2,000,000 edges,** the same cap as the
  random model, with a reason that names it; `edges_per_node` is at most 1000.
- **The /explore and /visualize commands have valid YAML frontmatter,** which hosts other than
  Claude Code had rejected.

### Development
- **Mutation testing.** `mutmut run` in `mcp-server/` mutates the five modules with real logic
  (community stability, session ledger, partition matching, graph diff, statistic caveats);
  `mvn -Pmutation test-compile org.pitest:pitest-maven:mutationCoverage` in `gephi-ai-plugin/`
  runs PIT over the control service. Tests written against the survivors pin boundaries the
  suite had left open, such as a pair together in exactly 90% of runs counting as a stable core.
- **Static checks.** SpotBugs runs at `mvn verify` and bandit in `scripts/check.sh` and CI; the
  Python coverage floor rises to 91%, as CI measures it on Linux.
- **The sdist ships nothing git ignores.** mutmut's `mutants/` working copy was ignored only on
  one machine, and hatchling reads ignore rules from `mcp-server/` alone, so a build packed 87
  mutant files into the sdist. `mutants/` is now in `.gitignore` and the build excludes, and
  `scripts/verify-artifact.sh` asks git about every sdist member and fails on any it ignores.

## MCP server 1.21.2 / Java plugin 1.5.2 / workflow packages 1.20.2

### Fixed
- **Packaging.** The wheel lists what it ships (the modules, `caveats.json`, the viewer)
  instead of packaging the whole directory, which wrote every path as `./x`, a form PyPI
  now refuses, and installed the tests, `pyproject.toml` and `.gitignore` into
  site-packages. `scripts/verify-artifact.sh` fails on either.
- **A statistic already running is not started a second time.** A second request for the same
  statistic now returns "already running" instead of starting another run alongside it, which
  repeated the work and kept the graph's read lock held for both runs.
- **The degree and edge-weight filters choose what to remove after taking the write lock**, so
  another write landing in between cannot leave them removing from a list that no longer
  matches the graph.
- **Failures inside Gephi leave a stack trace in Gephi's log.** Every request that fails with an
  exception now logs it before returning the error. A PNG export crash had come back as a
  one-line message with nothing to report.
- **A statistic no longer waits an hour on a Statistics panel that cannot run it.** Until Gephi's
  Statistics window has set up the workspace, the panel accepts a run and never reports back, so
  the request held for the full one-hour wait. The statistic now runs directly in that case.
- **Filtering into a column or a new workspace now writes what it reports.** `action="column"`
  wrote no column and `action="new_workspace"` copied no nodes, while both reported success,
  because the filter was made Gephi's current query before it had a result.
- **Graphs with integer ids are found by id.** After importing a file whose nodes have integer
  ids, every tool that takes a node id (get, label, edge, path, ego network and more) answered
  "Node not found".
- **Preview settings report what they could not set.** A misspelled property name was stored as
  a new property and counted as set, and a value that did not fit its setting ("yes" for a
  true/false setting, 30 for a whole-number setting sent as JSON) was dropped or read as false.
  The reply now lists `unknown_properties` and `unapplied_properties`, whole numbers set
  whole-number settings, and `background.color` reads back under the name it is written with.
- **A refused path mark adds no column.** `gephi_find_shortest_path` with a `mark_column` that
  already holds text refused, but had already added a column of that name to the other table.
- **`gephi_export` finds an exporter by its file extension**, so `gml` and `net` work; the tool
  description had said `gml` could not be exported.
- **`gephi_create_regex_column` counts its matches** and warns when nothing matched. Gephi tests
  the whole value, so `^Dept-` matches nothing where `Dept-.*` matches; the description now
  says so.
- **A request whose values have the wrong JSON type gets an error that names the request.**
  Gson's own message was a bare type name such as "JsonObject", or empty.
- **A probe run no longer fails on a local overlay that is not a JSON object.** It is replaced,
  as an unreadable one already was.

### Changed
- **The workflow packages pin MCP server 1.21.2 and name Gephi AI plugin 1.5.2 as the minimum**,
  so the fixes above reach anyone who updates.

### Documentation
- The skill, tool reference and version notes explain the "already running" refusal and say to
  wait or use `gephi_stop_statistic`, never to retry in a loop. The README says where Gephi's log
  is for bug reports. A test keeps the skill's wording tied to the plugin's message.

### Development
- **Coverage floors in CI.** JaCoCo checks the plugin's line and branch coverage in `mvn test`
  (floors in `pom.xml`), and pytest-cov checks the MCP server's on Python 3.12 (`fail_under` in
  `pyproject.toml`). `pytest-cov` and `pyyaml` are dev dependencies; `pyyaml` is what the Codex
  package test reads skill frontmatter with.
- **The release scripts and the Gephi check hook are tested.** `check-drift.sh` and
  `verify-artifact.sh` run against throwaway repositories with stand-in network tools, and CI
  now runs the hook test and shellchecks the plugin's scripts.
- **mypy checks the viewer package.** CI ran `mypy ./*.py`, which reaches `gephi_mcp_viewer`
  only through the editable install, so mypy treated it as a site package and silenced its
  errors. It is now named on the command line in CI and in `scripts/check.sh`, and the twelve
  type errors it had hidden are fixed (annotations only; no behaviour changes).
- **Tests read the shipped caveat register only**, so a local probe run cannot make a test pass
  on one machine and fail on another.
- **Plugin unit tests stay off port 8080 and run headless.** NetBeans runs the module's
  installer inside the test JVM, and it started the API server on 8080. With a Gephi already
  holding that port, the bind failure opened an error dialog on the desktop mid-run.

## Workflow packages 1.20.1

### Changed
- **The skill assumes exploration by default.** Unless the person says otherwise, a session now
  treats the work as exploring the network rather than producing a finished map, and the layout
  step defaults to a map for exploring on screen. It switches to a map for showing others when
  the person asks for a figure, an export, or a map for publication. The default had been a map
  for showing others, which worked against the skill's own aim of keeping inquiry open.

## Workflow packages 1.20.0

### Changed
- **The MCP server is named `gephi-ai`**, matching the package, instead of `gephi-mcp`. In the
  Claude Code plugin its tools are now `mcp__plugin_gephi-network-analysis_gephi-ai__gephi_*`,
  and the setup commands register it as `gephi-ai`. Tools you had approved once will ask again
  once. A server registered by hand as `gephi-mcp` keeps working, and the health-check hook
  still covers it.

## Workflow packages 1.19.2

### Changed
- **The Claude Code plugin shows as "Gephi AI"** in plugin listings (`displayName`). Its id,
  `gephi-network-analysis`, is unchanged, so installs and tool names stay the same.

### Fixed
- **The Gephi health-check hook works where the plugin path has a space**, as it does in
  Cowork's install folder under "Application Support". The hook command now quotes the path.

## MCP server 1.21.1 / Java plugin 1.5.1 / workflow packages 1.19.1

### Removed
- **The plugin no longer pauses Gephi's renderer during writes.** Measured on Gephi 0.11.3,
  pausing made no difference to hangs, lock timeouts or renderer waits. Writes still wait for
  the lock with a time limit and return "Graph is busy" instead of hanging.

### Changed
- **Commands pre-approve only what they use.** Each slash command now pre-approves the
  plugin's own `gephi` skill by name instead of any skill, and `/teach` no longer
  pre-approves shell commands. Anything else still asks first.
- **The Claude Code plugin has an icon** (`.claude-plugin/icon.svg`).
- **"Graph is busy" names a likelier cause.** The message said the renderer held the lock;
  in testing the holder was a long-running statistic, so it now says so.

### Development
- **Gephi core's checkstyle is enforced.** `gephi-ai-plugin/checkstyle.xml` is core's configuration,
  unchanged, run on every build at core's versions; unlike core, any violation fails the build.
  The plugin was reformatted to meet it; compiled without debug information, its bytecode is
  identical before and after.
- **Source rules** (`SourceRulesTest`): every graph lock is released in a `finally`, no loop
  runs over a live graph iterator, nothing calls `invokeAndWait`, interface-thread blocks neither
  change projects nor read the graph, threads come only from known owners and are named daemons,
  and every Java file carries the licence header.
- **Fix commits carry tests:** `scripts/check-fix-tests.sh`, run on pull requests, warns about a
  `fix` commit that changes no test.
- **Type checking and script checks.** `mypy` runs in CI; it had been configured but could not
  parse numpy's stubs at the 3.10 target, so it never ran. Its findings are fixed. The release
  scripts pass `shellcheck` and the CI workflow passes `actionlint`, both now in CI. The
  workflow's actions move to their current major versions, which run on Node 24; GitHub has
  deprecated Node 20.
- Two Javadoc comments that had drifted off their methods are back in place.
- The docs cover the checks. The README's Development section had said JDK 11; Gephi 0.11.3's
  libraries need JDK 17. The tool reference now describes `gephi_version`, `panel_result`,
  colouring under a filter, and the screenshot change from 1.21.0.

## MCP server 1.21.0 / Java plugin 1.5.0 / workflow packages 1.19.0

### Changed
- **Requires Gephi 0.11.3.** The plugin builds against Gephi 0.11.3 and relies on its threading
  and screenshot fixes. Earlier plugin releases still run on Gephi 0.11.1 and 0.11.2, and Gephi
  refuses to install this one there. `/health` now reports `gephi_version`, and when a plugin
  update needs a newer Gephi, `gephi_health_check` says to update Gephi first (or, with an
  older plugin that does not report the version, how to check it). `latest.json` records the
  minimum as `nbm_needs_gephi`, set by `bump-version.sh` from the plugin's POM.
- **Colouring and sizing go through Gephi's Appearance API.** `gephi_color_by_partition`,
  `gephi_color_by_ranking`, `gephi_size_by_ranking` and `gephi_color_edges_by_partition` apply
  the same function the Appearance panel's Apply button does, instead of setting each node
  by hand. With a filter on, only the visible elements change, and the reply reports the
  view. Values left out of a partial `colors` map take Gephi's default grey. A capped size
  ranking has no Gephi equivalent and is still applied directly.
- **Project and workspace changes run off Gephi's interface thread** on every supported
  Gephi, as Gephi's own interface does; the check for older versions is gone.
- **Layouts run only through Gephi's Layout controller.** The plugin's own fallback layout
  runner is gone.
- **Screenshots write straight to the file.** `gephi_export_screenshot` uses Gephi's
  file-based screenshot call, which waits for the PNG, ignores the toolbar's screenshot
  settings and never opens a dialog, instead of borrowing those settings and watching a
  temporary folder.
- **PDFs are US Letter.** `gephi_export_pdf` writes an 8.5 x 11 in page, turned to 11 x 8.5
  when the layout is wider than it is tall, with half-inch margins; the reply says which
  orientation. Its `width` and `height`
  options are gone (they never took effect: every PDF came out A4). `gephi_export_figure` puts
  each PDF page on a Letter sheet the same way; its PNG is unchanged.
- **PNG size is set through Gephi's PNG exporter** rather than by reflection.
- **Statistics report the Statistics panel's result line.** `gephi_run_statistic` adds
  `panel_result`, the line Gephi shows for the run, when the statistic gives one. It is the
  headline for metrics from other Gephi plugins, which have no named field in the reply.
- **Built-in HTTP server.** The API runs on the JDK's HTTP server; the unmaintained NanoHTTPD
  dependency is gone. The browser and Host checks are unchanged and now tested over a real
  connection; query text that is not valid percent-encoding is kept as sent instead of
  failing the request. Gson is 2.14.0.
- The skill's stated plugin requirement had stopped following releases at 1.3.0;
  `bump-version.sh` now updates and verifies it.
- Previews are no longer refreshed after every graph change (exports refresh them), several
  calls no longer hop to Gephi's interface thread, and setting node or edge colours and node
  sizes (one at a time, in a batch, or as a reset) no longer takes the graph write lock.

## MCP server 1.20.0 / Java plugin 1.4.0 / workflow packages 1.18.0

### Added
- **Rank nodes in one call.** `gephi_query_nodes` takes `sort_by` (a column or "degree") and
  orders nodes before paging, so `limit=10` is the top ten of the whole graph. `columns`
  returns only the attributes named, which keeps long listings small.
- **Compare two groupings.** New tool `gephi_compare_partitions` sets detected communities
  against a grouping the person already has (factions, departments, sites): which known value
  each group mostly holds, the cross-table, and two agreement scores (adjusted Rand index and
  normalized mutual information). 120 tools.
- **Weighted two-mode projections.** `gephi_bipartite_projection` takes `weighting`: "jaccard"
  keeps the most active people from dominating who looks closest, and "newman" counts a small
  shared event for more than a large one (Newman 2001).
- `gephi_remove_isolates` takes `dry_run` to count isolates before removing them.
- Options that need Gephi AI plugin 1.4.0 (sorting and choosing columns, the size cap, the
  isolates dry run) are refused with an update message on an older plugin, which would
  otherwise ignore them: a dry run there would delete for real.
- **Cap node sizes.** `gephi_size_by_ranking` takes `cap`: every node at or above it gets
  the largest size, so a few outliers (a mailing list with ten times anyone's contacts) no
  longer shrink every other node. The reply counts the nodes at the cap and the legend
  records it.
- **Find nodes by value.** `gephi_query_nodes` takes a column and a whole value, part of the
  text, or a numeric range, and counts every match.
- **Combined filters.** `gephi_apply_filters` applies several filters with AND, OR or NOT,
  shows the result in Gephi's Filters panel, and can count what would stay first
  (`dry_run`) without changing anything.
- **Time from columns and time slices.** `gephi_set_time_from_columns` gives nodes or edges
  their time from start and end columns (years or dates). `gephi_time_slice` opens the
  network as it was in one period in a new workspace, leaving the network and Gephi's
  timeline as they were.
- **Shortest paths.** `gephi_find_shortest_path` counts steps, or reads edge weight as a
  length or as tie strength, says how many equally short paths exist, and can mark the path
  for colouring.
- **Column tidy-up.** `gephi_edit_column` deletes, renames or converts a column, fills its
  empty cells, or clears it. A conversion reports the values it could not read.
- **Stop a statistic.** `gephi_stop_statistic` stops a statistic still running in Gephi,
  and interrupting a statistic from the chat stops it in Gephi too.
- `gephi_apply_filter` takes `dry_run` to count what a filter would hide before applying it.
- **Change over time in the skill.** A new reference walks through comparing a network
  across periods: giving it time data, choosing windows, laying out once so every period
  shares one map, and measuring each period the same way. Claim checking covers path claims
  ("A reaches B only through C") and change claims, and exploring a network with time data
  offers a comparison across periods.
- **Gephi's panels show what Gephi AI does.** Statistics run through Gephi's Statistics
  panel, which shows each one running, its result and its report, and lets you cancel it.
  Layouts run through the Layout panel, which shows the algorithm, the exact settings used,
  and whether it is running, with Stop working as usual. Coloring and sizing by a column set
  the Appearance panel to the same column and colors or sizes, so clicking Apply there
  reproduces the result. Results are unchanged.
- Columns can be named by the title shown in Gephi as well as by their id, for coloring and
  sizing.

### Changed
- **Shorter reports when no one can answer.** A session that has to choose for the person
  now lists only the choices that changed the result, one short line each, and leaves the
  list out when every step used its obvious default.
- **The skill reaches every workflow.** Each Claude Code command now loads the gephi skill
  first, reads references from the installed plugin, and repeats the few rules it could
  break: test groups for stability before naming them, a caption and legend with every
  export, a dry run before a filter. When a step asks the person something and no answer
  comes, the assistant uses the step's named default and lists what it chose.
- **A shorter core skill.** SKILL.md keeps every rule that still holds, in about a third fewer words. The
  Python rendering recipes moved to `references/external-rendering.md` and version-bound
  notes to `references/version-notes.md`; the five-pass layout recipe now lives in the
  layout guide. The skill no longer tells the assistant to create a new project before an
  import, which could discard unsaved work.
- **The agents may use what their work needs, and no more.** The claim verifier and the
  network analyst stay read-only (the claim verifier no longer leaves a visible filter on
  the graph); the text-network builder and layout iterator can check group stability and
  export a legend.
- **New guidance:** a worked path for node and edge files with one row per pair per period
  (importing repeated rows merges them), mixing between groups per period, checking a
  claim's group definitions and comparing a removal against a comparable node, weighted
  degree, a caveat on eigenvector centrality, and broadcast accounts in communication data.
- **Group colours default to the validated palette.** With no colours given,
  `gephi_color_by_partition` now uses the eight colours validated for readability on white
  and for colour-blind separation, largest group first, instead of a set with gray and two
  pale tones. Its description says to leave colours unset on light backgrounds.
- **Colour order keeps the largest groups apart.** On a map any two groups can touch, so the
  eight colours are now handed out in an order that keeps every pair of the five largest
  groups distinguishable with normal vision and for red- and green-blind readers. Past five
  groups the reply's note says to label the groups as well.
- **Eigenvector centrality runs until it settles.** Gephi's default of 100 iterations stops
  early on some networks and can put the wrong node first (Valjean ahead of Gavroche in Les
  Miserables). `gephi_compute_eigenvector` now runs 1,000 by default and takes
  `iterations`; its caveat says values can still differ from an exact calculation by up to
  about a tenth.
- **One default for sizes and edges.** `gephi_size_by_ranking` now defaults to 10 to 100,
  about one to ten, and `gephi_export_png` recommends the same light neutral edges as the
  skill instead of a different set.
- **Imports open in their own workspace**, named after the file, as Gephi's File > Open
  does, so files with timestamps or integer ids import next to any open graph. An empty
  workspace left open is removed. `mode="append"` adds a file to the current workspace.
  Gephi's import warnings come back as `import_issues`.
- Partition colours no longer repeat. Past the eight base colours each group gets its own
  generated colour, and a note says when there are too many groups to tell apart.
- Gephi's per-column filters have plain names such as "Equal: group String (Node)". Their
  Non-null and Partition Count versions were unreachable by name before.

### Fixed
- "Project saved" is reported only once the file is on disk. Saving into a folder that does
  not exist is refused at once instead of waiting a minute, and saving no longer blocks
  Gephi's window.
- A value written to a column named by its title lands in that column instead of a new one.
- A refused column edit or time change no longer takes an undo snapshot. There is one undo
  point, and a snapshot of the unchanged graph replaced the one that undid the change before.
- Appending a file whose time format or id type does not fit the workspace says to import it
  into its own workspace instead.
- On Gephi 0.11.3 and later, new projects and workspace changes (new, switch, delete,
  duplicate, rename) run off Gephi's interface thread, as Gephi asks. Gephi had logged a
  warning for each, saying it would become an error. Earlier Gephi versions keep running them
  on the interface thread, as their own menus do.
- `gephi_export_screenshot` could open Gephi's save dialog and time out on a Gephi that asks
  where to save screenshots, which is Gephi's default. A capture that produces nothing is
  now tried once more.
- **Gephi's Welcome window closes when work starts.** Started right after launch, a session
  could build its graph behind Gephi's Welcome window, which stayed open over the result.
  The first request that does work now closes it, as its own close button does; a Welcome
  reopened later from the Help menu is left alone.
- **Names with accents survive.** Node ids, labels and values sent to Gephi were read as
  plain ASCII, so "Tomás" became "Tom??s" and later calls could not find the node. The
  plugin now reads every request as UTF-8, and the server says so in each request, which
  also fixes older plugins.
- `gephi_whatif` and `gephi_profile_graph` report average path length again; Gephi names
  it differently from what the server looked for, so it was silently left out.
  `gephi_whatif` also compares the share of nodes in the largest component. Its
  description no longer promises a community count Gephi does not supply.
- The probe for betweenness ignoring edge weights read its values under a name nodes do not
  carry, so it compared two empty readings and reported the defect without measuring it. It
  now reads the values; the defect is confirmed. A new probe checks eigenvector centrality
  against an exact calculation.
- **The skill** now teaches on the network the person is looking at, in plain words;
  searches on part of a name before calling someone absent from a graph; and caps sizes when
  a few nodes dwarf the rest.
- **The Claude Code plugin's safeguards now apply.** The check that Gephi is running before
  a graph change, the agents' tool lists and the commands' pre-approved tools named the
  tools as they appear for a server registered by hand, so under the plugin the check never
  ran, the read-only agents could use every tool, and each command asked permission for
  every Gephi call.
- **Dynamic statistics now run properly, or say why they cannot.** Dynamic # Nodes, # Edges,
  Degree and Clustering Coefficient used to report success without computing anything. They
  now run over the network's timeline. They need a window and a step (tick) in the network's
  time units; without them, or on a network with no time data, they are refused with a
  message giving the network's time range, instead of starting a loop that never ends.
- Extracting the giant component could leave the node table locked on graphs whose component
  column has an unusual name, which froze Gephi's interface the next time a panel listed the
  columns.

## Workflow packages 1.17.2

### Changed
- The macOS freeze when opening Gephi's Overview tab is fixed in Gephi 0.11.3. The assistant
  now suggests updating instead of asking you to quit accessibility tools, which is only
  needed on 0.11.2 and earlier.
- The note on ForceAtlas 2 coordinates becoming invalid says Gephi 0.11.3 fixed one cause,
  and the README and skill recommend Gephi 0.11.3.

## MCP server 1.19.2 / Java plugin 1.3.3 / workflow packages 1.17.1

### Fixed
- **Misspelled layout settings are reported.** A setting name that matches no property of the
  layout used to be dropped without a word, so the layout ran on its default and nothing
  said so. Plugin 1.3.3 lists such names in `unapplied_params` with a warning, for both
  running and configuring a layout, and the server passes it through.

### Changed
- The skill and the layout tool credit their sources for the layout procedure, contrast
  advice and reading rules: Mathieu Jacomy's ForceAtlas 2 tutorials, and Venturini, Jacomy,
  and Jensen (2021) for LinLog. The reading guide lists the tutorials as a source to recommend.

## MCP server 1.19.1 / workflow packages 1.17.0

### Changed
- **Layouts separate groups better.** ForceAtlas 2 now runs in two passes: tune with LinLog
  off, then switch LinLog on with the scaling divided by about 20 and run longer. Gravity is
  small and in strong mode, which holds islands in frame without crushing the network. The old
  single LinLog pass with large scaling values left groups in a blob on larger networks. The
  skill, the layout guide, the tool description and every workflow now give the same settings.
- **Dissuade Hubs is off by default.** It was switched on for every network over 300 nodes
  and recommended for hub-and-spoke networks. It only acts on directed networks, where it
  pushes accounts that send many links but receive few to the edge and hides the groups. The
  profile's hub-and-spoke flag now says to leave it off.
- **Edges are quieter by default.** Maps draw edges in a light neutral close to the
  background, straight unless direction matters, so the groups read first. Coloring edges by
  their source community is still available as a deliberate choice. Labeled exports size
  labels with their nodes.
- **Stable cores are not treated as proof of communities.** Small stable cores appear even in
  a randomly wired network. The assistant now judges by stability and by how large the biggest
  cores are, and names only large cores whose members make sense together.
- **New reading rules.** A round blob does not prove a network has no groups. Hide the
  community colors before naming groups. Where a disconnected island sits means nothing. The
  empty space around a hub is made by the layout. The assistant also asks where a map will be
  shown before the final layout, and stops changing the layout once you have started reading it.

### Fixed
- Several workflows set `barnesHutOptimize`, which Gephi does not recognize, so the setting
  never took effect. They now use `barnesHutOptimization`.
- The layout guide's overlap pass used `preventOverlap`; the setting is `adjustSizes`.

## Workflow packages 1.16.1

### Fixed
- **The statistics guide no longer calls modularity above 0.3 significant.** It graded
  scores from weak to very strong, which contradicted the skill: random graphs with the same
  degrees score 0.3 to 0.6. It now says the score alone never shows strong communities and
  points to `gephi_community_stability`.
- **The tool reference had the resolution backwards.** Raising Gephi's resolution gives fewer,
  larger communities, not more.
- **The analyze-network workflow checks stability** before reporting communities, instead of
  interpreting the modularity score on its own.

## MCP server 1.19.0 / Java plugin 1.3.2 / workflow packages 1.16.0

### Fixed
- **Modularity no longer runs forever.** Gephi's community detection occasionally never
  converges (gephi#1630) and kept a CPU core busy until Gephi was restarted. Plugin 1.3.2 stops
  a run after 45 seconds (`GEPHI_MODULARITY_DEADLINE`), and the server runs it again once and
  says so (`reruns_after_nonconvergence`). A stopped run leaves the previous partition in the
  column, and the server never reads it back as a result. On a 2,919-node reply network about 3
  runs in 100 did not converge. The server still works with plugin 1.3.0 and 1.3.1, without the
  deadline.
- **`gephi_community_stability` finishes on large graphs.** It never finished on a network of
  about 3,000 nodes; it now takes about 5 seconds for 20 runs. Repeated runs get a deadline
  scaled to how long the first run took, so a run that does not converge costs seconds, not
  minutes.
- **`gephi_community_stability` can run twice on the same graph.** The second run used to report
  that its column could not be written.

### Changed
- **`gephi_community_stability` measures stability differently, and reports lower numbers.**
  A node's stability is now the chance that a node grouped with it in one run is grouped with it
  in another. The old score also counted every node it was never grouped with, which made almost
  every node look stable on a large graph: a reply network whose 20 runs gave 20 different
  partitions scored 0.97 before and scores 0.41 now.
- **New: stable cores.** Groups held together in at least 90% of runs are reported
  (`stable_cores`) and written to a `stable_core` column (-1 for nodes in no core). When the
  consensus partition chains most of the graph into one group, `consensus_warning` says so and
  points to the stable cores.
- Per-node stability is written to a `community_stability` column. On graphs over 50 nodes the
  reply carries summaries and the least stable nodes instead of every node's score and every
  group's members (141,000 characters on 2,919 nodes, now about 1,500).
- **`gephi_profile_graph` reports reciprocity** for directed graphs, the share of ties that are
  returned, and flags a network where fewer than 10% are.
- **Workflow packages:** the skill no longer lets the assistant call communities strong from a
  modularity score. Random graphs with the same degrees score 0.3 to 0.6. The assistant checks
  stability before naming communities, and reads a mostly one-way network as people addressing
  hubs rather than conversing. The community-detection workflow now includes the stability check.

## MCP server 1.18.2 / Java plugin 1.3.1 / workflow packages 1.15.1

### Fixed
- **The methods record no longer empties during undo snapshots, what-if runs, or a
  failed workspace duplicate.** Figures exported afterwards keep a complete legend.
- **Workspace copies no longer pile up.** The copies that `gephi_snapshot` and
  `gephi_whatif` make are removed when a call is cancelled, times out, or fails partway.
  The server removes only the copy Gephi reports making, never a workspace you had before.
  If a duplicate times out, the server keeps checking for a late copy for up to 30 seconds
  (`GEPHI_DUPLICATE_GRACE`).
- **A snapshot whose rename failed no longer claims it can be undone.**
- **A sync layout stopped with `gephi_stop_layout` now reports `stopped`** instead of
  `completed`.
- **Claude Desktop: the bundle no longer needs Python on your machine.** It runs on the
  `uv` runtime Claude Desktop provides. The first launch downloads the server's
  dependencies, which takes a few seconds.

### Changed
- **Graph-changing tools now run one at a time**, so parallel calls from an assistant
  cannot interleave their edits. A change sent while a sync layout runs waits for the
  layout to finish (at most 5 minutes); call `gephi_stop_layout` to go sooner. Read-only
  tools do not wait, except during `gephi_whatif` and `gephi_compare_workspaces`, so they
  always read your own graph and never a temporary copy.
- **Java plugin 1.3.1: imports keep the file's positions and sizes exactly.** Gephi used
  to rescale imported graphs. GEXF and GraphML files now open as saved, including
  coordinates beyond ±5000. A file whose coordinates all fall between 0 and 1 opens as a
  tight cluster; run a layout to spread it out. Install the new `.nbm` to get this; the
  server still works with plugin 1.3.0.
- The Claude Desktop bundle's dependencies are locked when it is built, so every install
  gets the same versions.
- The README is shorter, built around a three-step install.


### Fixed
- **`gephi_community_stability` reported a failed write as a successful one.** It issued
  the two calls that write the consensus partition and checked neither response, so when
  the write path was unavailable it still returned `consensus_column` and
  `consensus_communities` while the column existed on no node. It now reports
  `consensus_write_failed` with the detail instead. The stability numbers were never
  affected.
- **`gephi_whatif` erased the session's methods record.** It duplicates a workspace, edits
  the copy, deletes it, and returns, and those workspace calls trip the rule that clears the
  styling record when the graph changes. The caller comes back to the same graph, so the
  record is now saved and restored around the run. Left unfixed, running a counterfactual
  emptied `gephi_session_receipt` and the next figure exported with an incomplete legend.
- **`gephi_community_layout` raised an error on directed graphs.** Community members the
  breadth-first walk cannot reach were added to the traversal's depth and parent maps but
  not to its ordering, which every later step is built from. On a directed graph that branch
  is the norm rather than the exception, so the layout the graph profile recommends for
  tree-like networks could not run on them.

### Changed
- The README's component table said the server exposes 112 tools; it exposes 113.
- The reading-network-maps reference dated the Gephisto paper 2022 with a shortened title.
  Corrected to 2024, the version of record, with the full title.

## Packaging: PyPI project renamed to `gephi-ai`

### Changed
- The MCP server is published on PyPI as `gephi-ai`. Install with `uvx gephi-ai`.
  1.18.0 is the same code as `gephi-mcp` 1.18.0.
- The MCP server name is unchanged. Tools stay `mcp__gephi-mcp__gephi_*` and existing
  permission allowlists keep matching.
- `gephi-mcp` stays installable at 1.18.0 and receives no further releases. Switch the
  package name to keep getting updates.

### Fixed
- The server read its own version under the old distribution name and reported `0.0.0`.
- The editable install did not place the project root on `sys.path`, so `pip install -e`
  resolved imports only from inside `mcp-server/`.

## MCP server 1.18.0 / claude-plugin 1.15.0

### Added
- **`gephi_export_figure`.** Exports the map, builds the key, and writes both as
  one figure: a PDF and a PNG at 300 dpi. Joining a Gephi export to its legend
  had been left to whoever was driving, so the caveats that make a figure honest
  were remembered or not. `partition_column` reads each group's colour back off
  the graph, so a reopened project or a palette Gephi chose itself still gets a
  correct key; `extra_channels` carries a channel this server does not own (a
  plugin's shape mapping, say) by naming a glyph rather than a plugin, so it
  couples to nothing; `detail_column` adds a page of magnified crops whose
  graph-to-pixel transform is checked against the image and dropped with a
  warning if it cannot be trusted. `title` and `notes` are never generated, and
  the result reminds the caller when no reading rules were supplied. It runs the
  same diagnostics as `gephi_visual_qa` and reports them, because the composer
  draws whatever Gephi currently renders and an unstyled map would otherwise
  become an unreadable figure without complaint.

- **A first-class Codex plugin package.** `plugins/gephi-network-analysis/`
  bundles the pinned local MCP server, the complete Gephi reference skill, and
  focused Codex skills replacing all eleven Claude slash commands and four custom
  agents. `.agents/plugins/marketplace.json` makes the package installable from
  this repository.
- **Codex package validation.** CI checks manifest/marketplace consistency,
  skill frontmatter, command-to-skill parity, and synchronized plugin/MCP versions.



## claude-plugin 1.14.1

The Gephi skill named a layout tool that does not exist. `SKILL.md` and
`references/layout-guide.md` told the model to call `gephi_list_layouts`; the
tool is `gephi_get_available_layouts`, so listing layouts from the skill's
instructions failed. The correction had shipped under the unchanged version
1.14.0, leaving two different contents installable under one version number.
This releases it as 1.14.1 so the two are distinguishable.

## Java plugin 1.3.0 / MCP server 1.17.0 / claude-plugin 1.14.0

The Gephi plugin is now named **Gephi AI**. The module identifier changed from
`gephi-mcp` to `gephi-ai`, so this is a fresh install rather than an upgrade:
remove the old "Gephi AI (MCP)" module before installing, or Gephi will load both
and they will contend for the same port. Future updates upgrade normally. The
PyPI package is unchanged and is still `gephi-mcp`.

### Security
- **A web page you visited could drive the API.** The only guard was the `Host`
  header, which blocks DNS rebinding but not an ordinary cross-origin `fetch`:
  the browser sends a loopback `Host`, a `text/plain` body is CORS-safelisted so
  no preflight is issued, and although CORS hides the reply the side effect has
  already happened. `POST /graph/clear` and the export endpoints, which write to
  a caller-supplied path, were reachable that way. Requests carrying `Origin` or
  `Sec-Fetch-Site` are now refused; browsers set both and page JavaScript can
  forge neither, while local clients send neither.

### Added
- **A user interface.** Tools, Gephi AI Server shows whether the server is
  running and on which URL, starts and stops it, and changes the port without
  editing `gephi.conf`. A failed bind now raises a visible dialog instead of
  dying silently in the log, which mattered because port 8080 is contested.
- **Read and export views are now declared.** Responses carry `view`,
  `filter_active`, and, when a filter is active, both the full and visible node
  and edge counts. An optional `visible` parameter chooses the view; every
  endpoint keeps the view it used before when the parameter is absent.

### Fixed
- **Stopping and restarting the server from the Tools menu broke every later layout.**
  Stopping shut down the layout executor for good, and because the service is a singleton,
  starting again handed back the same dead one. Every subsequent layout failed for the rest
  of the session, reported only as "Layout already running".
- **Importing a file silently rewrote the sizes in it.** Every imported node above size 30
  was clamped to 30, so importing a GEXF and exporting it again changed the user's data
  without asking. Capping is now opt-in through `max_node_size`, off by default, and the
  reply reports how many nodes it changed.
- **Importing ran entirely on the UI thread.** A large file froze Gephi, then exceeded the
  15-second budget and told the caller the interface was unresponsive and to quit and reopen,
  while the import was still running and went on to succeed. It runs on the calling thread now.
- **The source distribution shipped one machine's probe verdicts.** `caveats.local.json`
  was excluded from the wheel but not from the sdist, because the exclude was set on the
  wheel target alone and being gitignored does not keep a file out of an sdist. The 1.16.1
  sdist on PyPI carries it, which is the release that set out to fix exactly this for the
  wheel. The exclude now applies to every build target, and `scripts/verify-artifact.sh`
  builds and inspects the sdist as well as the wheel, since a release publishes both.
- **Screenshot export left Gephi's own screenshot settings pointing at a deleted directory**,
  with auto-save on, so the toolbar screenshot button silently saved nowhere. `ScreenshotController`
  exposes no getters, so the previous values cannot be read back and restored; auto-save is
  turned off and the directory pointed somewhere real instead, which returns the button to its
  normal save-dialog behaviour.
- **Eleven operations blocked the UI thread for up to 15 seconds** while polling
  for the graph lock. Under contention the caller was told Gephi was wedged and
  to restart it, when it was merely waiting; worse, the abandoned task completed
  afterwards, so a client that retried applied a destructive operation twice.
  These run on the calling thread now, as the graph model never required the UI
  thread. A statistic, including its chart rendering, was on that thread too.
- **Filters silently disagreed with statistics.** The inline GEXF export honours
  the visible graph while `/graph/stats` reported the full one, so with a filter
  active a tool could compute over 200 nodes and present them as 5,000. Both
  ends now declare which view they used.
- **A failed filter call still changed the graph.** The query was added before
  the action was validated, so an invalid action returned an error having
  already filtered the visible view.
- **A filter reported the wrong result.** Counts were read before the view
  finished swapping, so it claimed nothing had been removed when it had removed
  half the graph. It now waits for the view to settle, and says so when it could
  not.
- **A layout that threw skipped `endAlgo()`**, where Gephi releases the graph
  model and column observers, and `stopLayout` interrupted mid-iteration, which
  can strand a read lock permanently. `layoutRunning` could also stick on,
  refusing every later layout for the rest of the session.
- **The export background colour was process-wide and permanent.** One call
  supplying it tinted every later PNG export in every workspace, overriding
  Gephi's own Preview panel. It is read from the preview model at export time.
- **A statistic reported success having applied none of its parameters.** A
  misspelled name is no longer indistinguishable from a correct run.
- `DELETE /workspace/delete` documented a JSON body it could never read.
- Console banner output and stack-trace printing removed from the installer; a
  start/stop race could leave a server nothing could stop.

### Changed
- Per-request logging moved from INFO to FINE. A client polling `/health` filled the Gephi
  log for a whole session. Start and stop stay at INFO.
- `/health` reports the version from the module manifest rather than a literal, so it cannot
  drift from the POM.
- Click capture is installed at startup, so clicks made before an assistant
  connects are recorded. It no longer switches the mouse to rectangle selection,
  which would have changed the tool for every user on every launch.

## MCP server 1.16.1 / claude-plugin 1.13.1

### Fixed
- **Probe verdicts no longer travel in the package.** A verdict says whether a
  Gephi defect is present on one install. Recorded in the shipped register it
  became a claim about every install: caveats a probe did not reproduce were
  silenced for users whose Gephi was never tested, and caveats it did reproduce
  carried the line "Reproduced on this Gephi" on machines nobody had touched.
  Verdicts now go to `caveats.local.json` beside the register, which is merged
  when present, gitignored, and excluded from the wheel. A fresh install reports
  every entry as unverified, which is the truth until you run the probes.
- **The tools added in 1.15.0 and 1.16.0 are now documented.** They were counted
  in the totals but described nowhere, so an agent reading the skill or the tool
  reference had no way to know they existed.

### Added
- Two documentation tripwires: every registered tool must appear in the tool
  reference, and the README's category counts must sum to the number of tools
  actually registered. Both fail the test suite rather than drifting quietly.

## MCP server 1.16.0 / claude-plugin 1.13.0

### Added
- **`gephi_compare_workspaces`** reports what changed between two versions of the
  same network held in two workspaces: which nodes and edges arrived, which left,
  and, when given a numeric column, which of the nodes present in both grew and
  which shrank. Answering this in Gephi means exporting both sides and comparing
  by hand. Two graphs sharing no nodes are reported as a likely identifier
  mismatch rather than as total turnover, since that is far more often the cause.
- **`gephi_bipartite_layout`** places each mode of a two-mode network in its own
  column, so people-by-events or authors-by-concepts data reads as what it is
  instead of as one undifferentiated cloud.
- **`gephi_bipartite_projection`** collapses a two-mode network onto one mode,
  joining nodes that share a partner and weighting by how many they share. This
  is the standard way to analyse two-mode data as a social network and Gephi
  cannot do it at all. The projection is built in a new workspace, so the
  original survives alongside it.

### Note
- Gephi has no concept of a node's mode, so the column separating the two modes
  is named by the caller. A column holding more than two values is refused rather
  than guessed at, and an edge joining two nodes of the same mode is reported as
  evidence the data is not bipartite rather than folded in silently.

## MCP server 1.15.0 / claude-plugin 1.12.0

### Added
- **Statistics now carry what is known about them.** Several of Gephi's measures
  have long-standing defects its interface never mentions: the modularity
  resolution parameter is applied as the reciprocal of the convention in the
  paper the dialogue cites, so a reported resolution does not mean what a reader
  of that literature will assume, and the centrality measures do not use edge
  weights. A result affected by a known defect now comes back with a note saying
  so. Notes are conditioned on the call and the graph, so nothing appears on a
  result it does not apply to, and a clean result is unchanged.
- **The defect register verifies itself against your Gephi.** These defects were
  reported against older releases, and an open issue is evidence that nobody
  closed it rather than proof the bug survives. A note is asserted only once a
  probe has reproduced the defect on the Gephi in front of you. Run the probes
  with `GEPHI_PROBE=1` to record verdicts for your own install; a probe that
  cannot measure records nothing and leaves the entry marked unverified.
- **`gephi_community_stability`** runs community detection repeatedly and reports
  which groups hold up: how many genuinely distinct partitions appeared, a
  stability score per node, and the nodes whose membership never settled. Gephi
  runs detection once and presents the partition as the answer; it is one draw.
  The consensus partition is written to its own column, leaving the run you
  already had intact.
- **`gephi_export_legend`** writes an SVG key for the current map, naming the
  column each visual channel encodes, its groups and their swatches, and the
  range a size mapping spans. Swatch colours are read back from the graph,
  because Gephi assigns a palette itself when none is given. It refuses when no
  mapping has been applied through these tools rather than guessing.
- **`gephi_session_receipt`** reports how the current figure was made — mappings,
  statistics and their parameters, layout and its settings, and versions — in a
  form that can be pasted into a methods section.
- **Network-level centralization** in the structural profile, so two networks can
  be compared rather than only nodes within one.

### Note
- The legend and the receipt describe what was applied through gephi-ai. Styling
  done by hand in the Gephi window is not visible to them, and both say so.

## MCP server 1.14.3 / claude-plugin 1.11.5

### Fixed
- **Trackpad zoom in the in-chat view was far too sensitive.** sigma applies a
  full zoom step (1.7x) to every wheel event, and a trackpad sends dozens of
  small events per gesture, so a light two-finger scroll zoomed by orders of
  magnitude. The view now handles the wheel itself: zoom scales with the
  distance scrolled (a 120 px scroll is about 1.35x), is capped per event,
  treats pinch a little stronger than scroll, and stays anchored at the
  pointer.

## MCP server 1.14.2 / claude-plugin 1.11.4

### Fixed
- **"Ask about it" in the in-chat view now always does something visible.** It
  hands the question to the chat through the `ui/message` request, which a host
  may decline or leave unanswered; the app ignored both, so the button appeared
  dead in hosts that do not implement it. It now reports "Sent to chat" when the
  host accepts, and otherwise puts the question into the model context, copies
  it to the clipboard when the sandbox allows, and shows it in the panel so the
  person can paste it. Host error responses are now surfaced to every request
  rather than resolving as nothing.

### Added
- **Instructions and registration for other agents.** `AGENTS.md` and
  `GEMINI.md` (identical) and `CLAUDE.md` at the repository root give coding
  agents the fallback chain: use the `gephi_*` tools if present, otherwise
  register `uvx gephi-mcp` (`claude mcp add`, `codex mcp add`,
  `gemini mcp add -s user`), and in all cases Gephi Desktop must be running
  with the plugin. The README gains the same commands and a table of skill
  directories for Codex, Cursor, and Copilot, and the skill names tools by
  their bare `gephi_*` names, with the Claude Code prefix mentioned once, so
  its guidance reads correctly in any agent. Tests assert that the three
  files exist, that `AGENTS.md` and `GEMINI.md` match, that the commands are
  present, and that the skill prose carries no Claude-only prefix. The
  registration commands for Codex and Gemini follow the forms used by the AI
  Anthropology Toolkit; they were not run on this machine, which has neither
  CLI installed.

## MCP server 1.14.1 / claude-plugin 1.11.3

### Fixed
- **The in-chat view asks the host for a frame tall enough to hold a map.**
  Hosts size the app's iframe from the size the app reports, and a page whose
  content is positioned absolutely reports almost nothing, so inline frames
  came up around 300 px tall and the whole graph collapsed into a strip of
  overlapping captions (seen in Cowork). The app now requests a height between
  360 and 640 px, within whatever maximum the host states. When a host keeps
  the frame short anyway, a compact layout takes over: the legend becomes a
  one-line strip along the bottom, captions shrink, and the map is refitted
  to the space, instead of colliding.
- A container resize could leave the previous frame unpainted until the next
  camera move; every layout change now forces a redraw.

## MCP server 1.14.0 / claude-plugin 1.11.2

### Changed
- **The in-chat graph view (MCP App) now looks like a Gephi map.** Four defects
  made the old view read as a set of solid blobs: Gephi node sizes were drawn as
  raw pixel radii, so each community collapsed into one disc; edges were
  full-opacity straight gray lines; cluster captions never rendered because the
  caption column was passed by id while the exported attributes are keyed by
  title; and the chrome was generic white with no legend. Now: sizes are
  rescaled to the view (square root, keeping the ranking); edges follow the
  preview settings the person set in Gephi (opacity, curved, colored by source
  or mixed), which `gephi_view_graph` reads and passes along; the caption
  column is resolved by id or title; and the view has a legend column (color,
  group name, count; click to highlight a group), search by label, hover
  highlighting of a node's neighborhood, zoom controls, fullscreen, and the
  host's theme (dark mode and its fonts through the host style variables).
  Default node labels stay off unless Gephi's label setting is on; highlights
  label only the top-degree nodes so a group does not become a wall of text.
- **The view and Gephi Desktop now point at the same thing.** A node's panel
  has "Show in Gephi" (`gephi_focus_view` centers Gephi's camera on it and
  highlights it), and the app keeps the model informed of what the person is
  looking at (the graph, the grouping, a highlighted group, a selected node)
  through `ui/update-model-context`, so "why is this cluster here?" needs no
  re-explanation.

### Fixed
- Translucent edge and node colors were composited additively (blue rendered as
  cyan, orange as yellow); colors are now premultiplied for sigma's blending.

## MCP server 1.13.1 / claude-plugin 1.11.1

### Fixed
- **`gephi_claim_record` no longer advertises itself as read-only.** It never
  changes the graph, but its `export` parameter writes a file, and
  `readOnlyHint` promises a host that nothing in the environment changes, so a
  host honoring the hint could have skipped confirmation on a file write. It
  now carries the same annotation as the export tools: neither read-only nor
  destructive. Caught by a post-commit review of 1.13.0.

## MCP server 1.13.0 / claude-plugin 1.11.0

### Added
- **`gephi_claim_record`: every verified claim now comes with receipts checked
  against the graph.** `/verify-claim` used to return a paragraph: the verdict,
  a number, a caveat. Anyone asked to "show me" had nothing to show. The
  claim-verifier agent now hands the server the claim, the metric, the verdict,
  the node ids it cited, and the numbers it cited; the server re-reads those
  nodes from Gephi, confirms they exist and that the cited values match the
  live ones, and returns a structured record with the evidence nodes by label,
  a one-sentence caption for a figure or methods appendix, and an optional JSON
  export (`/verify-claim "<claim>" path.json`). A record whose numbers do not
  match the graph is marked `verified: false` and says so; the verdict is never
  altered by the tool. This is the structured form every host gets as text;
  a clickable evidence view can render the same record later.

### Changed
- **Three tool descriptions rewritten so their first sentence works as a search
  key.** Hosts that load tools on demand (Claude Code) match on the opening
  sentence; `gephi_export_screenshot` opened with a 180-character sentence,
  and `gephi_query_nodes` / `gephi_query_edges` said only "with pagination"
  without saying what the tools are for. Ships with the next server release.

## claude-plugin 1.10.1

### Changed
- **`/visualize` is now the map-making command, and `/beautify` is gone.** In
  1.10.0 `/visualize` had become an alias of `/export-map`, which left the
  most natural word for "turn this graph into a map" pointing at export alone.
  It now does what the name says: it dispatches the layout-iterator agent to
  lay out, size, color, check, and export the graph in place, which is what
  `/beautify` did. `/export-map` remains the
  export-only command. `/beautify` has no alias; the name lasted one release
  and its job now has the better name.

## MCP server 1.12.0 / claude-plugin 1.10.0

### Fixed
- **Every fresh install had been failing since the MCP Python SDK 2.0 release**
  (issue #5). `pyproject.toml` allowed `mcp>=1.0.0` while the server imported
  `mcp.server.fastmcp`, which SDK 2.x removed, so `uvx --from gephi-mcp==1.11.0`
  resolved the newest SDK and died on the first import with
  `ModuleNotFoundError: No module named 'mcp.server.fastmcp'`; Claude Code
  reported it as `Failed to reconnect ... -32000`. Existing installs with a
  cached 1.x SDK kept working, which is why it went unnoticed for a month.

### Changed
- **Migrated to MCP Python SDK 2.x** (`mcp>=2.1,<3`): `FastMCP` is now
  `MCPServer`, and `CallToolResult` takes `structured_content` / `is_error`
  (Python field names only; the wire format is unchanged). The SDK serves both
  the 2026-07-28 protocol and the 2025-era `initialize` handshake that Claude
  Code and Claude Desktop send today; the release was verified over stdio with a
  raw 2025-06-18 handshake, with the SDK's own client, and with the live smoke
  test against Gephi 1.2.17 (126/126 tools pass). The `ui://gephi/graph-view`
  MCP App resource and its tool metadata carry over unchanged.
- **Every tool now carries annotations** (`readOnlyHint`, `destructiveHint`,
  `idempotentHint`, `openWorldHint`), classified by effect on the Gephi
  workspace: 24 read-only tools, 18 destructive ones (each already
  auto-snapshots for `gephi_undo`), the rest add or restyle without removing.
  Hosts that honor annotations can skip confirmation for reads and ask before
  `gephi_clear_graph`. Tools register through one helper so a new tool cannot
  ship unclassified.
- **`tools/list` and `resources/list` advertise a one-hour public cache hint.**
  105 tool schemas are about 77k characters; a host that honors the hint stops
  re-fetching them every session.
- **Server startup no longer pays for nltk.** `text_network` imported nltk and
  probed three corpora at module import, which every server process paid
  (about 1.4 s) before a single tool could run. The probe now runs on first
  use of lemmatization and is memoized; `import text_network` went from 1.4 s
  to 0.02 s. `LEMMATIZATION_AVAILABLE` still reads the same from outside.
- **`gephi_visual_qa` flags a graph that has been loaded but never laid out or
  styled** ("looks untouched": every node the same size and color). Exporting
  such a graph gives the block of overlapping default nodes rather than a map.

### Added (claude-plugin)
- **`/explore`**: the `/import-and-explore` flow for a graph that is already
  open in Gephi. It takes no file path; open the file in Gephi first and run
  the command on the current workspace.
- **`/export-map`**, the new name of `/visualize`. The command exports; laying
  out and styling live in `/beautify` and `/analyze-network`, and the old name
  suggested otherwise. It now checks `gephi_visual_qa` first and, on an
  untouched graph, offers `/beautify` before exporting. `/visualize` remains as
  an alias for one release.
- **`/community-detection` asks which method to run before running it**:
  modularity optimization with Louvain (Gephi's built-in) or Leiden (through
  the CWTS Leiden plugin, via `gephi_run_statistic`), or stochastic block
  model inference. The last is not implemented in Gephi, so the command says
  so and names graph-tool as the route instead of substituting a different
  method silently.

## Java plugin 1.2.17 / claude-plugin 1.9.32

### Fixed
- **Layouts ran on zeros instead of Gephi's defaults — OpenOrd collapsed the
  graph, Yifan Hu did nothing at all.** `findLayout()` returned
  `builder.buildLayout()` directly, and nothing in the plugin ever called
  `resetPropertiesValues()` — the method where Gephi actually installs a
  layout's defaults, which the desktop UI invokes when you select a layout in
  the panel. Every property the caller did not explicitly pass was therefore
  left at its Java zero-value. Measured on a 40-node graph: a bare
  `gephi_run_layout("OpenOrd")` put **all 40 nodes at (0, 0)**, because
  `Layout Size` was `0` and the output coordinate space had zero span; a bare
  `gephi_run_layout("yifanhu")` was a **complete no-op**, returning node
  positions byte-identical to before the run because `optimalDistance`,
  `initialStepSize`, and `stepRatio` were all `0`. Both reported
  `success: true`, so the only symptom was a silently wrong picture. ForceAtlas 2
  was never affected — its builder self-initializes, which is why the workhorse
  layout looked fine and the bug survived this long; the documented "large graph"
  workflow (Yifan Hu pre-pass, then FA2) had been quietly degrading to FA2-alone.
  `findLayout()` now attaches the graph model and calls `resetPropertiesValues()`
  before returning, in separate try blocks so a missing graph model cannot skip
  the reset. The graph model goes on first because size-dependent defaults read
  it (FA2 picks scalingRatio 2.0 vs 10.0 off the node count). Callers now only
  pass the properties they actually want to change.
- `gephi_get_layout_properties` consequently reported an un-reset instance's
  zero-values as though they were current settings or defaults, and — because
  every call built a fresh layout — never reflected a value set on a previous
  call. It now reports real defaults.

### Added
- `LayoutDefaultsTest` (3 tests, 48 total) pins the premise directly against the
  real Gephi layout classes: OpenOrd and Yifan Hu genuinely arrive on zeros,
  `resetPropertiesValues()` genuinely clears them, and ForceAtlas 2 genuinely
  self-initializes. Asserting the *before* state means that if a future Gephi
  release starts self-initializing these layouts, the test fails loudly rather
  than the fix quietly becoming redundant. Adds `layout-plugin` as a test-scoped
  dependency (at runtime these classes come from the host Gephi install).

### Changed
- **Skill: corrected the modularity resolution direction, which was backwards.**
  `statistics-guide.md` claimed resolution < 1.0 gives fewer, larger communities
  and > 1.0 gives more, smaller ones. It is the opposite. Verified on a graph
  built with 8 tight groups paired into 4: resolution 0.3 yielded **8**
  communities, resolution 1.5 yielded **4**. Gephi implements the
  Lambiotte-Delvenne-Barahona resolution, where raising the value *merges*
  communities — the reverse of the gamma convention in much of the modularity
  literature, which is the likely source of the error. Noted inline so it does
  not get "corrected" back.
- **Skill: OpenOrd is now documented.** It had appeared only as a name in a
  selection table with no parameter guidance at all. Adds exact property keys,
  the five-stage annealing schedule, a starting config, and the reproducibility
  caveat (output depends on seed, iteration count, *and* thread count; repeated
  runs with a fixed seed and one thread still diverged, so do not promise
  determinism). Property names are display names — `"Edge Cut"`, `"Layout Size"`,
  `"Liquid (%)"` — because OpenOrd exposes no dotted canonical names, so a
  camelCased `edgeCut` matches nothing and is silently discarded by
  `applyLayoutProperties`. Yifan Hu's camelCase keys do resolve, via the middle
  segment of `YifanHu.optimalDistance.name`.
- Skill: Yifan Hu gains `relativeStrength`, `initialStepSize`,
  `convergenceThreshold`, and `adaptiveCooling`.

## Java plugin 1.2.16 / mcp-server 1.11.0

### Added
- **`gephi_export_screenshot` (tool #105): selection-aware live canvas export.**
  `gephi_export_png` renders through Gephi's Preview pipeline, which works off
  the graph's stored data and has no concept of a live selection at all, so a
  box-drag selection could only be faked by recoloring nodes (the rest of the
  map stayed at full strength instead of dimming, visibly different from what
  the analyst actually sees on screen). This tool captures the LIVE Overview
  canvas instead, using Gephi's own built-in screenshot feature
  (`org.gephi.visualization.api.ScreenshotController`, the same backend behind
  the toolbar snapshot button) — selection highlighting, hover state, and
  current camera framing all show up exactly as rendered. `takeScreenshot()`
  is asynchronous (queued against the render engine via a `LongTaskExecutor`),
  so the Java side polls a dedicated fresh temp directory for the resulting
  file rather than assuming completion on return, then waits for the file
  size to stabilize before moving it to the requested path. Takes a `scale`
  multiplier rather than literal width/height, Gephi's screenshot API has no
  pixel-dimension control, only a scale factor on the current canvas size.
  Tradeoff documented in the tool's own docstring: this is the interactive
  Overview renderer, not the publication-quality Preview renderer, so output
  is visually rougher (no edge bundling, plainer typography) than
  `gephi_export_png`, use each tool for what it's for. `visualization-api`
  was already a compile dependency, no new Maven dependency needed. Tool
  count now 105 (README/SKILL.md/tool-reference.md/manifest swept).

### Fixed
- **`gephi_export_screenshot` actually worked only after two live-testing rounds
  surfaced real bugs, both root-caused against the real Gephi log/bytecode,
  not guessed:**
  - **`ScreenshotController` lookup was wrong.** The initial implementation did
    `Lookup.getDefault().lookup(ScreenshotController.class)`, which always
    returned null (`"Screenshot controller not available"`) —
    `ScreenshotController` is not independently registered in the global
    Lookup at all. It's only reachable via
    `VisualizationController.getScreenshotController()`, the same
    `VisualizationController` singleton `gephi_get_selection`/`gephi_focus_view`
    already use. Confirmed via `javap` on Gephi's own
    `org-gephi-visualization-api.jar`.
  - **Any write could crash the HTTP connection with zero response, unrelated
    to this feature.** `lockWrite()` only caught `InterruptedException`, so a
    `NoClassDefFoundError` (triggered live by rebuilding the plugin jar while
    Gephi was still running the previous build — a lazily-loaded class,
    `RenderPause`, failed to read from the now-different jar bytes on disk)
    skipped every `catch(Exception)` up the call chain and killed the NanoHTTPD
    connection thread outright (`curl`: "empty reply from server"). `lockWrite`
    now catches `Throwable` and converts it into a normal JSON error response,
    matching the pattern every other helper in this file already follows.
    Root-caused from Gephi's own `messages.log`, not symptom-guessed.
- **`gephi_focus_view`'s `select` response lied about what actually got
  selected.** It echoed back `select.size()` (the request) instead of the
  verified applied count — `selectNodes()` queues its effect onto the render
  engine asynchronously, so an immediate read (including the response field
  itself) could race ahead of it, and IDs that didn't resolve to a real node
  were silently counted as selected anyway. `focusView` now polls
  `getSelectedNodes()` (bounded, 1s) and reports the real, settled count.
  Live-testing this also surfaced a genuine Gephi-side limitation, not
  something in this plugin: `select`'s "custom selection" engine mode does not
  interoperate cleanly with `gephi_get_selection`'s read path (Gephi's own
  `setCustomSelection()` never clears the `rectangleSelection` flag
  `setRectangleSelection()` sets, confirmed via bytecode). Rather than paper
  over an engine-level inconsistency with more guessed code, both tools'
  docstrings now say plainly: `select` is for visual highlighting only, not
  for setting up a selection to read back later — only a real box-drag
  selection is guaranteed readable via `gephi_get_selection`.

## claude-plugin 1.9.31

### Changed
- **Dropped `/whatif`, kept `/counterfactual`.** Having two command names for the
  identical procedure (introduced in 1.9.30) was more confusing than helpful in
  practice. `/counterfactual` is now the single, self-contained command for
  testing a hypothetical edit against the loaded graph; `gephi_whatif` remains
  the underlying MCP tool name and is unchanged.

## claude-plugin 1.9.30

### Added
- **`/whatif` and `/counterfactual` slash commands.** The `gephi_whatif` tool
  (counterfactual graph surgery on a throwaway workspace copy) previously had no
  direct entry point beyond the claim-verifier agent's robustness checks. Both
  commands resolve a plain-language what-if question into an edit, run it, and
  report the diff as a hypothesis to check, never a verdict — matching the
  tool's own "measurements, not conclusions" framing. `/counterfactual` is kept
  as a separate name (the paper's vocabulary for this capability) but delegates
  to the same procedure as `/whatif`; no new MCP tool, mcp-server/nbm unchanged.

## mcp-server 1.10.0 / claude-plugin 1.9.29

### Added
- **Profile and QA enrichment: layout quality is measured, not eyeballed.** Six
  one-pass statistics folded into existing tools (no new tools; every number
  ships with a decision rule):
  - `gephi_profile_graph`: degree **Gini** (inequality) and **assortativity**
    (negative = hub-and-spoke; a strong negative raises a
    "enable distributedAttraction" flag), a **weight distribution** block when
    weights carry signal (`heavy_tailed` raises a "log-transform weights or
    lower edgeWeightInfluence" flag — the advance warning for FA2 numeric
    explosions on weighted graphs), and `clustering_expected_random` +
    `clustering_vs_random` — the configuration-model expectation for this exact
    degree sequence, so "highly clustered" is always relative to a baseline.
  - `gephi_visual_qa`: `partition.separation` — mean intra-community pair
    distance over mean random pair distance (1.0 = fully mixed, near 0 = tight
    clusters), the objective form of "did the communities separate," measured
    on the current layout for any partition (previously only reported by
    `gephi_community_layout`); `extent.outliers` + `extent.robust` — runaway
    nodes far outside the main cloud are detected (median center, 5x the
    90th-percentile radius) and `suggested_export` now frames the main cloud,
    ending the hub-and-spoke bounding-box blowout that forced Python
    centroid-cropping; non-finite positions are warned about and excluded from
    extent math.
  - `gephi_run_layout` (sync runs): a finite-positions check after every
    layout — a numerically exploded layout (non-finite or absurd coordinates,
    which Gephi reports as `success`) now returns a `layout_exploded` block
    with affected nodes and the fix instead of passing silently.

### Fixed
- **`gephi_profile_graph` never detected weighted graphs.** `parse_gexf` stores
  GEXF edge weight under `size`, but the profile read a nonexistent `weight`
  key, so `weighted` was always `false` and weight-based guidance never fired.

## mcp-server 1.9.24 / claude-plugin 1.9.28

### Added
- **One-level undo: `gephi_snapshot` + `gephi_undo` (104 tools).** Destructive tools
  (`clear_graph`, `merge_nodes`, `bulk_remove_nodes`, the filter/extract family, and
  `text_to_network` with `clear_existing`) now automatically save the workspace to a
  rolling `[undo] …` snapshot before running, and report `undo_available` in their
  result. `gephi_undo` restores the graph — nodes, edges, attributes, positions,
  appearance — exactly as it was; `gephi_snapshot` saves an undo point explicitly
  (e.g. before a sequence of per-node edits, which aren't auto-snapshotted). One
  snapshot exists at a time (taking a new one replaces the old, so memory stays
  bounded at ~2x the graph) and there is no redo. Implemented workspace-copy style
  (duplicate → rename → switch back), entirely on the Python side — no Gephi plugin
  change. Automatic snapshots are skipped above `GEPHI_SNAPSHOT_MAX_NODES`
  (default 200000) and can be disabled with `GEPHI_AUTO_SNAPSHOT=0`; a failed
  snapshot never blocks the operation itself.

## mcp-server 1.9.23 / claude-plugin 1.9.27

### Changed
- **`gephi_health_check` now shows both versions and an explicit freshness signal.**
  It reports `server_version` (the MCP server) alongside `version` (the Gephi plugin),
  plus `up_to_date: true` when the install is current or the `update` nag when it is
  behind. Previously it showed only the Gephi plugin version, which could read as
  current while the server (where the tools and the update check live) was stale.

## mcp-server 1.9.22 / claude-plugin 1.9.26

### Changed
- **`gephi_open_project` now warns that it discards the current project.** Opening a
  `.gephi` closes the current project first (needed for the load to work), which drops
  any unsaved changes in it without prompting — unlike Gephi's own File > Open. The
  docstring now says so explicitly, so the assistant offers to save (or confirm) before
  opening another file.

## mcp-server 1.9.21 / claude-plugin 1.9.25

### Added
- **Update check in `gephi_health_check`.** Once per session, health check compares
  the installed server/plugin and the Gephi `.nbm` against the latest release and, if
  behind, returns an `update` field with a surface-specific "how to update" line — so
  a stale install (the kind that silently hid `/teach` and newer tools) announces
  itself instead of failing mysteriously. Reads one canonical `latest.json` from the
  repo; fail-silent with a 2s timeout and cached per session, opt-out via
  `GEPHI_SKIP_UPDATE_CHECK=1`. Because the Claude plugin pins the server version, a
  behind-server signal also catches a stale plugin.

## mcp-server 1.9.20 / claude-plugin 1.9.24

### Fixed
- **Slow statistics no longer time out on large graphs.** `gephi_compute_betweenness`
  and `gephi_compute_avg_path_length` are all-pairs shortest paths (O(n·m)) and run
  past the default 60s request timeout on big graphs — a scale test found betweenness
  timing out at 10k nodes (it completed in ~77s, the client just gave up first). These
  tools plus `gephi_run_statistic` now use an extended timeout (`GEPHI_SLOW_TIMEOUT`,
  default 600s). The graph never wedged; only the client was cutting off early.

### Added
- **`tests/live_scale_test.py`** — a scale/perf harness running the core pipeline at
  1k / 5k / 10k with per-op timing, and **`tests/test_edge_cases.py`** — 26 headless
  unit tests for empty/directed/self-loop/parallel-edge/unicode/malformed/scale inputs.
  Live smoke harness gained integrity probes (import, save-open round-trip, GEXF
  round-trip, duplicate-workspace undo) and directed/empty edge-case scenarios.

## Java plugin 1.2.15 / mcp-server 1.9.19 / claude-plugin 1.9.23

### Fixed
- **Opening a `.gephi` project now actually loads the graph.** `gephi_open_project`
  reported success but landed in an empty workspace whenever a project was already
  open — the graphstore never deserialized, so a saved graph appeared lost (it was
  not; the file was intact). Root cause: the open did not close the current project
  first, so the load landed in a broken half-state. It now closes the current
  project before loading (as Gephi's own File > Open does) and returns the loaded
  `node_count`/`edge_count`, so an empty result is reported rather than silent.

### Changed
- Docstrings steer reversible experiments away from save/reopen round-trips:
  `gephi_duplicate_workspace` a copy and run the destructive step on the copy so
  "undo" is an instant workspace switch (no disk), or snapshot with
  `gephi_export_gexf` + `gephi_import_file`, which round-trips reliably. Noted on
  `gephi_open_project` and `gephi_filter_by_degree` (whose removals are permanent).

## Java plugin 1.2.14 / mcp-server 1.9.18 / claude-plugin 1.9.22

Makes the "point at the graph and the agent reads it" coupling work without setup.

### Changed
- **Box-drag selection is enabled automatically** at the start of a session. The
  human can drag a selection box around nodes right away and `gephi_get_selection`
  reads exactly those nodes, with no need to first pick the rectangle tool from the
  toolbar. Fires once and never overrides a mode the human later chooses.
- **`gephi_get_selection` reads through Gephi's public API**
  (`VisualizationController.getModel().getSelectedNodes()`) instead of reflecting
  into the internal render engine, so it is robust across Gephi builds rather than
  tied to one engine version.
- The selection reply now reports canvas state — `rectangle_selection`,
  `selection_enabled`, and `zoom` — so an empty selection can be explained (for
  example, the human switched mouse modes) rather than returned silently.

## Java plugin 1.2.13 / mcp-server 1.9.17 / claude-plugin 1.9.21

Two correctness fixes found by a full 102-tool live smoke test at 1000-node scale
(both invisible on small graphs). New reusable harness: `mcp-server/tests/live_smoke_test.py`.

### Fixed
- **Partition column resolved by id OR title.** `visual_qa`, `label_clusters`, and
  `community_layout` matched a partition column by its **title** while
  `color_by_partition` / `color_edges_by_partition` / `color_by_ranking` matched by
  its **id**. Gephi's modularity column is id `modularity_class` / title
  `Modularity Class`, so the canonical `modularity_class` made `visual_qa` report a
  real, strong community partition as "none" — silently misfiring the data-truth
  gate that `/beautify`, `/analyze-network`, and the layout-iterator agent depend
  on. `parse_gexf` now exposes an id/title/normalized alias map and a
  `resolve_column_key` helper; the three tools accept whichever name you pass.
  (mcp-server 1.9.17; 3 regression tests added.)
- **`set_layout_properties` no longer starts a layout.** It used to submit the
  layout to the executor as a side effect, so the natural `set_layout_properties`
  → `run_layout` sequence failed with "Layout already running." It is now
  configure-only and stages its config for the next `run_layout` of that algorithm;
  `run_layout(properties={...})` remains the one-step configure-and-run path.
  (Java plugin 1.2.13.)

## claude-plugin 1.9.20

Claude-plugin release (MCP server code unchanged). Adds specialized agents so
multi-step work runs in its own context and returns just the result, repairs a
drift in the existing analyst agent, and corrects the bundled server pin so the
plugin runs the full 102-tool server.

### Added — Agents
- **`claim-verifier`** — independently checks one plain-language structural claim
  ("she's more central than he is," "these two teams barely interact," "the org
  survives losing him") and reports **confirmed / refuted / can't-tell** with the
  actual number. Read-only; its value is independence — a fresh agent isn't rooting
  for the claim. New **`/verify-claim`** command dispatches it.
- **`layout-iterator`** — runs the whole run → visual_qa → inspect → adjust loop to
  a publication-ready map in its own context, returning the export, caption, and a
  change log. **`/beautify`** now dispatches it instead of inlining the loop.
- **`text-network-builder`** — turns free text (transcripts, field notes, survey
  answers) into a word co-occurrence network, inspecting the vocabulary and
  rebuilding with better stopwords/POS/frequency settings before layout. New
  **`/text-network`** command dispatches it.

### Changed
- **`network-analyst`** agent rewritten to be thin and defer to the gephi skill's
  reference docs rather than re-encoding analytical judgment; scoped to read-leaning
  tools (it interprets, it does not restyle) and given hard guardrails.
- All new agents and the analyst embed the same non-negotiables the skill teaches:
  never assert "scale-free"/"power-law," never read a metric in isolation, keep a
  first reading provisional, verify a claimed grouping before trusting it.

### Fixed
- **Scale-free drift** in the `/analyze-network` command: the degree-distribution
  and classification steps told the model to label distributions "scale-free /
  power-law," contradicting the skill (Jacomy 2020). Both now describe hub
  dominance as a property of *this* network and forbid the universal-law label.
- **Bundled server pin** in `.mcp.json` corrected from `gephi-mcp==1.9.1` (86
  tools) to `==1.9.16` (102 tools). The pin had lagged since the Groups C–G
  release, so the plugin was running a server that predated the filter, what-if,
  compare-nodes, edge-appearance, and text-network tools its commands and agents
  call.
- **Statistics reference** (`references/statistics-guide.md`) no longer equates a
  power-law degree distribution with a "scale-free network" — the one spot in the
  skill's own reference docs that still asserted the label the skill forbids.

## Java plugin 1.2.12 / mcp-server 1.9.16 / claude-plugin 1.9.19

Groups C–G of the integration-candidates build-out, in one plugin release —
completing the roadmap. Tool count 93 → 102. Every new API verified via `javap`
against the real Gephi module jars before building; graph-model cores TDD'd
against an in-memory `GraphModel`, runtime paths live-validated (which caught
several real issues unit tests couldn't — see Fixed and Known limitations).

### Added — Filters (Group C)
- **`gephi_list_filters`** / **`gephi_apply_filter`** — the general filter tools,
  the discover-then-apply shape of `list_statistics`/`run_statistic`.
  `list_filters` enumerates every built-in topology filter **plus a per-column
  attribute filter** for each column in the graph (static `FilterBuilder`s +
  `CategoryBuilder.getBuilders`), each with its settable properties.
  `apply_filter(name, params, action)` sets properties (a Range property takes a
  `[low, high]` pair) and applies with `action`: `select` (non-destructive
  visible filter), `new_workspace` (materialize the subgraph — the memory-safe
  path for repeated filtering), or `column` (write membership to a boolean
  column). Stack `select` calls for AND. New `references/filtering.md`.

### Added — Data Laboratory (Group D)
- **`gephi_column_value_frequencies`**, **`gephi_detect_duplicates`** — value
  distribution and duplicate-group detection over a column. Implemented as pure
  `GraphModel` cores (no datalab controller needed), so they're unit-tested
  against an in-memory model.
- **`gephi_merge_nodes`** (merge duplicates into one; destructive) and
  **`gephi_create_regex_column`** (boolean column flagging regex matches) via
  the datalab controllers.

### Added — Edge appearance + export (Group E)
- **`gephi_color_edges_by_partition`** — the edge twin of
  `gephi_color_by_partition` (color edges by relationship type / period / tier).
- **`gephi_export(file, format)`** — general export-by-format via
  `ExportController.getExporter(name)`: VNA, Pajek, DL, spreadsheet, GDF, JSON
  (UCINET/Pajek interchange, spreadsheets for non-technical readers). (`gml` is
  import-only in this Gephi build — no exporter — found by live validation.)

### Changed — Multigraph fix (Group F)
- **`gephi_add_edge`/`gephi_add_edges` accept an `edge_type` label.** Previously
  a node pair could hold only one edge (`newEdge(..., directed ? 1 : 0, ...)`
  hardcoded the type). Now a named `edge_type` creates the edge under
  GraphStore's native typed-parallel-edge mechanism (`GraphModel.addEdgeType`),
  with the duplicate check scoped to that type — so A→B can carry a "cites" edge
  AND a "coauthor" edge, while a second same-type edge is still a duplicate.
  Enables multiplex/multilayer graphs; compare layers by filtering to one edge
  type and computing modularity per layer. **Behavior with no `edge_type` is
  unchanged** (regression-tested).

### Added — Timeline (Group G)
- **`gephi_get_timeline`** — the graph's dynamic/timeline state: `is_dynamic`,
  time bounds, the `dynamic_columns` the timeline recognizes, interval state.
  Read-only; live-validated (correctly reports a dynamic import as dynamic with
  the right bounds). Reason over node/edge start/end values to narrate change
  over time.

### Known limitations (found by live validation, documented not shipped)
- **No programmatic time-window tool.** A `set_time_window` was built and then
  **removed** — driving Gephi's timeline from outside destabilizes its render
  thread in this plugin's synchronous-EDT architecture, two different ways:
  (1) the real data-level slice (`createView` + `setTimeInterval` +
  `setVisibleView`) *deadlocks* — `setVisibleView` forces a synchronous EDT
  render that wedges Gephi (the render/lock hazard the 1.2.0 write hardening
  was built for); (2) even the "safe" UI path (`TimelineController.setInterval`
  / `setEnabled`) works once, then further timeline calls time out on a
  saturated EDT. Normal writes are unaffected. Because Gephi's own shutdown runs on the EDT, a wedged timeline op also
  makes the app impossible to quit normally (Force Quit only) — so the write
  path was removed from the plugin entirely (endpoint + service method), not
  just the Python tool. `get_timeline` (read-only) ships; time-slicing is left
  to the Gephi timeline UI. Reviving a write path needs the ops wrapped in the
  viz-engine render-pause and off the EDT.
- **`gephi_apply_filter` `select`-action count is stale.** The response's
  `nodes_after`/`edges_after` read the visible graph before the filter model
  propagates in the same call, so they can report the pre-filter count even
  though the graph *is* filtered (verified: a Degree Range `[5,∞]` select shows
  `nodes_after: 339` but the exported visible graph is 64 nodes). Use
  `action="new_workspace"` or export the visible graph for an exact post-filter
  count.
- **`gephi_apply_filter` `new_workspace` doesn't materialize for property-based
  filters.** It works for parameterless topology filters (Giant Component →
  334-node workspace) but silently no-ops for filters whose property was set
  (Degree Range) — the `select` action filters those correctly, so use `select`
  (+ export the visible graph) for parameterized filters until this is fixed.

### Spike resolved — Timeline dynamic-import bug
- Reproduced live on Gephi 0.11.x: a programmatically imported dynamic GEXF **is**
  recognized at the graph-model level (`isDynamic` true, correct time bounds) —
  the feared 0.9.2-era "not recognized until save+reopen" bug does **not** block
  the data model. `TimelineController.getDynamicGraphColumns()` returns empty for
  a graph whose dynamics are node/edge *existence* (start/end) rather than
  time-varying *attribute* columns — which is correct, not the bug. (Programmatic
  data-level slicing is separately blocked by the renderer deadlock noted above.)

### Fixed
- **Range filters** (`gephi_apply_filter` with a `[low, high]` on Degree
  Range / Attribute Range) threw "Lower and upper must be the same class" —
  `org.gephi.filters.api.Range` requires both bounds to be the same `Number`
  subclass, but JSON parsing gave `Double`s that didn't match the filter's
  integer expectation. Now both bounds are coerced to the same class (Integer
  when whole, Double otherwise). Caught by live validation.
- **`gephi_merge_nodes`** threw an NPE ("columns is null") — the datalab
  controller's `mergeNodes` reads `columns.length`, so `null` fails; now passes
  empty `Column[]`/strategy arrays (reassign edges, keep the survivor's
  values). Caught by live validation.
- Health endpoint reported a stale hardcoded `version` ("1.2.5"); now tracks
  the release.

### Findings
- The candidates doc's premise that attribute filters would need bespoke wiring
  is avoided: they're reachable generically via `CategoryBuilder`, so one
  `apply_filter` covers the whole ecosystem including per-column attribute
  filters — no per-filter code.

### Tests
- New Python tool→endpoint tests (filters, data lab, edge color, export,
  get_timeline).
- 8 new Java in-memory-`GraphModel` tests: Data Lab cores (frequencies,
  duplicates incl. case-sensitivity) and the typed-parallel-edge fix (untyped
  duplicate still blocked — regression; different types coexist; same type
  blocked; batch honors per-edge type). Java suite 31 → 39, Python 137 passing.
  Tool-count guard 93 → 102.

## Java plugin 1.2.6 / mcp-server 1.9.13 / claude-plugin 1.9.16

Group B of the integration-candidates build-out — two small Desktop-controller
features. Tool count 90 → 93. Java-side (needs the rebuilt plugin + a Gephi
restart); all three tools live-validated against a running Gephi.

### Added
- **`gephi_set_selection_mode(mode)`** — sets the canvas mouse-selection mode
  (`rectangle` / `direct` / `disable`) via `VisualizationController`. Fixes a
  documented friction: the pointing feature (`gephi_get_selection`) needed the
  human to first click the toolbar's dashed-square icon; calling this with
  `rectangle` at the start of a teaching session makes box-select work
  immediately.
- **`gephi_get_perspective`** / **`gephi_switch_perspective(name)`** — list the
  top-level tabs (Overview / Data Laboratory / Preview) and switch between them
  via `PerspectiveController` (switch runs on the EDT). Brings the human's view
  to the right tab before discussing it.

### Findings
- The candidates doc's premise that `ToolController.select(Tool)` could
  pre-select the rectangle-selection gesture is **refuted**: the actual `Tool`
  SPI implementations (EdgePencil, NodePencil, Brush, Painter, Sizer,
  ShortestPath, HeatMap, Edit, NodesDragger) contain no selection tool — the
  gesture is the visualization engine's selection manager. The right mechanism
  is `VisualizationController.setRectangleSelection()`, a one-line extension of
  the controller `focusView` already uses. `ToolController` is dropped from the
  plan (its tools are manual editors with no LLM-workflow value). Verified via
  `javap` on the real Gephi module jars before building — caught before a
  wasted build.

### Tests
- 4 new Python tool→endpoint tests (selection mode default + override,
  perspective get, perspective switch). Java side is runtime-only (no
  in-memory-model core to unit-test) so it's covered by compile-against-the-real-API
  + live validation. Tool-count guard 90 → 93.

## mcp-server 1.9.12 / claude-plugin 1.9.15

First increment of the integration-candidates build-out (Group A): Python-only
orchestration that composes already-shipped tools, no Gephi plugin change. Tool
count 88 → 90.

### Added
- **`gephi_whatif(edits, include_slow=False)`** — counterfactual graph surgery.
  Duplicates the current workspace, applies hypothetical edits (`remove_node`,
  `remove_nodes`, `add_edge`, `remove_edge`) to the throwaway copy, diffs the
  structural profile before/after, and always cleans up the scratch copy — the
  real graph is never touched. Cleanup is id-correlated (survives the index
  shifts a workspace delete causes) and runs even if an edit fails. Returns
  `{diff: [{metric, before, after, delta}], cleanup}` for nodes, edges,
  density, degree, components, isolates, modularity, communities, clustering
  (+ path length/diameter when `include_slow`). For "what would removing this
  node do to path length and community structure?" scenario-testing.
- **`gephi_compare_nodes(id_a, id_b, metric)`** — deterministic two-node
  comparison on one metric (from a node's attributes or a built-in field).
  Returns which node is higher and by how much; errors clearly if the metric
  column isn't computed yet. The checkable answer to "is X more central than Y".
- **`references/claim-verification.md`** — skill reference generalizing the
  `gephi_visual_qa` partition-truth-test into a general workflow: classify a
  plain-language structural claim → run the matching measurement → report
  confirmed / refuted / **can't-tell**, with the number. Covers comparison,
  connectivity, centrality, and robustness claims, and the discipline of
  matching the metric to the word ("bridge" = betweenness, not degree).

### Changed
- The metric-panel computation is extracted from `gephi_profile_graph` into a
  shared internal `_compute_profile` helper, now used by both it and
  `gephi_whatif` — no metric logic duplicated.

### Tests
- 8 new tests (`gephi_whatif` orchestration incl. id-correlated cleanup and
  cleanup-on-edit-failure via a stateful workspace fake; `gephi_compare_nodes`
  attribute/field/tie/missing-metric paths). Suite 110 → 118 passing; tool-count
  guard updated 88 → 90.

## mcp-server 1.9.11 / claude-plugin 1.9.14

Follow-up to the self-referential-hub work below, prompted by a fair
challenge: hand-curating a stopword list (like the one used to clean up a
generic-word mega-cluster on a test corpus) solves one dataset and overfits
the next — a word that's generic scaffolding in one corpus could be exactly
the topic in another. Tested whether a structural graph metric could replace
the manual judgment call; confirmed on real data that graph-level metrics
can't, but a text-level one (peak per-document count) carries real signal,
and along the way found that one specific word had been excluded too
bluntly on that test corpus.

### Added
- **`context_snippets`** on `build_cooccurrence_graph`/`gephi_text_to_network`
  (default 0, off) — attaches short excerpts of original surrounding text to
  each `self_referential_candidates` entry, so the ~40-50% document-frequency
  gray zone (where genuinely generic words and genuinely topical hub words
  are statistically indistinguishable) can be resolved by reading real
  sentences instead of hand-grepping source text or guessing from a word list
  tuned on a different corpus. Excerpts are drawn from each word's
  *highest-count* documents first, not just the first documents it happens to
  appear in — needed to catch a word that's concentrated as a genuine
  sub-topic in a handful of documents (see Findings).
- **`peak_document_count`** on every `self_referential_candidates` entry — the
  word's single highest per-document occurrence count. On the real corpus
  that motivated this, truly generic words peaked at 12-16 in their heaviest
  document, while every genuinely topical word tested peaked at 30-175 — a
  real, consistent (if imperfect) discriminator, reported as evidence to
  weigh alongside the excerpts, not an automatic cutoff.
- 5 new tests for `context_snippets` and `peak_document_count` (110 total, up
  from 105).

### Findings
- Tested two structural alternatives to a manual stopword list — post-
  backbone degree and edge-weight concentration (a Herfindahl-style measure
  of whether a word's connections concentrate on a few strong partners or
  spread thin) — on the real corpus that motivated this. Neither separates
  generic scaffolding from a genuine topic hub: a word correctly excluded as
  generic scaffolding and a word worth keeping as a real topic landed in the
  same range on both metrics. Graph-level co-occurrence structure alone can't
  be trusted to auto-classify this gray zone.
- Caught a real mistake by re-checking with the fixed `context_snippets`
  ordering: reading two arbitrary example sentences for one word made it
  look like pure filler, supporting its earlier full exclusion from the test
  graph. But its single highest-count document used that word well over a
  hundred times and turned out to be a genuine document specifically about
  that word's own subject. The earlier blanket exclusion (documented below)
  discarded that real sub-topic along with the actual scaffolding use
  elsewhere in the corpus; there was no way to catch this without checking
  where a word was concentrated, not just where it was scattered.

## mcp-server 1.9.10 / claude-plugin 1.9.13

Direct result of reflecting honestly on a real full-text rebuild: a manual
top-frequency stopword check missed a word present in 254 of 255 documents,
because raw frequency rank can't distinguish "real topic" from "corpus-wide
scaffolding." Fixed the tool, not just the one instance.

### Added
- **`document_frequency` on every node**, and **`stats.self_referential_
  candidates`** on `build_cooccurrence_graph`/`gephi_text_to_network` — flags
  any word appearing in at least `self_referential_threshold` (default 0.5)
  of documents as a candidate self-referential/generic hub, computed
  automatically rather than requiring a manual frequency-ranking eyeball
  check (which is exactly what missed a 99%-of-documents word on a real
  corpus).
- **`exclude_self_referential`** — actually drops flagged words from the
  graph before windowing (same gap-closing treatment as `pos_filter`/
  `min_word_frequency`), rather than only reporting them. Default off
  (reporting a methodological choice like dropping half a corpus's
  vocabulary should be deliberate, not silent).
- Documented a deeper, structural finding this surfaced: on a large multi-
  document full-text corpus, a high `min_word_frequency` floor **on its
  own** can select FOR generic words, not against them — a word needs
  sustained presence across many documents to reach a high total count. On
  a real 255-article corpus this meant half the vocabulary surviving a
  frequency floor was flagged as present in most documents; modularity was
  0.47 and communities read as generic scaffolding ("Time & Temporal
  Narrative," "Everyday Speech & Quotation"). Turning on
  `exclude_self_referential` and lowering the frequency floor (no longer
  needing double duty as a generic-word filter) raised modularity to 0.60
  and produced sharply topical communities instead ("Chinese Family Firms &
  Capitalism," "Ethics, Codes & Professional Networks").
- 8 new tests for document-frequency tracking and the exclusion filter (105
  total, up from 97).

## mcp-server 1.9.9 / claude-plugin 1.9.12

### Added
- **`merge_phrases` on `gephi_text_to_network`/`build_cooccurrence_graph`** —
  detects cohesive two-word phrases ("machine learning") and merges them
  into a single node instead of leaving them as two separately co-occurring
  unigrams. A candidate pair must clear two independent tests: a
  content-bearing POS pattern (adjective+noun or noun+noun) and pointwise
  mutual information above a threshold — POS pattern alone still passes
  grammatically-adjacent-but-unrelated pairs; PMI alone would merge two
  merely-frequent unrelated words. New `extract_phrases` function exposed
  separately for inspecting candidates before enabling the merge. Default
  off (pure unigrams, unchanged prior behavior).
- Fixed a real bug this surfaced immediately on real data: a merged phrase
  could hide a stopworded word from the stopword filter (two words
  individually stopworded as a corpus's own self-referential subject name,
  but slipping through as a merged phrase) — phrase candidates are now
  dropped if either half is a stopword before merging.
- 13 new tests covering phrase detection, the PMI/POS-pattern gates, the
  stopword-leak fix, and end-to-end integration with
  `build_cooccurrence_graph` (97 total, up from 84).

## [1.9.11] (Claude Code plugin only)

### Fixed
- **Corrected 1.9.10's "crowded core = resolution problem" claim.** Root
  cause was actually a request-building bug in manual
  testing: raw HTTP calls to `/layout/run` were sent with the tuning values
  under a `"params"` key instead of the correct `"properties"` key. The
  endpoint accepted this silently (`success: true`) and ran every layout on
  plugin defaults regardless of what was "set" — which is why five very
  different `scalingRatio`/`gravity` combinations plus a `"Noverlap"` pass
  all produced nearly the same layout extent. Fixing the key and re-running
  the *exact same* first parameter values that had appeared to do nothing
  produced an immediately, clearly better-separated layout. The 2x-crop
  "fix" from 1.9.10 worked around the symptom without addressing the real
  cause and is no longer the recommended approach.
- Softened the ForceAtlas 2 numerical-explosion gotcha (SKILL.md) to not
  attribute it to a specific parameter combination, since that combination
  was set via the same broken request pattern and its actual active
  properties at the time are now unconfirmed.

### Added
- Documented the `"params"` vs `"properties"` request-key bug and the
  `"Noverlap"` zero-default trap directly, with the diagnostic tell (a
  layout that seems insensitive to a parameter across a wide range is
  itself the anomaly, not a property of the graph).

## [1.9.9] (Claude Code plugin only)

Craft knowledge from actually applying 1.9.8's new capabilities
(`min_word_frequency`, `gephi_extract_backbone`) to a real hairball complaint,
plus two more research-report triages (text preprocessing, visual layout,
cluster-naming methodology).

### Added
- **Alpha calibration warning on `gephi_extract_backbone`**: the disparity-
  filter literature's common alpha (0.05-0.1) is calibrated for networks with
  far more skewed per-node weight distributions than word co-occurrence
  produces; used naively it can collapse a graph almost entirely (observed:
  1292 edges to 8). Sweep alpha and check connectivity at each value instead
  of trusting the literature default.
- **Neutral gray edge color as the styling default for text networks**,
  documented as an exception to the general skill's per-source edge-coloring
  default — cross-referenced in both SKILL.md and the text-network reference.
- **Reframed decluttering guidance**: `min_word_frequency` +
  `gephi_extract_backbone` (actually pruning the graph) are now documented as
  the real fix for a hairball; `edge.rescale-weight` (visual-only) is
  reframed as a fast first look, not a fix — learned by watching the rescale
  trick fail to resolve a real density complaint that frequency-floor +
  backbone extraction then did resolve.
- **Cluster-label placement**: documented that a cluster's highest-degree
  node can be geometrically buried by its own same-color neighbors in a
  dense core, causing a correctly-set label to render invisibly (confirmed
  present via the API, absent from the exported pixels). Neither "Label
  Adjust" nor enlarging the buried node reliably fixes this (the latter just
  buries a different neighbor); repositioning the caption to a same-cluster
  node nearer the cluster's visual edge does.
- **Centrality-weighted label candidates**: pick cluster-naming candidates
  from degree *and* betweenness together, not degree alone — a cluster's
  most-repeated word and its most structurally-load-bearing word are
  frequently different words.
- Extended the "considered, deliberately not built" list: similarity-mapping
  (VOS/MDS) layouts, automated LLM-based cluster labeling, WebGL/LoD
  rendering for custom viewers — noted as real techniques that don't fit
  this tool's scope, with reasoning, rather than left unaddressed.

## [1.9.8] (MCP server + Claude Code plugin)

Triaged two computational-linguistics research reports on text-network-
analysis best practice against the current tool and implemented what was
genuinely a gap; documented the rest as deliberate scope decisions rather
than silently skipping them. Also fixed a real community-naming mistake
this triage surfaced.

### Added
- **`pos_filter="nouns"` on `gephi_text_to_network`/`build_cooccurrence_graph`**
  — restricts the graph to noun tokens before windowing (Rule, Cointet, and
  Bearman 2015: nouns carry a discourse's topical structure; verbs/
  adjectives add texture but also noise for topic mapping). Falls back to no
  filtering, disclosed via `stats.pos_filter_applied`, if the POS tagger
  isn't installed.
- **`min_word_frequency` on the same tool** — drops words below a corpus-
  wide occurrence count before windowing, a node-level floor distinct from
  the existing edge-level `min_edge_weight`. Standard practice for Zipfian
  text where most unique words occur once or twice and only add long-tail
  clutter.
- **`gephi_extract_backbone`** (new tool) — prunes a graph to its
  statistically significant backbone using the disparity filter (Serrano,
  Boguna, and Vespignani 2009): edge significance is judged per node,
  relative to how that node's own weight is split across its neighbors,
  rather than against one global cutoff every edge must clear. Works on any
  weighted graph, not just text networks. A more principled alternative to
  `min_edge_weight`'s flat threshold and to the previous session's
  `edge.rescale-weight` visual-only decluttering trick (which is still
  documented and still useful as a non-destructive first look).
- Skill reference (`text-network-analysis.md`) sections for all of the
  above, plus a documented "considered and deliberately not built" list
  (virtual edges via embeddings for short/sparse texts, multi-word/compound-
  noun extraction, syntactic dependency networks as an alternative edge-
  construction paradigm, discourse-state classification, distinctiveness
  centrality) with the reasoning for each, and a caveat that stripping
  negation words ("not"/"no"/"never") trades away sentiment/polarity
  information that co-occurrence graphs can't represent anyway.

### Fixed
- **A real community-naming mistake, caught by spot-checking against source
  titles**: a modularity class on a real test corpus had been named "Design,
  Ethics & Advertising" from its top-3 highest-degree words, implying one
  coherent topic. Reading the actual titles behind those words showed at
  least four unrelated articles (design pedagogy, advertising history,
  interdisciplinary collaboration, organizational innovation) that all
  happened to use "liminality" as a theoretical frame — a shared-vocabulary
  cluster, not a shared-topic one. Renamed to "Liminality Across Contexts"
  and added a new skill-doc section on the general failure mode: naming a
  cluster from top words alone can mistake a reused theoretical term for a
  real subject, catchable by reading source documents behind 2-3 of a
  class's top words (not just the highest) before finalizing a name.

## [1.9.7] (Claude Code plugin only)

Craft knowledge from a live, real-corpus text-network session (10 years of
academic article titles, 255 documents).

### Added
- **Weight-based edge rescaling for decluttering dense co-occurrence
  graphs**: `edge.rescale-weight` with a wide min/max range and low base
  opacity renders weak, single-occurrence edges as nearly invisible and
  real repeated co-occurrences as bold, surfacing a graph's backbone
  structure without deleting any data. Documented in
  `references/text-network-analysis.md`.
- **Betweenness caveat**: a high-betweenness, low-degree word can be a
  citation/bibliographic artifact (author names, cities, publishers embedded
  in book-review titles) rather than a genuine bridge concept — check the
  source text before reporting one as a finding.
- **ForceAtlas 2 numerical explosion gotcha**: a specific parameter
  combination (high gravity + high edge-weight-influence + many iterations
  on a weighted graph with a high-weight hub) drove node coordinates to
  non-finite values silently (the layout call still reports success).
  Documented with the fix in SKILL.md's known-issues section.

## [1.9.6] (MCP server + Claude Code plugin only)

### Fixed
- **`gephi_text_to_network` / `build_cooccurrence_graph` no longer bridges
  co-occurrence windows across document boundaries.** The function accepted
  only one string, so a caller with many natural documents (article titles,
  survey responses) had to concatenate them first — and the sliding window
  would then silently connect the last word of one document to the first
  words of the next, for every boundary in the corpus. `text` now also
  accepts a list of strings; the window resets at each item. A single string
  still works exactly as before. `stats.document_count` reports how many
  units were actually processed.
- Removed a stray InfraNodus citation from `gephi_text_to_network`'s
  docstring (the tool's own design intentionally doesn't reference it).

### Added
- Skill reference guidance on checking for a self-referential hub before
  styling by degree/frequency: a corpus that is *about* one subject (a
  journal's own name in its own article titles) will surface that subject as
  the dominant node without it reflecting any real structure — add it to
  `extra_stopwords` and rebuild rather than reporting it as a finding.

## [1.9.5] (MCP server + Claude Code plugin only)

### Added
- **`gephi_text_to_network`** — builds a word co-occurrence graph from free
  text (lemmatized, stopwords removed, proximity-weighted sliding window)
  and loads it directly into Gephi via the existing node/edge tools. No new
  Java endpoints needed. New `text_network.py` module carries the pure
  conversion logic, covered by its own unit tests independent of any MCP or
  Gephi connection.
- Lemmatization via NLTK's WordNet lemmatizer with POS tagging (not
  stemming — the output words become visible node labels, so a stemmer's
  mangled fragments would be visible in the graph). Degrades gracefully to
  lowercasing only if NLTK's corpus data isn't installed locally; the tool's
  returned stats disclose which mode actually ran.
- New skill reference `references/text-network-analysis.md`: when a
  structural gap is meaningful versus a sampling artifact, window-size
  tradeoffs, reading betweenness centrality as bridge concepts on a text
  network, and the lemmatizer's known limitations.

### Changed
- Added `nltk>=3.8` to `mcp-server`'s dependencies.

## [1.9.4] (Claude Code plugin only)

The reading craft deepened from Jacomy's wider corpus (the 2021 dissertation,
the 2015 visual network analysis working paper, Unblackboxing Gephi, and the
epistemic clashes article).

### Added
- **New reading rules:** what distance means in one sentence (nodes are close
  when they are close to the other close nodes in common); proximity works
  one way only (connected pairs tend to be close, close pairs are rarely
  connected); stars are not clusters (a hub's audience is not a community);
  structural holes are density gradients, not absences.
- **New reading-process steps:** watch for stretchings (extended structures
  the layout shows but modularity misses — never let a modularity score be
  the last word), and offer complementary views rather than one exhaustive
  image.
- **Anti-storyletting rule:** every final export ships with copy-ready
  caption text (data, layout and settings, encodings, what the map does and
  does not license) so no image circulates without its story.
- **Heavy-tail honesty:** never claim "scale-free" from a heavy-tailed degree
  distribution; describe hub dominance as a property of this network, not a
  law.
- **Layout guide: interpretation regimes** — small networks are read
  diagrammatically, large ones topologically; judge layouts by the right
  regime's standards.
- **The craft's sources, cited and recommended.** A matched-source table
  (mostly open access) for when a question goes deeper than the conversation
  can carry; /teach closes by offering one thread to pull; and
  publication-bound maps get proper software citations in their caption
  (Gephi, ForceAtlas 2, modularity, and plugins per their own papers) — the
  tools people use are citable scholarship, and the assistant now says so.

## [1.9.3] (Claude Code plugin only)

### Added
- **Elicit before you tell.** At the moments that shape interpretation (first
  look at a new layout, after an attribute overlay, when the person points at
  something), the assistant asks one concrete question — "where does your eye
  go first?" — before giving its own reading, then compares the two aloud.
  The person's unprimed look is evidence that the assistant's fluency would
  otherwise erase. Never on task turns, never withholding (asking without
  telling is a quiz), and dropped for the session at the first wave-off.
- **Teaching sessions close with mutual teachback.** Understanding is
  demonstrated by teaching back, not by nodding along: /teach now ends with
  the person restating the map (checked against the reading rules) and the
  assistant restating their domain (checked by them), each side repairing the
  other. Sessions also close by naming how the exchange changed each side —
  what the assistant now does differently because of the person, and the
  invitation to reflect the other way.

## [1.9.2] (Claude Code plugin only)

### Fixed
- **Fresh `claude plugin install` now connects.** The plugin's MCP config
  launched the server from a path relative to the plugin directory, which only
  exists on development installs; normal installs copy just the plugin subtree
  into a cache, the path resolved to nothing, and the server silently failed
  to connect. The config now runs the published server from PyPI
  (`uvx --from gephi-mcp==1.9.1 gephi-mcp`), which works from any install
  location. Requires [uv](https://docs.astral.sh/uv/), same as before.

## [1.9.1]

Pointing, made legible: what the person selects in the Gephi window becomes
something the conversation can read.

### Added
- **`gephi_get_selection`** (86 tools now, Java plugin 1.2.5): reads the
  human's current selection in the Gephi window — drag a rectangle selection
  around nodes, walk back to the conversation, and "what did I select?"
  resolves to the exact nodes without anyone typing node names. Returns the
  persistent selection (capped at 200, with the true count) plus a secondary
  journal of node clicks (a passive listener that never interferes with
  Gephi's own tools; only populated in selection modes that persist).
- **Skill: teaching mode teaches pointing back.** When the person uses
  deictic words about the canvas ("these", "this group"), the selection is
  read first; sessions open by showing the rectangle-selection tool as the
  way to ask about nodes.

*(1.9.0 was published to PyPI with click-journal-only wording before the live
test showed hover highlighting never persists; 1.9.1 is the corrected,
verified release.)*

## [1.8.0]

Continued lessons from real reply-network data: force layouts cannot separate
communities in tree-like networks, so the fix ships as a layout of its own.

### Added
- **`gephi_community_layout`** (85 tools now): one radial fan per detected
  community, packed as discs — hub at center, members ringed by graph distance,
  branch angles sized by subtree. For tree-like networks (replies, retweets,
  mentions, seeded citations) whose star-shaped communities interleave under
  ForceAtlas 2 no matter how long it runs. Reports a separation score
  (mean intra-community pair distance over mean random pair distance; 1.0 =
  fully mixed) before and after, and carries its changed reading rule in the
  result: disc placement is arranged for legibility and means nothing.
- **Profile detects tree-like networks.** `gephi_profile_graph` flags graphs
  with barely more ties than nodes and points to `gephi_community_layout`
  before force-layout iterations get wasted (measured on a real reply
  network: 4,000 LinLog iterations improved separation only 0.88 to 0.84;
  the community layout reached 0.10).
- **Layout guide: tree-like section** — why force layouts fail structurally,
  the separation score as the judge (below ~0.5 captions work, above it use a
  legend), the changed reading rules, and labels-are-a-budget (hub-only
  labels, collision-thinned for exports).

### Fixed
- **Java plugin 1.2.4:** `/preview/settings` now unwraps a body mistakenly
  nested under a `"settings"` key instead of silently storing the nested map
  as a junk preview property named `settings`, and the property fallback
  skips non-scalar values. The documented body shape (flat
  `{property: value}`) is unchanged.

## [1.7.3]

Lessons from the first large real-world dataset (a 40k-tweet, 12k-user
mention network), each failure converted to a fix:

### Added
- **Profile detects dandelions.** `gephi_profile_graph` flags leaf-majority
  networks (most nodes with a single tie) and prescribes the readable-map
  recipe: filter to the degree >= 2 skeleton, keep the full graph for
  statistics.
- **Layout guide: real-world harvest section** — fragmentation and
  leaf-majority as expected shapes (not errors), skeleton mapping, the
  Contraction-until-QA-clean extent fix, arrowhead removal for directed hub
  maps, legend-instead-of-captions when communities interpenetrate, and the
  rgb() color-string note for external re-renders.

### Fixed
- **Gephi plugin 1.2.3:** preview settings now apply even when the workspace's
  preview property registry was never initialized (putValue fallback) — this
  made `arrow.size`, `edge.thickness`, and friends silently no-op on fresh
  workspaces (the "Set 0 preview properties" warning caught it live).

## [1.7.2]

### Added
- Claude plugin only. New skill reference **"Reading a Network Map"** — a
  guided interpretation process adapted from Mathieu Jacomy's visual network
  analysis teaching (MDO lecture 2026; Jacomy & Grandjean, "Translating
  Networks", DH 2019): reading rules stated up front (axes mean nothing, only
  distances; reruns keep clusters, not positions; boundaries are debatable,
  clusters are not), temporary letter-naming before earned names, structural
  holes treated as findings, attribute colors overlaid only AFTER structure is
  identified so agreement and disagreement both become discoveries, and a
  special-nodes inventory mapping visual situations to the metrics that find
  them (bridges -> betweenness, within-cluster hubs -> degree, off-color
  outliers -> attribute vs. position). Wired into /analyze-network (a reading
  pass after the numbers) and /teach (the rules taught explicitly, with the
  randomize-and-relayout demonstration). Honest limitation noted: very dense
  networks are better served by matrices, which gephi-ai does not render.

## [1.7.1]

### Changed
- **The first reading is provisional by design.** The opening-move guidance
  (skill and `gephi_profile_graph` docstring) now enforces an exploration-first
  stance: impressions are presented as things to check together, every pattern
  is paired with a rival explanation, the opening closes with places to look
  rather than a plan, verdict language waits until a check has run with the
  person, and the model's own impressions are tested exactly like the user's
  expectations. The profile informs the conversation; it does not conclude it.

## [1.7.0]

### Added
- **The opening move: `gephi_profile_graph` (tool #84) + intake-first guidance.**
  One call profiles the whole graph (size, density, degree distribution,
  components, isolates, weight signal, modularity, clustering coefficient,
  auto-raised flags for fragmentation, hub dominance, and likely hairballs) —
  one approval prompt instead of six, and a quantitative picture a language
  model reads at a glance. The skill and the /import-and-explore and
  /analyze-network commands now open every network conversation the same way:
  ask what the nodes and ties are and what the person wants to learn, run the
  profile, give a plain-language first reading, and let BOTH guide every
  downstream decision — their goal picks the metrics, size and density pick
  the layout, their expected groupings get tested against the partition
  baseline before being used for color, isolates are asked about rather than
  silently removed, and clusters are captioned in their vocabulary.
- The skill now carries a version stamp, so an outdated installed plugin is
  visible in conversation (see the README's new Updating section).

## [1.6.0]

### Added
- **`gephi_similarity_layout` (tool #83) — an embedding-based layout, a category
  nothing in the Gephi ecosystem offers.** Nodes are placed by structural role
  (spectral eigenmaps of the normalized Laplacian, projected to 2D), so people
  who occupy similar positions in the network sit together even when not
  directly connected. Computed entirely in the Python layer and delivered
  through the existing positions endpoint, so it works in desktop Gephi today
  and will work headless unchanged. Base install covers it with numpy + scipy
  (new dependencies); UMAP or t-SNE projections are used automatically when
  those packages happen to be present, never required. The tool states its own
  reading rule (proximity = similar role, not connection) and the layout guide
  gains the matching purpose row.

## [1.5.3]

### Changed
- Claude plugin only (server and Gephi plugin unchanged). The layout guide now
  opens with a purpose-first selection table ("show me the groups" -> ForceAtlas
  2; huge networks -> OpenOrd then FA2; overlapping nodes -> Noverlap; maps,
  circles, bipartite layers -> the matching portal plugins), written in plain
  language so explanations work for non-technical users. README install flow
  reorganized around the same goal: one-click Claude Desktop bundle first,
  build-from-source moved to a Development section.

## [1.5.2]

### Added
- **Plugin-ecosystem passthrough completed.** Gephi plugin 1.2.2 adds
  `/statistics/available` and `/statistics/run` (run any statistic by name);
  new tools `gephi_list_statistics` and `gephi_run_statistic` (82 tools total).
  Layout passthrough already worked and is now verified and documented: install
  any portal plugin and drive it by name (verified live with Force Atlas 3D and
  the CWTS Leiden Algorithm plugin).
- **From Files to Networks recipes** in the skill and `gephi_import_file`
  docstring: spreadsheets, CSV, JSON, RDF, adjacency matrices, bipartite and
  similarity data all become graphs conversationally via batched
  add-nodes/add-edges — no importer plugin required.
- Skill section on the plugin ecosystem (Noverlap/OpenOrd/Label Adjust are
  bundled in core; Leiden recommended for large networks).

## [1.5.1]

### Added
- **Gephi plugin 1.2.1 — leak-hardening + ergonomics.**
  - Every live NodeIterable/EdgeIterable iteration in the plugin now runs over a
    `toArray()` snapshot, closing the *exception-path* variant of the read-hold
    leak fixed in 1.2.0 (an exception mid-iteration leaked the same way an early
    break did). The iteration rule is codified next to the lock helpers.
  - `size_by_ranking` / `color_by_ranking` by a degree column now auto-compute
    the degree statistic instead of failing with "Column not found" on a cold
    graph; missing-column errors name the fix.
  - `export_gexf` without a file path (or with `inline: true`) returns the GEXF
    document in the response — no file round-trip.
- `gephi_run_layout` guidance and the layout guide now give size-banded starting
  `scalingRatio` values (under ~1k nodes start 1-2; 1k-10k start 2-4; above 10k
  start 4-8) — starting high over-spreads into specks.
- Skill: the "Graph is busy" gotcha now tells Claude exactly how to act on the
  wedge detectors (`graph_lock`, `graph_lock_stats.readers`, `queued`), including
  saying plainly when only a Gephi restart will recover.
- `parse_gexf` in the viewer package accepts a GEXF document string as well as a
  file path.

## [1.5.0]

### Added
- **Gephi plugin 1.2.0 — the "protect the teaching mode" build.** Three defenses
  against the macOS renderer wedge plus camera control:
  - **Writes pause the renderer.** The viz engine's own `pauseUpdating()` /
    `resumeUpdating()` (reference-counted, reflective, no-op when headless) now
    brackets every write section, removing the read-lock pressure that caused the
    chronic deadlock while Claude mutates the graph under a live view.
  - **Nothing hangs anymore.** Read-lock acquisition is now timed (like writes have
    been), and UI-thread calls use a bounded wait — a wedged Gephi returns an
    immediate "Gephi is wedged; fully quit and reopen it" error instead of hanging
    until the client times out. `/health` gains a `graph_lock` probe ("ok"/"busy")
    as a cheap wedge detector.
  - **`gephi_focus_view` (tool #80).** Camera and attention control for the Gephi
    window: fit the graph, center on a node/edge/region, visually select nodes, set
    zoom — so Claude can direct the human viewer's eyes while it works. The missing
    piece for watch-along sessions.
- **`/teach` command + Teaching Mode skill section**: narrated pacing, chunked
  layouts, camera direction before discussion, observation pauses — codifying
  watch-Gephi-operate as a first-class use.
- `/health` also reports `graph_lock_stats` (live reader count, write-locked flag,
  queue length from the underlying lock) — a nonzero reader count while Gephi is
  idle means a leaked read hold, the precursor of a wedge.

### Fixed
- **A long-standing wedge source found and killed.** `get_nodes` / `get_edges` with
  a `limit` smaller than the graph (the defaults!) broke out of a live auto-locked
  graphstore iterator, permanently leaking a read hold on a dying request thread.
  One queued write later, every graph operation blocked forever while `/health`
  kept answering — the exact "healthy but hung" wedge seen in real sessions on
  macOS. The bug predates 1.0; query endpoints now iterate a `toArray()` snapshot,
  with a JUnit regression guard encoding the iterator contract.
- `gephi_focus_view` mode `edge` now finds directed edges (the lookup was missing
  the edge-type argument used at creation).

## [1.4.0]

### Added
- **One-click Claude Desktop install (`gephi-ai-<version>.mcpb`).** An MCP Bundle
  containing the server and every dependency — download from Releases, double-click,
  done. No terminal, no uv, no config file. Built reproducibly by
  `scripts/build-mcpb.sh` from the published PyPI artifact; runs on the system
  `python3` (3.10+). The uvx/JSON-config path remains for users who prefer it.
- **The viewer is now a two-way instrument.** Three interactive capabilities in the
  MCP App (all verified end to end against a scripted host):
  - **Click-driven exploration**: clicking a node offers "Highlight connections"
    (client-side ego highlight that dims the rest of the graph) and **"Ask Claude"**,
    which sends a question about that node into the conversation via the MCP Apps
    `ui/message` request — the visualization talks back.
  - **Refresh from Gephi**: a toolbar button re-fetches the graph through an
    app-initiated `tools/call` of `gephi_view_graph`, preserving caption settings —
    change the graph in Gephi or by asking Claude, then update the view in place.
  - **Cluster captions done properly**: `gephi_view_graph` gains `caption_column` and
    `caption_names`; the app computes size-weighted community centroids and floats
    toggleable map-style captions in an overlay — no blanked labels, no hub anchors
    (that remains `gephi_label_clusters` for PNG exports).
  - **Time slider for dynamic GEXF**: the parser now reads `start`/`end` attributes
    and `<spells>`; dynamic graphs get a scrubber that filters nodes and edges by
    spell containment. Numeric and date times supported.

## [1.3.6]

### Added
- **`gephi_visual_qa` detects over-spread layouts** — previously QA could pass a
  render whose nodes were specks in whitespace.
  When the largest node is under 1% of the layout extent's long side it now warns,
  with the fix spelled out (lower scalingRatio or raise sizes). The layout guide's
  symptom table gained the matching row, plus a composition tip (short final
  higher-gravity pass to round a straggly layout into the frame).

### Changed
- **Skill gotchas now cover the two label traps**: preview settings never affect
  Gephi's Overview canvas (the user's T toggle does), and label fonts render in
  graph-coordinate space with proportional-off clamping labels to node bounds.
- **Viewer module documents its GEXF spec coverage**, including what is consciously
  unsupported (per-edge type overrides, viz:shape, nested nodes, dynamic graphs).

## [1.3.5]

### Fixed
- **GEXF spec conformance in the parser** (checked against gephi/gexf). Attribute
  `<default>` values now apply to nodes lacking an explicit `attvalue` — previously
  such nodes were silently excluded from `gephi_visual_qa` partition math, which
  could skew or flip the grouping verdict on spec-compliant files. `viz:color`
  alpha is now preserved as `rgba()` instead of being dropped.

## [1.3.4]

### Fixed
- **Cluster captions render at true map-caption size.** Discovery from iterating on a
  live graph: with proportional label size OFF, Gephi clamps every label to its node's
  bounds, so caption fonts silently stopped growing. The recipe is the opposite of the
  intuitive one — proportional size ON, letting the hub's node size amplify the caption
  (with the pleasant cartographic side effect that bigger communities get bigger
  captions). `gephi_label_clusters` now uses that recipe with an extent-scaled base
  font.

## [1.3.3]

### Changed
- **`gephi_label_clusters` polish from design review.** New `caption_scale` parameter
  (multiplies the auto-computed caption size; 1.5-2 gives louder, map-style captions)
  and `prefer: "size"` to anchor captions on the visually largest node when degree
  and rendered size disagree. Repeat runs no longer overwrite `label_backup` with
  blanked labels, so restore always recovers the true originals, and hub captions
  resolve from the backup on re-runs.

## [1.3.2]

### Fixed
- **Cluster captions are now legibly sized on any graph.** Gephi renders preview label
  fonts in graph-coordinate space, so a fixed point size vanishes on large layouts (a
  36pt caption is ~4px on an 18,000-unit extent). `gephi_label_clusters` now computes
  the caption font from the layout extent (~extent/64, floor 14) with a matching
  outline, and reports the chosen size as `caption_font`.

## [1.3.1]

### Added
- **`gephi_label_clusters` (tool #79) — cluster captions the VNA way.** Gephi has no
  native cluster-label feature; the visual network analysis practice is to label only
  each region's most salient node. The tool blanks all labels, names each cluster's
  top-degree hub (hubs sit near their region's center of gravity, so captions land on
  the regions), and switches preview to outlined labels. Every original label is
  backed up to a `label_backup` attribute and `restore: true` reverses the whole
  operation.

## [1.3.0]

### Added
- **`gephi_visual_qa` (tool #78) — visual-design diagnostics.** One call returns node
  size range, distinct color count with near-white detection, layout extent with
  export dimensions matched to the graph's shape, and, given a partition column, the
  within-group edge share versus the random baseline with a strong/weak/none verdict.
  The "none" verdict catches decorative groupings whose edges are actually wired at
  random — coloring by those misleads, and testing showed exactly that
  failure. Warnings are actionable instructions, so any host (including skill-less
  ones like Claude Desktop and Cowork) can inspect and fix its own renders.
- **`/beautify` command** — runs the full inspect-and-adjust loop on the open graph:
  baseline QA, data-truth gate, validated styling, VNA layout, up to three diagnose
  and adjust rounds, and a shape-matched final export.

### Changed
- **Skill workflow gains a data-truth step**: verify claimed groupings against
  topology before coloring by them, and wire real structure (not decorative labels)
  when generating demo networks. Community-colored graphs now tint edges by source
  at 30-40 opacity; export canvases match the layout extent.
- **`gephi_size_by_ranking` defaults raised to min 10, max 60** (5 rendered as
  invisible specks), and **`gephi_set_preview_settings` now warns when some property
  names did not match** instead of silently reporting success.

## [1.2.4]

### Changed
- **Readable renders by default.** The pastel community palette failed a formal
  palette validation on every check (too light for white exports, three colors
  reading as gray, colorblind separation below floor, contrast 1.3-2:1) — real-world
  result: exports where no node was visible at all. Replaced in the skill with a
  validated 8-color palette (plus a dark-surface variant and an over-8-categories
  rule), and the essentials now travel in tool docstrings so skill-less hosts
  (Claude Desktop, Cowork) get them too: `gephi_color_by_partition` recommends the
  validated palette, `gephi_size_by_ranking` warns that unsized nodes render as
  invisible specks, and `gephi_export_png` carries the pre-export checklist
  (size, color, preview settings, then look at the result).

## [1.2.3]

### Changed
- **Layout guidance rebuilt on the visual network analysis literature** (prompted by
  Mathieu Jacomy's review noting too-strong gravity and suboptimal micro/macro
  balance). The layout guide, skill, and `gephi_run_layout` docstring now teach the
  VNA reference configuration for ForceAtlas 2 — LinLog mode on, **gravity 0** on
  connected graphs (gravity only exists to keep disconnected components in frame;
  excess packs the graph into a central blob) — plus an explicit inspect-and-adjust
  loop with a symptom table (blob, hairball, smeared clusters, unreadable cluster
  interiors) and micro/macro balancing via `scalingRatio`, grounded in Venturini,
  Jacomy, and Jensen (2021) and Noack's LinLog results. Previous guidance recommended
  gravity 1.0-2.0, which caused exactly the over-compacted layouts reviewers saw.
  Also corrects `barnesHutOptimize` to the real key `barnesHutOptimization` in the
  layout guide.

## [1.2.2]

### Changed
- **`gephi_view_graph` teaches its own fallback.** Not every chat surface renders MCP
  Apps (Claude Desktop chat does; Cowork, for example, does not). The tool's docstring
  and result summary now instruct the model directly: if no visual appeared, build an
  interactive visualization from the result's `structuredContent` using the host's
  native surface (widget, canvas, artifact) instead of falling back to a static PNG,
  which chat clients render small. Node positions, colors, and sizes are already in
  the payload, so the fallback needs no recomputation.

## [1.2.1]

### Fixed
- **`gephi_view_graph` now actually renders in Claude and Claude Desktop.** v1.2.0
  returned the viewer as an embedded HTML resource in the tool result, a pattern those
  hosts do not render (they fell back to text, and models reached for `gephi_export_png`
  instead). The viewer now implements the formal MCP Apps extension (spec 2026-01-26):
  the app page is a declared resource at `ui://gephi/graph-view` with mimeType
  `text/html;profile=mcp-app`, the tool advertises it via `_meta.ui.resourceUri`, and
  the page performs the `ui/initialize` handshake, receiving graph data through
  `ui/notifications/tool-result`. Data now travels in the result's `structuredContent`
  instead of a ~300KB HTML blob per call, which also keeps tool results small for
  non-app hosts (they get a one-line text summary; use `gephi_export_png` there).
  No new dependencies: the handshake is hand-rolled, sigma.js and graphology remain
  vendored, and the server side is plain FastMCP `meta`/resource declarations.

## [1.2.0]

### Added
- **`gephi_view_graph` MCP App viewer (tool #77).** Returns the current graph as a
  self-contained interactive sigma.js visualization in an embedded `ui://` HTML
  resource. MCP Apps hosts (claude.ai, Claude Desktop) render it inline in the
  conversation: pan/zoom, hover labels, click a node for its attributes. Graphs over
  `max_nodes` (default 1500) are trimmed to the highest-degree nodes, and the tool
  says so. sigma.js and graphology are vendored (MIT) so the view needs no network.
  GEXF parsing uses `defusedxml` (new dependency) rather than the XXE-prone stdlib
  parser.
- **Public beta status called out in the README.**

### Changed
- **The Claude Code plugin is now self-contained.** Its bundled MCP config launches the
  server with `uv run --directory ${CLAUDE_PLUGIN_ROOT}/../mcp-server gephi-mcp`, so
  installing the plugin is the whole setup — no separate `pip`/`pipx` step, and no
  dependence on a `gephi-mcp` command being on the global `PATH` (the failure behind #4).
  `uv` is the one prerequisite; `mcp-server/uv.lock` is committed so every install
  resolves identical dependency versions.
- **`gephi-mcp` is published to PyPI.** Non-plugin MCP clients (Claude Desktop, `claude
  mcp add`, anything stdio) now use `uvx gephi-mcp` — fetched and cached on first run —
  or `pipx install gephi-mcp`. The README install docs are rewritten around this and
  PyPI classifiers were added to the package metadata.

### Fixed
- **`pip install -e .` installs dependencies again** (#1, #3). The `dependencies` array in
  `mcp-server/pyproject.toml` sat below the `[project.urls]` table header, so TOML parsed it
  as `project.urls.dependencies` and the package declared no dependencies at all — installs
  either failed metadata validation or installed without `mcp`/`httpx`/`pydantic`. Moved it
  into the `[project]` table where it belongs.

### Changed
- **Install docs overhauled** (#4 and feedback from Mathieu Jacomy). The README now points
  users at the pre-built `.nbm` (Releases page / repo root) instead of requiring JDK + Maven
  to build the Gephi plugin from source (build-from-source is retained as a collapsible
  alternative, with the artifact path corrected to `gephi-mcp-plugin/target/`). The MCP
  server install now recommends `pipx` so the `gephi-mcp` command lands on the global `PATH`
  where MCP clients can find it, documents the venv-`PATH` pitfall, and verification now
  says to confirm the server is *connected* via `/mcp` rather than `which gephi-mcp`. The
  Claude Code plugin install command is corrected to
  `claude plugin install gephi-network-analysis@gephi-ai` (#2).

## [1.1.3]

A security, correctness, robustness, and test pass over the 1.0.0 baseline. Versions
1.1.1–1.1.2 were incremental build markers during the same effort (the `/health`
endpoint reports the version so you can confirm which jar Gephi loaded).

### Security
- **Removed wildcard CORS** (`Access-Control-Allow-Origin: *`) from the plugin's HTTP
  API. It served no purpose for the local (non-browser) MCP client and was pure
  cross-origin attack surface.
- **Added a `Host`-header guard** that rejects any non-loopback host — a defense against
  DNS-rebinding attacks from a malicious web page. Requests with no `Host` (raw local
  clients) are still allowed.

### Fixed
- **macOS render deadlock (mitigated).** External graph *writes* could deadlock Gephi's
  concurrent OpenGL VizEngine, which holds the graph read lock almost continuously while
  rendering. Writes now acquire the write lock with a non-deadlocking **timed `tryLock`
  poll** (reflected from Gephi's `GraphLockImpl.writeLock`) instead of the blocking
  `writeLock()`, and `resetFilters` wraps Gephi's internal `setVisibleView` in that lock
  so it re-enters rather than queuing. A single focused **build → analyze → style → layout
  → export** pass is now reliable with the live view open. The residual limit under
  sustained heavy rendering is Gephi-core (see the macOS note in the README and SKILL).
- **Batch tools drop nothing.** `gephi_add_nodes` / `gephi_add_edges` now apply per-item
  `attributes` (and edges honor `directed` + `label`), which were previously silently dropped.
- **Edge directedness.** Single `gephi_add_edge` now honors `directed` — undirected edges
  were always created directed.
- **`gephi_add_column` lock ordering.** It now takes the graph write lock, fixing a
  deadlock against the attribute-setters under concurrent requests.
- **Ranking with negative values.** `color_by_ranking` / `size_by_ranking` handle
  all-negative columns correctly (the min/max seed was `Double.MIN_VALUE`, the smallest
  *positive* double).
- **Layout name matching.** Names match case- and space-insensitively, so documented short
  names like `forceatlas2` resolve to `ForceAtlas 2`.
- **CSV export.** Fields are quoted per RFC 4180 (separators / quotes / newlines no longer
  corrupt columns) and written as UTF-8.
- **Health-check hook** now actually blocks the tool (exit 2) when Gephi is unreachable,
  instead of printing a message and proceeding.
- **MCP package installs again** — added `mcp-server/README.md` so `pip install` no longer
  fails metadata generation on a missing readme.

### Changed
- **Typed MCP tools.** All 76 tools expose typed, per-field parameters, so clients receive
  a precise JSON schema per tool instead of an opaque `params` object.
- **Lifecycle hardening.** Daemon HTTP listener thread + a watchdog on shutdown so the
  plugin can never block Gephi's quit.
- **Configurable.** `GEPHI_API_URL` and `GEPHI_REQUEST_TIMEOUT` are read from the environment.

### Added
- **51 automated tests** — 30 JUnit (Host-header guard, pure helpers, in-memory graph
  integration via a standalone `GraphModel`, and the write-lock reflection linchpin) +
  19 pytest (tool→HTTP mapping, sync-layout polling, all-76-registered regression guard) +
  2 hook tests.
- **CI** (`.github/workflows/ci.yml`) runs both suites + ruff on every push and PR.
- Complete docs: tool reference for all 76 tools, README security + macOS notes, SKILL
  working-envelope gotcha.

## [1.0.0]
- Initial release: Gephi plugin HTTP API, MCP server, and Claude Code plugin
  (commands, network-analyst agent, skill, health-check hook).
