# Gephi AI Tool Reference

Complete catalog of all MCP tools for controlling Gephi Desktop.

Start with `gephi_health_check`. Then check which workspace is open (`gephi_list_workspaces`) and whether a filter is active (`filter_active` in replies): a filter from an earlier conversation stays on, and exports and checks then see only what it shows.

## Health

### gephi_health_check
- **Method**: GET `/health`
- **Params**: None
- **Returns**: `{success, service, version, gephi_version, status, graph_lock, graph_lock_stats, renderer, server_version}`, plus `update` (with `how_to_update`) when a newer release exists or `up_to_date: true`. `gephi_version` comes from plugin 1.5.0 on; `renderer` (`{state, frames, world_updates}`, state `ok`, `stalled`, `not_drawing` or `not_started`) from 1.6.0. When the newest plugin needs a newer Gephi than the one running, `how_to_update` says to update Gephi first.
- **Usage**: Call first to verify Gephi is running

### gephi_visual_qa
- **Method**: GEXF export (internal temp file), analyzed server-side
- **Params**: `{partition_column?: str}`
- **Returns**: `{nodes, edges, sizes, colors, extent (with suggested_export), partition?, warnings[]}`. With `partition_column`, `partition` holds `within_fraction` (share of ties inside a group), `random_baseline` (the share expected by chance), `ratio_vs_random`, `verdict` (`strong` at 3 times chance, or at 60% of ties inside groups and 1.5 times chance; `weak` at 1.5 times chance; `none` below that; or `undetermined` when no tie joins two nodes with a value, or the column holds one group), `separation` (how mixed the groups are in the current layout; 1.0 fully mixed), and `edges_left_out` (ties to nodes without a value, which count neither way). It counts ties, not weight, and reads only the visible graph when a filter is on.
- **Usage**: Visual-design diagnostics. Call BEFORE styling with `partition_column`
  to verify a claimed grouping is topologically real (verdict "none" means coloring
  by it would mislead; compute modularity instead), and AFTER styling/layout to
  catch invisible node sizes, near-white colors, and gradient color schemes, and to
  get export dimensions matching the layout shape. Fix every warning before the
  final export.

### gephi_focus_view
- **Method**: POST `/view/focus`
- **Params**: `{mode: "graph"|"zero"|"node"|"edge"|"region", id?, source?, target?, x?, y?, w?, h?, zoom?: float, select?: [node ids]}`
- **Returns**: `{success, mode, selected?}`. `selected` is the count actually applied
  (checked for up to one second), not an echo of the request size.
- **Usage**: Camera/attention control for the Gephi Desktop window: fit the graph,
  center on a node/edge/region, visually select nodes (empty select clears), set
  zoom. Desktop only; errors politely when headless. Use in teaching mode so the
  viewer always sees what you are describing.
- **Note**: `select` is for visual highlighting only, not for setting up a
  selection to read back later: it switches Gephi into "custom selection"
  mode, which `gephi_get_selection` does not read reliably. Only a real box-drag
  selection is guaranteed readable via `gephi_get_selection`.

### gephi_set_selection_mode
- **Method**: POST `/view/selection`
- **Params**: `{mode: "rectangle"|"direct"|"disable"}` (default `rectangle`)
- **Returns**: `{success, mode}`
- **Usage**: sets how the human's mouse selects on the canvas, via the same VisualizationController focusView uses. `rectangle` enables the box-drag gesture that `gephi_get_selection` reads. Call it at the start of a teaching session so pointing works without the human clicking the toolbar's dashed-square icon first. Desktop only.

### gephi_get_perspective
- **Method**: GET `/perspective`
- **Returns**: `{success, selected, perspectives: [{name, display_name, selected}]}`
- **Usage**: lists the top-level tabs (Overview / Data Laboratory / Preview) and which is active. Desktop only.

### gephi_switch_perspective
- **Method**: POST `/perspective/switch`
- **Params**: `{name}`, matching a perspective's `name` or `display_name` (case-insensitive), e.g. "Overview", "Data Laboratory", "Preview"
- **Returns**: `{success, selected}`
- **Usage**: moves the human's view to a tab before discussing it (e.g. switch to Data Laboratory before walking through the attribute table). Runs on the EDT. Desktop only.

### gephi_get_selection
- **Method**: GET `/selection?clear=true|false`
- **Params**: `{clear?: bool (false)}`
- **Returns**: `{success, selected_now: [{id, label?}], selected_count, selected_truncated?, clicks: [{time_ms, nodes}], click_count, listener_active}`
- **Usage**: What the human has selected in the Gephi window. selected_now is
  the persistent selection (made with the rectangle-selection tool, the
  pointing gesture; capped at 200, selected_count is the true total). Read it
  whenever they use deictic words ("these", "the ones I selected") and answer
  about those exact nodes. Only reliably reads back a real box-drag selection;
  a selection set via `gephi_focus_view`'s `select` is not guaranteed to still
  be here (see that tool's note). clicks is a secondary click journal, usually empty
  (hover highlighting is transient and does not register). clear=true empties
  the click journal only. Desktop only.

## Project Management

### gephi_create_project
- **Method**: POST `/project/new`
- **Params**: `{name?: str ("New Project")}` - optional project name
- **Returns**: `{success, workspace_id}`
- **Notes**: Gives no warning about unsaved work in the open project. Imports open in their own workspace, so no new project is needed. Never create or open a project over unsaved work; save it first or ask.

### gephi_open_project
- **Method**: POST `/project/open`
- **Params**: `{file: str}` - absolute path to .gephi file
- **Returns**: `{success, message}`

### gephi_save_project
- **Method**: POST `/project/save`
- **Params**: `{file: str}` - absolute path to save to
- **Returns**: `{success, message, file, bytes}`
- **Notes**: Reports success only once the file is on disk; a save that failed or was cancelled returns an error.

### gephi_get_project_info
- **Method**: GET `/project/info`
- **Params**: None
- **Returns**: `{success, has_project, workspace_id, node_count, edge_count, is_directed, is_mixed}`

## Workspace Management

### gephi_new_workspace
- **Method**: POST `/workspace/new`
- **Params**: `{}` (empty)
- **Returns**: `{success, workspace_id}`

### gephi_list_workspaces
- **Method**: GET `/workspace/list`
- **Params**: `{}` (empty)
- **Returns**: `{success, workspaces: [{index, id, name, current, node_count, edge_count}]}`
- **Notes**: `index` (zero-based position, plugin 1.6.0+) is what the switch, delete, rename, duplicate and compare tools take. `id` is Gephi's own number and is not an index; the two diverge once a workspace is deleted.

### gephi_switch_workspace
- **Method**: POST `/workspace/switch`
- **Params**: `{index: int}` - zero-based index
- **Returns**: `{success, message}`

### gephi_delete_workspace
- **Method**: DELETE `/workspace/delete`
- **Params**: `{index: int}` - zero-based index
- **Returns**: `{success, message}`

### gephi_duplicate_workspace
- **Method**: POST `/workspace/duplicate`
- **Params**: `{index: int}` - zero-based index to duplicate
- **Returns**: `{success, workspace_id}`
- **Notes**: Copies all graph data, statistics, and appearance settings into a new workspace.

### gephi_rename_workspace
- **Method**: POST `/workspace/rename`
- **Params**: `{index: int, name: str}`
- **Returns**: `{success, message}`

### gephi_snapshot
- **Method**: composite (Python-side; workspace list + duplicate + rename + switch)
- **Params**: `{label?: str}` - optional note recorded in the snapshot's name
- **Returns**: `{success, snapshot, message}`
- **Notes**: Saves a one-level undo point by copying the current workspace to a
  `[undo] …` workspace and switching straight back. Replaces any previous
  snapshot (one exists at a time). Destructive tools take this snapshot
  automatically; call it explicitly before risky per-node edits, which are not
  auto-snapshotted. Ignores `GEPHI_SNAPSHOT_MAX_NODES` (that cap only limits
  automatic snapshots; env `GEPHI_AUTO_SNAPSHOT=0` disables those entirely).

### gephi_undo
- **Method**: composite (Python-side; workspace list + switch + delete + rename)
- **Params**: `{}` (empty)
- **Returns**: `{success, restored, node_count, edge_count, note?}`
- **Notes**: Restores the last `[undo] …` snapshot: switches to it, deletes the
  modified workspace (the one the snapshot was copied from, whichever workspace is on
  screen), renames the snapshot back to its working name. Any other workspace is kept, and
  `note` names the one that was on screen when it was not the snapshot's source. One level,
  no redo. Errors with "nothing to undo" when no snapshot exists. Destructive
  tools report `undo_available: true/false` so you know whether this will work.

## Node Operations

### gephi_add_node
- **Method**: POST `/graph/node/add`
- **Params**: `{id: str, label?: str, attributes?: {key: value}}`
- **Returns**: `{success, node_id}`
- **Notes**: Label defaults to ID. Attributes auto-create columns.

### gephi_add_nodes
- **Method**: POST `/graph/nodes/add`
- **Params**: `{nodes: [{id: str, label?: str, attributes?: {column: value}}, ...]}`
- **Returns**: `{success, added, skipped}`
- **Notes**: Skips duplicate IDs; per-node attributes are applied. Use for bulk loading.

### gephi_remove_node
- **Method**: DELETE `/graph/node/{id}`
- **Params**: `{id: str}`
- **Returns**: `{success, edges_removed}`
- **Notes**: Also removes all connected edges. Destructive, and not auto-snapshotted: call `gephi_snapshot` first if it may need undoing, or use `gephi_bulk_remove_nodes`, which snapshots.

### gephi_bulk_remove_nodes
- **Method**: POST `/graph/nodes/remove`
- **Params**: `{ids: [str]}`
- **Returns**: `{success, removed, not_found}`
- **Notes**: Destructive; takes an undo snapshot first (`gephi_undo` reverses it, one level).

### gephi_query_nodes
- **Method**: GET `/graph/nodes`
- **Params**: `{limit?: int (100), offset?: int (0), column?: str, value?: str, contains?: str, min?: float, max?: float, sort_by?: str, descending?: bool (true), columns?: [str]}`
- **Returns**: `{success, total, matches?, sorted_by?, descending?, count, nodes: [{id, label, x, y, size, degree, r, g, b, a, attributes}]}`; with `columns`, each node carries only id, label, degree and those attributes
- **Notes**: `sort_by` (a column id or title, or "degree") orders the matching nodes before paging, largest first unless `descending` is false, so `limit=10` is the top ten of the whole graph; nodes without a value come last. `columns` keeps each node to the attributes named, which keeps a long listing small; without it every column comes back, keyed by title, and a large `limit` can overflow. Example: `{sort_by: "pageranks", columns: ["pageranks"], limit: 10}`.

### gephi_get_node
- **Method**: GET `/graph/node/get/{id}`
- **Params**: `{id: str}`
- **Returns**: `{success, node: {id, label, x, y, size, r, g, b, attributes}}`
- **Notes**: Full detail for a single node by ID.

### gephi_set_node_label
- **Method**: POST `/graph/node/label`
- **Params**: `{id: str, label: str}`

### gephi_set_node_position
- **Method**: POST `/graph/node/position`
- **Params**: `{id: str, x: float, y: float}`

### gephi_batch_set_positions
- **Method**: POST `/graph/nodes/positions`
- **Params**: `{positions: [{id: str, x: float, y: float}, ...]}`
- **Returns**: `{success, set, not_found}`

## Edge Operations

### gephi_add_edge
- **Method**: POST `/graph/edge/add`
- **Params**: `{source: str, target: str, weight?: float (1.0), directed?: bool (true), edge_type?: str}`
- **Returns**: `{success, message}`
- **Notes**: A pair of nodes normally holds one edge. `edge_type` names a relationship type, so the same pair can carry several parallel edges of different types (a multiplex graph); a second edge of the same type is rejected as a duplicate.

### gephi_add_edges
- **Method**: POST `/graph/edges/add`
- **Params**: `{edges: [{source: str, target: str, weight?: float, directed?: bool, label?: str, edge_type?: str, attributes?: {column: value}}, ...]}`
- **Returns**: `{success, added, skipped}`
- **Notes**: Edges naming missing nodes, and duplicates within the same `edge_type`, are skipped. For one edge row per pair per period, give each row `edge_type` set to its period and the period in `attributes` (for example `{"year": 2021}`): importing such rows as a CSV instead merges repeated pairs, summing weights and keeping only one row's other values. See references/change-over-time.md.

### gephi_remove_edge
- **Method**: POST `/graph/edge/remove`
- **Params**: `{source: str, target: str}`
- **Notes**: Destructive, and not auto-snapshotted: call `gephi_snapshot` first if it may need undoing.

### gephi_set_edge_weight
- **Method**: POST `/graph/edge/weight`
- **Params**: `{source: str, target: str, weight: float}`

### gephi_set_edge_label
- **Method**: POST `/graph/edge/label`
- **Params**: `{source: str, target: str, label: str}`

### gephi_query_edges
- **Method**: GET `/graph/edges`
- **Params**: `{limit?: int (100), offset?: int (0)}`
- **Returns**: `{success, total, count, edges: [{source, target, weight, directed, label, type, r, g, b, attributes}]}`. `type` is the edge's Gephi type (the one `gephi_add_edges`' `edge_type` sets), present only on typed edges and only from plugin 1.8.0.

## Graph Stats & Type

### gephi_get_graph_stats
- **Method**: GET `/graph/stats`
- **Returns**: `{success, node_count, edge_count, density, average_degree, is_directed}`
- **Notes**: On a directed graph density is edges / (n(n-1)) and average degree is edges per node, as Gephi's Density and Average Degree statistics count them; on an undirected graph, 2 x edges / (n(n-1)) and 2 x edges / n (plugin 1.6.0+; earlier plugins used the undirected formulas for both).

### gephi_get_graph_type
- **Method**: GET `/graph/type`
- **Returns**: `{success, directed, undirected, mixed}`

### gephi_clear_graph
- **Method**: POST `/graph/clear`
- **Params**: `{}` (empty)
- **Returns**: `{success, nodes_removed, edges_removed}`
- **Notes**: Removes all nodes and edges. Project and workspace remain. Destructive; takes an undo snapshot first (`gephi_undo` brings the graph back).

## Attributes & Columns

### gephi_get_columns
- **Method**: GET `/graph/columns`
- **Params**: `{target: "node"|"edge"}`
- **Returns**: `{success, columns: [{id, title, type, property}]}`

### gephi_add_column
- **Method**: POST `/graph/columns/add`
- **Params**: `{name: str, type: "string"|"integer"|"double"|"float"|"boolean"|"long", target?: "node"|"edge"}`

### gephi_set_node_attributes
- **Method**: POST `/graph/node/attributes`
- **Params**: `{id: str, attributes: {key: value}}`
- **Notes**: Auto-creates columns that do not exist yet.

### gephi_batch_set_node_attributes
- **Method**: POST `/graph/nodes/attributes`
- **Params**: `{updates: [{id: str, attributes: {key: value}}, ...]}`

### gephi_set_edge_attributes
- **Method**: POST `/graph/edge/attributes`
- **Params**: `{source: str, target: str, attributes: {key: value}}`

## Appearance: Individual Styling

### gephi_set_node_color
- **Method**: POST `/appearance/node/color`
- **Params**: `{id: str, r: int, g: int, b: int, a?: int (255)}`

### gephi_set_node_size
- **Method**: POST `/appearance/node/size`
- **Params**: `{id: str, size: float}`

### gephi_set_edge_color
- **Method**: POST `/appearance/edge/color`
- **Params**: `{source: str, target: str, r: int, g: int, b: int, a?: int (255)}`

### gephi_batch_set_node_colors
- **Method**: POST `/appearance/nodes/color`
- **Params**: `{nodes: [{id: str, r: int, g: int, b: int, a?: int}, ...]}`

### gephi_reset_appearance
- **Method**: POST `/appearance/reset`
- **Params**: `{r?: int (153), g?: int (153), b?: int (153), size?: float}`
- **Notes**: Resets colour only; sizes are kept unless `size` is given, so a size ranking survives (plugin newer than 1.5.2; older plugins set every size to 10). The legend stops listing the mappings the reset undid.

## Appearance: By Attribute

### gephi_color_by_partition
- **Method**: POST `/appearance/partition/color`
- **Params**: `{column: str, colors?: {value: [r,g,b], ...}}`
- **Notes**: On a light background, leave `colors` unset: the plugin gives the largest group the first of eight colours validated for readability, the next largest the second, and so on, in an order that keeps the five largest groups distinguishable wherever they touch, even for colour-blind readers; past five groups, label the groups as well. On a dark background, pass the dark-surface palette. Colour must never be the only way to tell groups apart: label the largest nodes or the groups. Past eight groups the rest get generated distinct colours and the reply adds `palette_note`. Use for modularity_class, type, category. With a filter on, only the visible nodes change (plugin 1.5.0 on), as with Gephi's Apply button; the reply's `view` and `filter_active` say so. Values left out of a partial `colors` map take Gephi's default grey.
- **Dark-surface palette** (pass explicitly, keyed largest group first): `{"0":[57,135,229],"1":[201,133,0],"2":[0,131,0],"3":[213,81,129],"4":[144,133,233],"5":[230,103,103],"6":[25,158,112],"7":[217,89,38]}`

### gephi_color_edges_by_partition
- **Method**: POST `/appearance/edge/partition-color`
- **Params**: `{column: str, colors?: {value: [r,g,b], ...}}`
- **Notes**: The edge twin of `gephi_color_by_partition`: colors edges by a categorical EDGE column (relationship type, period, weight tier). Auto-palette if colors omitted. Coloring by a few relationship TYPES is when edge color earns its keep (unlike per-source coloring on dense graphs; see text-network-analysis.md). With a filter on, only the visible edges change (plugin 1.5.0 on), as with Gephi's Apply button; the reply's `view` and `filter_active` say so. Gephi's exports blend each edge's colour from its two nodes unless the preview setting `edge.color` is `original`, so a successful call sets it, and `preview_note` says when it did. `gephi_export_legend` and `gephi_export_figure` key it, with swatches read back from the edges, only while `edge.color` is `original`, and otherwise leave it out and say why; a shared map (`gephi_export_web_map`) leaves it out, since its groups would name an edge column's values.

### gephi_color_by_ranking
- **Method**: POST `/appearance/ranking/color`
- **Params**: `{column: str, r_min?: int (255), g_min?: int (255), b_min?: int (200), r_max?: int (255), g_max?: int (0), b_max?: int (0)}`
- **Notes**: Creates gradient from min to max color. Use for degree, pageranks, centrality. The legend keys it as a bar from the low colour to the high one. With a filter on, only the visible nodes change (plugin 1.5.0 on), as with Gephi's Apply button; the reply's `view` and `filter_active` say so.

### gephi_size_by_ranking
- **Method**: POST `/appearance/ranking/size`
- **Params**: `{column: str, min_size?: float (10), max_size?: float (100), cap?: float}`
- **Notes**: Size nodes at about one to ten on screen (the `gephi_size_by_ranking` default, 10 to 100); widen the range for a large print. Unsized nodes render as invisible specks. `cap` gives every node at or above that value the largest size, so a few outliers do not shrink the rest; the reply gives `nodes_at_cap`, the legend keys sizes to the column's values up to the cap, and Gephi's Appearance panel is left unchanged because it has no cap. With a filter on, only the visible nodes change (plugin 1.5.0 on), as with Gephi's Apply button; the reply's `view` and `filter_active` say so. A capped ranking sizes every node.

### gephi_edge_thickness_by_weight
- **Method**: POST `/appearance/edge/thickness-by-weight`
- **Params**: `{min_thickness?: float (1), max_thickness?: float (5)}`
- **Notes**: Scales edge thickness proportionally to weight values. The legend keys it as edge width on the weights, from the thinnest to the thickest line.

## Layout

### gephi_run_layout
- **Method**: POST `/layout/run`
- **Params**: `{algorithm: str, iterations?: int (1000), properties?: {name: value}, sync?: bool (false)}`
- **Returns**: `applied` reads back the value each matched setting holds, under its property key, with `applied_note` saying so (plugin 1.6.0+); cite it to confirm what the run used. Any setting name that matches no property of the layout is listed in `unapplied_params` with a `warning`; it was not applied, so fix the name and rerun. A `sync` run ends with a positions check: if the layout exploded numerically (coordinates that are not finite or absurdly large, which ForceAtlas 2 can produce on weighted graphs with a strong hub), the reply carries `layout_exploded` with the affected nodes and the fix. When it is present, do not export or style; follow the fix first. If the error says Gephi's UI thread is unresponsive, the reply carries `guidance`: the queued layout may still start once the thread frees, so call `gephi_get_layout_status` before any retry and do not retry while it reports running.
- **Notes**: Without `sync`, returns at once with status "running" (poll `gephi_get_layout_status`); with `sync: true`, waits until the layout finishes. Use `sync: true` for passes run one after another, so the next pass does not start on a moving graph. Algorithm names: forceatlas2, yifanhu, openord, fruchterman, circular, random (plus any layout plugin installed in Gephi; `gephi_get_available_layouts` lists what is present). Check property spelling against `gephi_get_layout_properties`: OpenOrd takes display names (`"Edge Cut"`, `"Layout Size"`), ForceAtlas 2 and Yifan Hu take camelCase. See references/layout-guide.md.
- **Developer note**: when calling the HTTP API directly, `/layout/run` takes tuning values under the key `properties`; values sent under `params` are ignored and the layout runs on its defaults.

### gephi_stop_layout
- **Method**: POST `/layout/stop`
- **Notes**: The session receipt then reports the stopped run with `stopped_before_finishing` and `iterations_requested`, whether or not the run was started with `sync`.

### gephi_get_layout_status
- **Method**: GET `/layout/status`
- **Returns**: `{success, running, layout?, last_run?: {layout, iterations, applied, applied_note}}`; `last_run` (plugin 1.6.0+) is the last layout started and the settings it applied.

### gephi_get_available_layouts
- **Method**: GET `/layout/available`
- **Returns**: `{success, layouts: [{name}]}`

### gephi_get_layout_properties
- **Method**: GET `/layout/properties`
- **Params**: `{algorithm: str}`
- **Returns**: `{success, algorithm, values_are, properties: [{key?, name, display_name, type, value, description}]}`; `key` (plugin 1.6.0+) is the short name to pass to `gephi_run_layout`, and `values_are` says the values are defaults.
- **Notes**: `value` is the layout's default, not a setting made earlier: each call builds a fresh layout instance, so it never reflects a previous `gephi_run_layout`. The `description` field also states the default in prose.

### gephi_set_layout_properties
- **Method**: POST `/layout/properties`
- **Params**: `{algorithm: str, properties: {name: value}, iterations?: int (1000)}`
- **Returns**: `{success, layout, configured, running: false, staged, unapplied_params?}`
- **Notes**: Stages the settings without running anything; the next `gephi_run_layout` of the same algorithm applies them. `staged` echoes the values read back (plugin 1.6.0+). Prefer `gephi_run_layout` with `properties`, which sets and runs in one call.

### gephi_similarity_layout
- **Method**: computed server-side (Python), positions pushed via POST `/graph/nodes/positions`
- **Params**: `{basis?: "spectral"|"role" ("spectral"), projection?: "auto"|"umap"|"tsne"|"spectral"|"pca", dimensions?: int (8), finish_noverlap?: bool (true)}`
- **Notes**: Positions nodes by a spectral embedding (normalized-Laplacian eigenmaps), not springs. Proximity = structurally close, which often means directly connected; it is NOT a role map, so never present nearby nodes as playing the same role. With `basis="role"`, nodes are placed by twelve role features (degree, neighbours' degree, clustering, triangles, two-hop reach, and their neighbour averages): proximity = similar role, but similar-role nodes can also be connected, so never call them unconnected; the role basis ignores edge weights. The spectral basis uses them: a heavier tie draws its ends closer, a tie of weight 0 draws nothing, a negative weight is refused, and weights that mean distance are read backwards. A graph in several pieces is laid out piece by piece (spectral basis), packed in rows with pieces under five nodes in one block; distances between pieces mean nothing. On sparse, tree-like networks a few loosely attached chains can stretch across the spectral map and squeeze the rest; read it alongside ForceAtlas 2. The base projections (`spectral`, `pca`) are reproducible: the same graph gets the same positions on every run, whatever order its nodes and edges arrive in. A piece with repeated eigenvalues (a ring, a star, a grid) has no single spectral drawing; the one it gets follows the node ids, so renaming nodes can turn it. About 10,000 nodes and 50,000 edges take under a second, 50,000 and 250,000 a few seconds, whatever the shape: hanging trees and chains are eliminated exactly before the rest is solved. The solver has a fixed allowance of work; if a piece exhausts it, that piece is placed by an approximate embedding and the result carries an `embedding_note` naming it, to be passed on and its fine detail read with care. With `auto`, a `projection_note` appears when the base projection was used because umap-learn and scikit-learn are missing.

### gephi_community_layout
- **Method**: computed server-side (Python), positions pushed via POST `/graph/nodes/positions`
- **Params**: `{partition_column?: str ("Modularity Class"), min_community_size?: int (6), finish_noverlap?: bool (true)}`
- **Returns**: includes `separation_before`/`separation_after` (1.0 = fully mixed, near 0 = tight discs)
- **Notes**: One radial fan per community, packed as discs. For tree-like networks (replies, retweets) where force layouts often leave communities mixed; compare the two by `gephi_visual_qa`'s separation. Reading rule: disc placement is legibility, not structure; say so.

## Statistics

### gephi_compute_modularity
- **Method**: POST `/statistics/modularity`
- **Params**: `{resolution?: float (1.0)}`
- **Creates**: `modularity_class` (Integer) on nodes
- **Returns**: `{success, modularity}`
- **Notes**: Higher resolution = fewer, larger communities (Gephi merges as the value rises, the reverse of the literature's convention). Use `gephi_color_by_partition` with `modularity_class` afterwards. A run is stopped after 45 s (`GEPHI_MODULARITY_DEADLINE`) and its column left as it was. On Gephi before 0.11.4, where modularity occasionally never converges (gephi#1630), a stopped run is repeated once and `reruns_after_nonconvergence` says so; from 0.11.4 the stop is reported, and on a very large graph the fix is a longer deadline.

### gephi_community_stability
- **Method**: runs community detection `runs` times on the unchanged graph, reading the partition back between runs, and measures how often each pair of nodes lands together. Writes its results to their own columns so the run already on the graph survives.
- **Params**: `{runs: int (20), resolution: float (1.0), consensus_column: str ("consensus_community"), core_column: str ("stable_core")}`.
- **Returns**: `{success, runs, distinct_partitions, mean_stability, unstable_nodes: [{node, stability}], stable_cores: {threshold, cores, share_of_nodes, largest}, consensus_warning?, consensus_column, core_column, stability_column, reruns_after_nonconvergence?, caveats?}`. Graphs of 50 nodes or fewer also return `node_stability: {id: 0-1}` and `consensus_groups`; larger graphs return `consensus_group_sizes` and keep per-node values on the graph.
- **Writes**: `stable_core` (core id, -1 for nodes in no core), `consensus_community`, `community_stability` (per node, 0-1).
- **Notes**: use this BEFORE describing communities as a finding. Gephi reports one partition as though it were the answer; it is one draw. A node's stability is the chance that a node grouped with it in one run is grouped with it in another: 1.0 when its community-mates never change, 0.5 when half of them do. Stable cores are groups held together in at least 90% of runs. Small stable cores appear even in a randomly wired network, so their number or coverage is not evidence of communities: judge by `mean_stability` and by how large the biggest cores are. The consensus keeps pairs that agreed more often than not; on large sparse graphs those pairs chain into one giant group, and `consensus_warning` then says to read the stable cores instead. A run Gephi fails to finish is stopped and never read back; on Gephi before 0.11.4 it is repeated (`reruns_after_nonconvergence`), from 0.11.4 the analysis stops and says so. Fewer than 2 runs is refused, and a partition that cannot be read back is an error rather than an empty result, because empty is indistinguishable from stable.

### gephi_compute_degree
- **Method**: POST `/statistics/degree`
- **Creates**: `degree`, `indegree`, `outdegree` on nodes
- **Returns**: `{success, average_degree}`

### gephi_list_statistics
- **Method**: GET `/statistics/available`
- **Returns**: every statistic name available in this Gephi instance, including built-ins and any installed plugin metric (e.g. Leiden Algorithm from the Gephi plugin portal)
- **Notes**: run any listed name with `gephi_run_statistic`.

### gephi_run_statistic
- **Params**: `{name: str, params?: dict}`. `name` matches an entry from `gephi_list_statistics` (case-insensitive); `params` is an optional `{property: value}` map set on the statistic before it runs
- **Notes**: the passthrough to Gephi's plugin ecosystem: install a metric plugin in Gephi (Tools > Plugins) and it is immediately runnable here. `gephi_run_statistic("Weighted Degree")` writes a "Weighted Degree" column, the sum of each node's edge weights. Plugin statistics configured by a UI dialog usually need `params` (their fields start null/zero). Results land in node/edge columns as usual. `panel_result` (plugin 1.5.0 on) is the line Gephi's Statistics panel shows for the run, when the statistic gives one: the headline for a plugin metric with no named field in the reply. It is display text and may be rounded. From plugin 1.5.2, a statistic that is already running is refused with "already running" rather than started a second time.

### gephi_stop_statistic
- **Method**: POST `/statistics/stop`
- **Returns**: `{success, message, stopped: [name], cannot_stop?: [name]}`
- **Notes**: Stops a statistic still running in Gephi; the stopped run writes nothing, so columns keep their earlier values. Interrupting a statistic's call from the chat stops it in Gephi too. Runs even while another tool is working.

### gephi_find_shortest_path
- **Method**: POST `/graph/shortest-path`
- **Params**: `{source: str, target: str, weighting?: "none"|"distance"|"strength", follow_direction?: bool (true), mark_column?: str}`
- **Returns**: `{success, found, steps, length?, weighting, equally_short_paths, path: [{id, label}], mark_column?}`
- **Notes**: "none" counts steps; "distance" reads weight as length; "strength" reads a heavier edge as a closer tie (length 1/weight). When `equally_short_paths` is above 1 the path is one of several, so its middle nodes are not the only link. `mark_column` writes true/false on nodes and edges for colouring.

### gephi_profile_graph
- **Method**: exports the graph (GEXF) and computes size, density, degree distribution, connectivity, weight signal, modularity, and clustering coefficient in one call
- **Params**: `{include_slow?: bool (false)}`: also computes average path length/diameter when true (expensive; only sensible under ~3k nodes)
- **Notes**: run this first, before analyzing anything else. Its `degree` block gives `min`, `median`, `max`, `gini` (degree inequality, 0 equal to 1 one node holding every tie), and `top_5pct_edge_share`, which describe a heavy tail without fitting a curve. `centralization.degree` is Freeman's degree centralization, 0 (every node has as many contacts as any other) to 1 (a star), counted on each node's distinct contacts, so direction, repeated ties and self-loops are set aside; null below three nodes. Auto-raises flags (fragmentation, hub dominance, likely hairball) to guide layout/sizing/coloring choices downstream.
- **Type signals**: `type_signals` is a list of `{type, evidence, reading, question}` for `two_mode`, `all_ties_returned`, `negative_weights`, `self_loops`, `time` and `weight_meaning`. The `time` evidence counts the nodes and ties that have a time on the timeline and names the columns that hold times; when both counts are zero, the dates are not on the timeline yet (`gephi_set_time_from_columns`). Each is a question to put to the person, never a statement of what the network is; SKILL.md has the table of what each one changes.

### gephi_compute_betweenness
- **Method**: POST `/statistics/betweenness`
- **Creates**: `betweenesscentrality`, `closnesscentrality`, `harmonicclosnesscentrality`, `eccentricity` on nodes
- **Returns**: `{success, average_path_length, diameter, radius}`
- **Notes**: Slow on large graphs (>10k nodes). Also computes closeness and eccentricity. Gephi's closeness carries a known caveat, listed in the reply's `caveats`; PageRank is the safer read for "central to the whole network".

### gephi_compute_pagerank
- **Method**: POST `/statistics/pagerank`
- **Creates**: `pageranks` on nodes
- **Returns**: `{success, statistic}`

### gephi_compute_eigenvector
- **Method**: POST `/statistics/run` (Eigenvector Centrality)
- **Params**: `{iterations?: int (1000)}`
- **Creates**: `eigencentrality` on nodes
- **Notes**: Gephi's own default of 100 iterations stops before the values settle on some networks and can put the wrong node first; the tool runs 1,000. Values can still differ from an exact calculation by up to about a tenth, so do not rank on small differences; compare with PageRank and say so when they disagree.

### gephi_compute_connected_components
- **Method**: POST `/statistics/connected-components`
- **Creates**: `componentnumber` on nodes
- **Returns**: `{success, connected_components}`

### gephi_compute_clustering_coefficient
- **Method**: POST `/statistics/clustering-coefficient`
- **Creates**: `clustering` on nodes
- **Returns**: `{success, average_clustering_coefficient}`

### gephi_compute_avg_path_length
- **Method**: POST `/statistics/avg-path-length`
- **Returns**: `{success, average_path_length, diameter, radius}`

### gephi_compute_hits
- **Method**: POST `/statistics/hits`
- **Creates**: `Authority`, `Hub` on nodes

### gephi_label_clusters
- **Method**: GEXF export + one batch label write (POST `/graph/nodes/attributes`) + preview settings
- **Params**: `{partition_column: str, names?: {group_value: caption}, caption_scale?: float (1.0), prefer?: "degree"|"size" ("degree"), restore?: bool (false)}`
- **Returns**: `{labeled: {group: {node, label}}, blanked}` or `{restored}`
- **Usage**: Caption clusters the way visual network analysis does: blanks all labels,
  names each cluster's top-degree hub (hubs sit near their region's center), and turns
  on a labeled preview with a white outline. `caption_scale` multiplies the computed
  caption size (1.5 to 2 for louder, map-style captions); `prefer: "size"` anchors each
  caption on the visually largest node instead, useful when a hub is buried in a dense
  core. Originals are saved to `label_backup`; `restore: true` reverses everything.

## Analysis & Counterfactual

### gephi_whatif
- **Method**: duplicates the current workspace (auto-opens the copy), computes a baseline profile, applies the edits to the copy, recomputes the profile, diffs them, then deletes the scratch copy and switches back to the original, all in one call. The real graph is never modified.
- **Params**: `{edits: [op...], include_slow?: bool (false)}` where each op is one of `{"op":"remove_node","id"}`, `{"op":"remove_nodes","ids":[...]}`, `{"op":"add_edge","source","target","weight"?,"directed"?}`, `{"op":"remove_edge","source","target"}`. `include_slow` also diffs avg path length/diameter.
- **Returns**: `{success, edits_applied, diff: [{metric, before, after, delta}], cleanup: {scratch_deleted, returned_to_workspace_id, scratch_kept?, note?}}`. `diff` covers nodes, edges, density, degree, components, the share of nodes in the largest component, isolates, modularity, clustering (+ path length/diameter when `include_slow`).
- **Notes**: for robustness / "what would happen if X were removed" claims. Cleanup runs even if an edit fails, and the scratch copy is deleted; the one exception is an original workspace closed while the tool ran, when the copy may be the last copy of the graph: it is kept, renamed `what-if copy, edited: <name>`, and `cleanup.scratch_kept` and `cleanup.note` say so (tell the person the copy carries the edits). On a failed edit the run stops and reports the failure with no diff. Returns measurements, not conclusions: narrate them, and treat a counterfactual on a small/skewed graph with the same caution as any single sample. See references/claim-verification.md.

### gephi_edge_sensitivity
- **Method**: reads every node and edge once (`GET /graph/nodes`, `GET /graph/edges`, the full graph with filters ignored), rebuilds the graph under each edge definition in the server, and measures the claim in each. Writes nothing to Gephi.
- **Params**: `{claim: {...}, drop_weight_below?: [float], uncertain?: {column, values: [..]} | {column, below: float}, type_column?: str}`. `claim` is one of `{"kind":"top_rank","metric","node","top"}`, `{"kind":"higher","metric","a","b"}`, `{"kind":"connected","a","b"}`, `{"kind":"cut_node","node"}`, `{"kind":"same_group","a","b","seeds"?: 5}`; `metric` is `degree`, `weighted_degree`, `betweenness`, `effective_size`, `constraint` (ranked lowest first), or `brokerage` with `"role"` (a `gephi_brokerage` role, or `"total"`) and `"group_column"`; the last three are refused past 100,000 edges, and a node with no value (no ties, or no group) ranks below every node with one. Nodes by id or unique label.
- **Definitions**: all ties (the reference); weight cuts (`drop_weight_below`, or, when weights vary and none are given, the ties at the lowest weight dropped and the ties below the median dropped; a cut reads the weight between two nodes, all their ties added, as the measures do); uncertain ties dropped (`uncertain`; ties with no value are kept and counted in `edges_without_value`); each type alone and each type removed (`type_column`: an edge column, `"label"`, or `"type"` for Gephi's own edge type, the one `gephi_add_edges`' `edge_type` sets, which plugin 1.8.0 and later send; the 8 most frequent types). A definition that drops no tie or every tie is skipped, and one keeping the same ties as another is listed once; `notes` says which.
- **Returns**: `{success, claim, graph: {nodes, edges, directed}, variants: [{name, family, edges_kept, edges_dropped, holds, value?, rank?, tied_with?, values?, degree?, together_in?, seeds_split?}], summary: {holds_on_full_graph, holds_in, out_of, breaks_in, seeds_split_in, sentence}, notes}`.
- **Notes**: for "does this finding depend on how the ties were coded?". It complements `gephi_community_stability` (are the groups stable across runs?) and `gephi_whatif` (does the network survive losing a node?). Report `summary.sentence` with the claim ("holds in 4 of 5 edge definitions; breaks with: weight >= 2"), not the full-graph verdict alone. A `top_rank` claim holds only when ties do not push the node out of the top k; values within floating-point rounding count as tied, and so are never "higher". Betweenness counts unweighted shortest paths, as Gephi does, and is refused past 3,000 nodes; groups come from Louvain over several seeds, so seed noise shows in `together_in`, and `seeds_split_in` names the rows where the seeds disagreed: a verdict there is the majority of a split, not evidence that the definition matters. A directed graph is grouped with both directions of a tie added together. In `uncertain`, a number matches a number (`0` matches Gephi's `0.0`), text holding a number counts under `below`, and a `below` rule on a column with no numbers is refused. Everything is recomputed in the server, so values can differ slightly from Gephi's own columns. "Only type T" asks a narrower question (does the pattern exist within one relation?) and breaks more often by design. Past 200,000 edges, or when Gephi returns fewer nodes or edges than the graph holds, the tool refuses rather than measure part of the graph. See references/claim-verification.md.

### gephi_group_mixing
- **Method**: reads every node (with the one column) and every edge once (`GET /graph/nodes`, `GET /graph/edges`), and computes in the server. Writes nothing to Gephi.
- **Params**: `{column: str, numeric?: bool, permutations?: int (1000; 100 to 10,000), seed?: int}`.
- **Returns**: `{success, column, numeric, graph: {nodes, ties, directed}, observed: {ei?, assortativity}, groups?: {value: {size, internal, external, ei}}, chance: {measure: {observed, mean, low, high, share, compared}}, permutations, seed, left_out: {nodes, ties}, set_aside: {self_loops, repeated_ties}, notes, sentence}`.
- **Notes**: for "these groups keep to themselves". A large group has mostly internal ties even when ties form at random, so the E-I index, (external - internal) / (external + internal), and assortativity are each compared with the same measure after the group labels are shuffled across the nodes, keeping every tie and every group's size. `low` and `high` bound the middle 95% of the shuffles; `share` is the fraction at least as far from the shuffled mean as the observed value, (k + 1) / (n + 1), never 0. Above 0.05, `sentence` says the value is within what shuffled labels produce; report it that way, never as a difference. `numeric: true` measures a number column by numeric assortativity. Nodes with no value are left out with their ties and counted. Self-loops and repeated ties are set aside; each pair counts one tie. `seed` repeats a run; one is drawn and returned when omitted. Past 200,000 edges, or on a short read, the tool refuses. Recorded under `analyses` in `gephi_session_receipt`.

### gephi_compare_to_random
- **Method**: reads every node and edge once (`GET /graph/nodes`, `GET /graph/edges`), rewires in the server, and measures each rewired graph. Writes nothing to Gephi.
- **Params**: `{rewirings?: int (100; 20 to 1,000), seed?: int, mode_column?: str, keep?: str, rule_column?: str, time_column?: str, time_rule?: "not_later"|"not_earlier"|"overlap"}`. `mode_column` and `keep` go together, named as for `gephi_bipartite_projection`; `rule_column` and the time pair need both. `time_column` and `time_rule` go together.
- **Returns**: `{success, graph: {nodes, ties, directed}, observed: {clustering, modularity}, chance: {clustering, modularity}, rewirings, swaps: {burn_in, between}, seed, set_aside, notes, sentence}`; with `mode_column`, also `{mode_column, kept_mode, memberships}` and no `set_aside`; with a rule, also `{rule_column?, time_column?, time_rule?, without_rule: {clustering, modularity}, never_moved}`. Each chance entry is `{observed, mean, low, high, share, compared}`; `compared` counts the chance values where the measure is defined, and the sentence says how many were left out.
- **Two-mode data**: for a claim about a projection (people tied by the events they shared), run it in the two-mode workspace with `mode_column` and `keep`, never on the projection. Everyone at one event is tied to everyone else there, so a projection is clustered whoever attended, and rewiring its ties reports that as a finding. The projection is compared instead with projections of shuffled memberships: every person keeps their number of events, every event its size (Newman, Strogatz, and Watts 2001). The limit is 60,000 ties the projection could hold.
- **When a rule decided who could join what** (members of one chamber, entrants of one sex, staff of one site): name a column that both kinds of node carry as `rule_column`. A node is then placed only with a partner that shares a value; `|` separates several values, and a node with none is open to all (counted in `notes`). `chance` holds the shuffles that obey the rule and `without_rule` those that ignore it, and the `sentence` says when the rule accounts for a pattern, had been hiding one, or makes a difference too small to tell. Report both. The run takes about twice as long. Refused when a recorded membership breaks the rule, when the rule forbids nothing, or when no other arrangement is found. `never_moved` counts the memberships every shuffle under the rule kept; when it is large, a pattern within chance says little about choice.
- **When time decided it** (a paper uses only sources already out, people attend only while they are there): give `time_column`, holding a year, month, day (`1998-05-02`) or range (`1990/2005`, either end may be blank) on both kinds of node, and `time_rule`: `not_later` when the partner must be no later than the kept node, `not_earlier` when no earlier, `overlap` when their times must meet. A year covers all its days, so the same year fits every rule. Works alone or with `rule_column`, and then both must permit. Separate start and end columns must first be joined into one range column.
- **Notes**: for "this network is unusually clustered" or "it divides into communities". A graph with a few hubs shows both whatever made its ties, so average clustering and Louvain modularity are compared with graphs whose ties are swapped so every node keeps its degree (in and out separately when directed), with no self-loop or repeated tie. One chain of swap attempts: 10 per edge before the first rewired graph, then 1 per edge between graphs. A refused attempt still counts, so the rewired graphs are drawn uniformly from the graphs with these degrees; a directed graph trades the heads of two ties, so a two-mode graph (people to organisations) can be rewired. `share` is the fraction of rewired graphs scoring at least the observed value, (k + 1) / (n + 1); above 0.05 the `sentence` says the value is within what rewiring produces. It complements `gephi_community_stability`, which asks whether the groups are stable, not whether they exceed what the degrees produce. A graph more divided than chance can still be divided wrongly by the algorithm, so when modularity is above chance the `sentence` says to run it before naming a group. Refuses past 20,000 edges (100 rewirings of 10,000 edges take about half a minute), on a short read, and for a graph too small or too dense to rewire. Recorded under `analyses` in `gephi_session_receipt`.

### gephi_brokerage
- **Method**: reads every node (with the group column, if one is named) and every edge once (`GET /graph/nodes`, `GET /graph/edges`), and computes in the server. Writes to Gephi only with `write_columns`: it lists the node columns (`GET /graph/columns`), makes the new ones (`POST /graph/columns/add`) and sends every node's values in one batch (`POST /graph/nodes/attributes`).
- **Params**: `{group_column?: str, weighted?: bool (false), top?: int (10; 1 to 1,000), write_columns?: bool (false), overwrite?: bool (false)}`.
- **Returns**: `{success, graph: {nodes, ties, directed}, weighted, holes: {node: {constraint, effective_size}}, lowest_constraint: [{id, label, constraint, effective_size}], roles?: {node: {role: n, total}}, top_per_role?: {role: [{id, label, count}]}, role_names?, group_column?, left_out_paths?, set_aside: {self_loops, repeated_ties}, columns_written, notes}`.
- **Notes**: for "she is a broker" or "he links the teams". Betweenness counts shortest paths through a node and says nothing about whether its contacts are otherwise unconnected or which groups it joins. Burt's constraint (low means the node's contacts are not tied to each other, from networkx) and effective size (contacts minus their redundancy, by Burt's definition: a contact's tie to a third party is scaled by the contact's strongest tie) are reported for every node; a node with no ties has neither, reported as null, never 0. With `group_column`, each node's open two-step paths a -> v -> c (a and c not tied, and not the same node) are counted in the Gould-Fernandez roles: coordinator (all three in one group), itinerant (a and c share a group v is outside), representative (v carries its group's ties out), gatekeeper (v lets ties into its group), and liaison (three groups). An undirected graph merges representative and gatekeeper into `representative_or_gatekeeper` and counts each pair {a, c} once. Paths through a node with no group value are left out and counted in `left_out_paths`. `weighted: true` uses weights as tie strength; repeated ties merge with their weights added, and self-loops are set aside. Weights must be zero or more; a negative weight is refused, since both measures read a weight as a share of tie strength. `write_columns` writes `constraint`, `effective_size` and, with groups, `broker_<role>` and `broker_total` for sizing or colouring the map; an existing column of the same name is refused by name unless `overwrite: true`, and even then when it holds another type (Gephi would convert the values: 0.72 into an integer column is 0). If nodes were removed between the read and the write, the tool reports an error rather than columns written. Past 100,000 edges, or on a short read, the tool refuses. Recorded under `analyses` in `gephi_session_receipt`.

### gephi_compare_partitions
- **Method**: reads the graph and compares two groupings of the same nodes; writes nothing
- **Params**: `{column: str, against: str}`: node columns by id or by the title shown in Gephi
- **Returns**: `{success, column, against, compared, left_out, adjusted_rand, normalized_mutual_information, table: {group: {value: count}}, groups: [{group, size, mostly, share, tied?}]}`; `tied` lists the values that tie for most common, and then `mostly` is only the first by name
- **Notes**: for "do the detected communities match the factions, departments, or sites?". Read `groups` first: for each group in `column`, the `against` value most of its members hold and the share that do. `adjusted_rand` is 1 for the same grouping and about 0 for chance, and can go below 0 (Hubert and Arabie 1985); `normalized_mutual_information` runs from 0 (one grouping says nothing about the other) to 1 (Danon et al. 2005). Group names do not matter. State no verdict from a score alone, and check community stability before reading detected groups.

### gephi_compare_nodes
- **Method**: reads both nodes (`GET /graph/node/get/{id}`) and compares one metric
- **Params**: `{id_a: str, id_b: str, metric: str}`. `metric` is a node attribute (`"Betweenness Centrality"`, `"Degree"`, `"pageranks"`, `"frequency"`) or a built-in field (`"size"`); attributes are checked before top-level fields
- **Returns**: `{success, metric, a, b, higher, difference}`. `higher` is the id of the larger value (null on a tie); `difference` is `abs(a-b)`. Errors clearly if the metric column is absent from a node (compute that statistic first). Refuses when either value is NaN (the statistic is undefined for that node), since NaN ranks neither above nor below, and when either is true or false, which is a yes or no rather than a measure.
- **Notes**: the deterministic answer to "is X more [central/connected] than Y". See references/claim-verification.md.

### gephi_claim_record
- **Method**: re-reads every cited node (`GET /graph/node/get/{id}`) and checks the cited values against the live graph; writes nothing to the graph
- **Params**: `{claim: str, classification: str, verdict: "confirmed"|"refuted"|"cant_tell", metric?: str, nodes?: [id], values?: {id: number}, numbers?: {name: value}, caveat?: str, export?: path}`
- **Returns**: a structured record (also as `structuredContent`): `{claim, classification, metric, verdict, verified, evidence: {nodes: [{id, label, value, cited}]}, numbers, caveat, checks: {status, values_matched, nodes_checked, nodes_missing, value_mismatches}, caption, export?}`. `verified` is true only when at least one value was cited under `values`, every one equals the live value, and every cited node exists. `checks.status` is `matched`, `mismatch` (a node is missing or a value differs) or `nothing_checked` (no value was cited). `numbers` are kept as given and never re-read, and the caption says so. The verdict itself is never changed by the tool.
- **Notes**: the receipt behind a verified claim. Call it after measuring, with the ids and numbers the verdict rests on; `caption` is one sentence ready for a figure caption or methods appendix, and `export` writes the record as JSON. See references/claim-verification.md.

### gephi_compare_workspaces
- **Method**: reads both workspaces (switching to each and back), diffs node and edge sets, and, when `compare` names a numeric column, tracks it across the nodes present in both.
- **Params**: `{before: int, after: int, compare?: str, directed?: bool (false)}`. Workspace arguments are zero-based indices: the `index` in each `gephi_list_workspaces` entry, not its `id`.
- **Returns**: `{success, nodes: {added, removed, shared, before, after}, edges: {added, removed, shared, directed}, changed: {column, comparable, grew, shrank, unchanged}|null, warning?, workspace_warning?}`. `workspace_warning` means Gephi could not be switched back to the workspace that was on screen: check `gephi_list_workspaces` and switch back before going on.
- **Notes**: the comparison rests on node identity. Two graphs sharing no nodes carry a warning, because a mismatched identifier looks exactly like a network that replaced every member and is much more common; their `added` and `removed` lists then hold five examples each, with the totals in `added_count` and `removed_count`, and `nodes.label_overlap` (count, `unique_on_both_sides`, and examples) says whether the labels match instead, so the labels need not be read by hand; a label is a candidate key only when one node on each side carries it. When the graphs overlap, a list longer than 200 is cut to its first 200 entries with its `_count`, so one coincidental shared id cannot bring back thousands. Omitting `compare` returns `changed: null` rather than an empty section, since an empty one reads as a finding that nothing moved.

### gephi_bipartite_layout
- **Method**: reads the graph, computes two columns of coordinates in Python, and pushes them as positions. No Gephi layout plugin is involved.
- **Params**: `{mode_column: str, separation?: float (600), spacing?: float (60)}`.
- **Returns**: `{success, positioned, modes: {left, right}, mode_column}`.
- **Notes**: `mode_column` names the attribute separating the two kinds of node: Gephi has no concept of a mode, so it must be told. A column holding more than two distinct values is refused rather than guessed at.

### gephi_bipartite_projection
- **Method**: collapses a two-mode network onto one mode, joining nodes that share a partner, then builds the result in a NEW workspace. The original is untouched.
- **Params**: `{mode_column: str, keep: str, workspace_name?: str, weighting?: "shared" | "jaccard" | "newman" ("shared")}`.
- **Returns**: `{success, nodes, edges, kept_mode, weighting, note, warning?, within_mode_edges?, edges_without_mode?}`.
- **Weighting**: "shared" counts the partners two nodes share; "jaccard" divides that by all the partners either has, so the most active people do not dominate "who is closest"; "newman" counts each shared partner as 1/(its members - 1), so a small meeting ties people more closely than a large gathering (Newman 2001, the usual choice for coauthorship). Say which weighting a reported tie uses.
- **Notes**: the standard way to analyse two-mode data (people by events, authors by concepts) as a social network; Gephi cannot do it at all. Nodes sharing no partner are kept with no edges, because dropping them would quietly remove people from the network. An edge joining two nodes of the same mode means the data is not bipartite; those edges are ignored and reported. A node with no value in the mode column is in neither mode, so it is never counted as a shared partner; edges touching one are ignored and counted in `edges_without_mode`.

## Filters

### gephi_filter_by_degree
- **Method**: POST `/filter/degree`
- **Params**: `{min: int (0), max: int (0), dry_run?: bool (false)}` (max=0 for no upper limit)
- **Returns**: `{success, removed, remaining_nodes}`
- **Warning**: Destructive: deletes the nodes outside the range (`gephi_reset_filters` does not bring them back). `dry_run: true` counts what would be removed and changes nothing. A real run takes an undo snapshot first; `gephi_undo` restores the graph (one level, no redo). To hide instead, use `gephi_apply_filter`.

### gephi_filter_by_edge_weight
- **Method**: POST `/filter/edge-weight`
- **Params**: `{min: float (0), max: float (0), dry_run?: bool (false)}` (max=0 for no upper limit)
- **Returns**: `{success, removed, remaining_edges}`
- **Warning**: Destructive: deletes the edges outside the range. `dry_run: true` counts first and changes nothing. A real run takes an undo snapshot first; `gephi_undo` reverses it (one level).

### gephi_remove_isolates
- **Method**: POST `/filter/remove-isolates`
- **Params**: `{dry_run?: bool (false)}`
- **Returns**: `{success, removed, remaining_nodes}`; with `dry_run`, `{success, dry_run, would_remove, remaining_nodes}` and nothing changes
- **Notes**: Removes all nodes with degree 0. Destructive; takes an undo snapshot first (`gephi_undo` reverses it). Run with `dry_run` first and say how many would go: isolates can be a finding, not noise.

### gephi_extract_ego_network
- **Method**: POST `/filter/ego-network`
- **Params**: `{node_id: str, depth?: int (1)}`
- **Returns**: `{success, kept_nodes, removed_nodes}`
- **Notes**: Keeps only the specified node and neighbors within depth. Destructive; takes an undo snapshot first (`gephi_undo` reverses it).

### gephi_extract_giant_component
- **Method**: POST `/filter/giant-component`
- **Params**: `{}` (empty)
- **Returns**: `{success, kept_nodes, removed_nodes, component_count}`
- **Notes**: Runs connected components, keeps only the largest. Destructive; takes an undo snapshot first (`gephi_undo` reverses it).

### gephi_reset_filters
- **Method**: POST `/filter/reset`
- **Params**: `{}` (empty)
- **Notes**: Shows the whole graph again after `gephi_apply_filter` or `gephi_apply_filters`. It does not restore anything a remove, extract, or `filter_by_*` tool deleted; use `gephi_undo` for that.

### gephi_extract_backbone
- **Method**: fetches all edges (GET `/graph/edges`), computes the disparity filter (Serrano, Boguna, and Vespignani 2009) client-side, removes every non-surviving edge in one request (POST `/graph/edges/remove`; one POST `/graph/edge/remove` per edge on a plugin without it)
- **Params**: `{alpha?: float (0.05), max_edges?: int (20000), connected?: bool (false)}`. Lower alpha keeps fewer edges (stricter backbone); max_edges is a safety cap on how many edges this fetches/prunes in one call. A graph with more edges than max_edges is refused, not pruned in part, because each tie is judged against the whole weight on its two nodes. Weights must be zero or more; a negative weight is refused. Direction is ignored: all the ties between two nodes, both ways round and of every type, are one contact, judged on their combined weight and kept or removed together
- **Returns**: `{success, stats: {edges_kept, edges_removed, alpha, nodes_without_ties, edges_kept_to_connect?}, edges_removed_from_graph}`
- **Connected**: the filter leaves a node whose ties are about equal with none, because none stands out; `nodes_without_ties` counts them. `connected: true` also keeps the strongest ties that hold each component together (a maximum spanning forest), so no node loses its last tie and no component splits. `edges_kept_to_connect` counts the ties kept for that reason alone: say so when reporting, since they did not pass the significance test
- **Warning**: Destructive; takes an undo snapshot first (`gephi_undo` reverses it). Works on any weighted graph, not just text networks: a principled alternative to a flat `min_edge_weight` cutoff (edge significance is judged per-node, relative to that node's own weight distribution, not one global threshold). Recompute modularity/betweenness afterward if needed; existing values describe the pre-prune graph.

### gephi_list_filters
- **Method**: GET `/filter/list`
- **Returns**: `{success, filters: [{name, category, description, properties: [{name, type}]}]}`
- **Usage**: discover every filter: built-in topology filters plus a per-column attribute filter for each column in the current graph. Read each filter's `properties` (a Range-typed property takes a `[low, high]` pair) before applying. The discover step before `gephi_apply_filter`. See references/filtering.md.

### gephi_apply_filter
- **Method**: POST `/filter/apply`
- **Params**: `{name, params?: {property: value}, action?: "select"|"new_workspace"|"column", column?, dry_run?: bool (false)}`
- **Returns**: dry run: counts of what would stay and go (`nodes_kept`, `nodes_removed`, and the edge equivalents); for `select`, `{success, filter, nodes_before, edges_before, nodes_after, edges_after}`; for `new_workspace`/`column`, a success message
- **Usage**: apply any filter by name. `select` (default) hides what the filter excludes and changes no data; `gephi_reset_filters` shows it again. `new_workspace` copies the filtered subgraph into a new workspace (use for repeated filtering on large graphs, since hidden elements stay in memory); `column` writes membership to a true/false column (not covered by the undo snapshot: call `gephi_snapshot` first if it may need undoing). `dry_run: true` counts what would stay and go and changes nothing. A `select` filter stays on, into later conversations, and exports and checks then read only the visible graph. For AND, OR or NOT across filters use `gephi_apply_filters`. See references/filtering.md.

### gephi_apply_filters
- **Method**: POST `/filter/combine`
- **Params**: `{filters: [{name, params?, exclude?: bool}], combine?: "all"|"any", action?: "select"|"new_workspace"|"column", column?, dry_run?: bool}`
- **Returns**: dry run `{success, nodes_kept, edges_kept, nodes_removed, edges_removed, combine, filters}`; otherwise as `gephi_apply_filter`, plus `combine` and `filters`
- **Usage**: several filters at once. `combine` "all" keeps what every filter keeps (AND), "any" what at least one keeps (OR); `exclude` inverts one filter (NOT). Run `dry_run` first and say what will be hidden. The combined query shows in Gephi's Filters panel, and a `select` filter stays on until `gephi_reset_filters`. `action: "column"` is not covered by the undo snapshot: call `gephi_snapshot` first if it may need undoing.

## Data Laboratory

### gephi_column_value_frequencies
- **Method**: POST `/datalab/frequencies`
- **Params**: `{column, target?: "node"|"edge"}`
- **Returns**: `{success, column, target, total, distinct_values, frequencies: {value: count}}`
- **Usage**: value distribution for a column: check group counts and skew before partitioning, or spot data-entry variants. Read-only.

### gephi_detect_duplicates
- **Method**: POST `/datalab/duplicates`
- **Params**: `{column, target?: "node"|"edge", case_sensitive?: bool}`
- **Returns**: `{success, column, group_count, duplicate_groups: [[id, ...], ...]}`
- **Usage**: find nodes or edges sharing a column value (same email, same normalized name). Pair with `gephi_merge_nodes` to dedupe. Read-only.
- **Limit**: matches whole values only, ignoring case unless `case_sensitive` is true. Variants such as "J. Smith" and "John Smith" do not match; write a normalised column first (`gephi_add_column`, then `gephi_batch_set_node_attributes`) and detect on that.

### gephi_merge_nodes
- **Method**: POST `/datalab/merge-nodes`
- **Params**: `{ids: [str, ...], into?: str}`
- **Returns**: `{success, into, merged_count, edges_moved, edges_dropped}`
- **Warning**: Destructive. Merges the given nodes into one (edges reassigned), deletes the rest. Only the survivor's own label and column values are kept. A tie the survivor already has to the same node (same type and direction) is dropped with its weight, not added; `edges_dropped` counts them, and which weight stays can depend on the order of `ids`. A tie between two merged nodes becomes a self-loop. `into` picks the survivor (default: first id). Takes an undo snapshot first; `gephi_undo` reverses only the most recent merge, so check each merge before the next.

### gephi_create_regex_column
- **Method**: POST `/datalab/regex-column`
- **Params**: `{column, new_column, regex, target?: "node"|"edge"}`
- **Returns**: `{success, column}`
- **Usage**: adds a boolean column flagging rows whose `column` value matches `regex`: mark a subset to color/size/filter by later, without hiding anything. Errors on invalid regex.

### gephi_edit_column
- **Method**: POST `/datalab/column/edit`
- **Params**: `{column, action: "delete"|"rename"|"convert"|"fill_empty"|"clear", target?: "node"|"edge", value?, type?, new_name?}`
- **Returns**: `{success, message, column?, values_lost?, filled?}`
- **Usage**: tidy one column. `convert` changes its type (`type`: string, integer, long, float, double, boolean) and reports `values_lost` for values that could not convert; `fill_empty` writes `value` only into empty cells. Gephi's own columns cannot be deleted, renamed or converted. Auto-snapshots first; `gephi_undo` reverses it.

## Timeline

### gephi_get_timeline
- **Method**: GET `/timeline`
- **Returns**: `{success, graph_is_dynamic, time_min?, time_max?, time_format, dynamic_columns: [...], timeline_enabled?, has_valid_bounds?, interval_start?, interval_end?}`
- **Usage**: report a graph's time data: whether it has any, its range, which columns vary over time, and the timeline's current interval. Read-only. Gephi's timeline itself is left to the user; to study one period, use `gephi_time_slice`.

### gephi_set_time_from_columns
- **Method**: POST `/time/from-columns`
- **Params**: `{start?: str, end?: str, target?: "node"|"edge", date_format?: str}`
- **Returns**: `{success, with_time, time_min?, time_max?}`
- **Usage**: gives nodes or edges their time from a start and/or end column, so the timeline, time slices and dynamic statistics work. Number columns (years) are used as they are; text dates need `date_format`, a Java date pattern such as "yyyy-MM-dd". Auto-snapshots first; `gephi_undo` reverses it.

### gephi_time_slice
- **Method**: POST `/time/slice`
- **Params**: `{start: float, end: float}`
- **Returns**: `{success, workspace_id, workspace_name, node_count, edge_count, source_node_count, source_edge_count}`
- **Usage**: opens the network as it was between `start` and `end` in a new workspace: nodes present at some moment in the window, and edges present then between them. Elements without time data count as always present. The source network and Gephi's timeline are unchanged. Slice each period, run the same statistics in each, and compare with `gephi_compare_workspaces`.

## Preview Settings

### gephi_get_preview_settings
- **Method**: GET `/preview/settings`
- **Returns**: `{success, settings: {property_name: value}}`

### gephi_set_preview_settings
- **Method**: POST `/preview/settings`
- **Params**: `{settings: {property: value}}`
- **Light-background edge default**: `{"edge.color": "#D0D0D0", "edge.opacity": 90, "edge.thickness": 1.0, "edge.curved": false}`. When edges are coloured by a column (`gephi_color_edges_by_partition`), leave `edge.color` out: it must stay `"original"` or the grey paints over the edge colours and the legend drops their key. `gephi_set_preview_settings` adds `edge_colour_note` when a setting does that. Label settings change labels only; they never reset edge values.
- **Common properties**:
  - `"node.label.show"`: true/false
  - `"edge.thickness"`: float
  - `"edge.curved"`: true/false
  - `"node.opacity"`: float (0-100)
  - `"edge.opacity"`: float (0-100)
  - `"background.color"`: "#rrggbb"

## Export

### gephi_export_png
- **Method**: POST `/export/png`
- **Params**: `{file: str, width?: int (1920), height?: int (1080)}`
- **Notes**: Automatically refreshes preview before export. Renders through Gephi's Preview pipeline (the graph's stored data), which has no concept of live selection; use gephi_export_screenshot when the figure needs to show what is currently selected.

### gephi_export_screenshot
- **Method**: POST `/export/screenshot`
- **Params**: `{file: str, scale?: int (2), transparent_background?: bool (false)}`
- **Notes**: Captures the LIVE Overview canvas via Gephi's own built-in screenshot feature (`org.gephi.visualization.api.ScreenshotController`; from plugin 1.5.0 it writes straight to the file, never opens a dialog, and leaves the toolbar's screenshot settings alone): selection highlighting, hover state, and current camera framing all show up exactly as rendered on screen, unlike gephi_export_png. `scale` is a multiplier on the current on-screen canvas size, not literal pixel dimensions. Visually rougher than Preview-based exports (no edge bundling, plainer typography), so prefer gephi_export_png for clean data-driven figures and this tool specifically when selection/on-screen state needs to be captured. Desktop only; the Overview window must be visible.

### gephi_export_pdf
- **Method**: POST `/export/pdf`
- **Params**: `{file: str}`
- **Notes**: Always a US Letter page, landscape (11 x 8.5 in) when the layout is wider than it is tall and portrait (8.5 x 11 in) otherwise; the reply's `page` says which. Plugins before 1.5.0 write A4.

### gephi_export_svg
- **Method**: POST `/export/svg`
- **Params**: `{file: str}`

### gephi_export_gexf
- **Method**: POST `/export/gexf`
- **Params**: `{file: str}`

### gephi_export
- **Method**: POST `/export/format`
- **Params**: `{file: str, format: str}`. `format` is the exporter name: `vna`, `pajek`, `dl`, `spreadsheet`, `gdf`, `json`, plus `gexf`/`graphml`/`csv` (`gml` is import-only; there is no exporter)
- **Notes**: the general export-by-format passthrough for interchange formats the dedicated tools do not cover (UCINET via `vna`/`dl`, Pajek, a spreadsheet for non-technical readers). Errors listing known formats if unrecognized.

### gephi_export_graphml
- **Method**: POST `/export/graphml`
- **Params**: `{file: str}`

### gephi_export_csv
- **Method**: POST `/export/csv`
- **Params**: `{file: str, separator?: str (","), target?: "nodes"|"edges"|"both"}`

### gephi_view_graph
- **Method**: POST `/export/gexf` (internal temp file), rendered client-side
- **Params**: `{max_nodes?: int (1500), title?: str ("Network view"), caption_column?: str, caption_names?: {group: name}}`
- **Notes**: MCP App tool. In hosts that support MCP Apps (claude.ai, Claude Desktop)
  it renders an interactive sigma.js view inline in the chat (pan, zoom, hover labels,
  click a node for attributes); graph data travels in the result's structuredContent.
  The app is a two-way instrument: per-node "Highlight connections" and "Ask Claude"
  buttons, a Refresh button that re-fetches from Gephi via an app-initiated tools/call,
  floating cluster captions when `caption_column` is set (size-weighted community
  centroids, toggleable), and a time slider when the GEXF is dynamic (spells).
  Hosts without MCP Apps get a text summary only, so use `gephi_export_png` there.
  Run a layout first so nodes are positioned. Graphs over `max_nodes` are trimmed to
  the highest-degree nodes (the summary says so).

### gephi_export_legend
- **Method**: draws an SVG key from the mappings applied in this session: node colour (by partition or ranking), node size, edge colour by partition, and edge width by weight. Swatch colours for a partition are read back from the graph (the edges, for edge colour), because Gephi assigns a palette itself when none is given and never reports which one.
- **Params**: `{file: str}` (an `.svg` path).
- **Returns**: `{success, file, items, left_out?}` or `{success: false, error}` when nothing has been mapped. `left_out` explains an edge colour key dropped because the export blends edge colours (`edge.color` not `original`).
- **Notes**: answers gephi/gephi#511: Gephi has never shipped a legend. It describes only what was applied through these tools; styling done by hand in the Gephi window is invisible to it, so it REFUSES rather than guessing. A legend guessed from an unknown appearance is worse in a published figure than no legend. Pair it with a PNG or PDF export.

### gephi_export_web_map
- **Method**: exports the graph as GEXF, then writes one self-contained HTML page with the vendored sigma.js viewer inlined. Nothing loads from the network, so the file opens offline in any browser.
- **Params**: `{file: str, caption: str, columns?: list[str], anonymous?: bool, title?: str, max_nodes?: int (5000), allow_trim?: bool}`.
- **Returns**: `{success, file, nodes, edges, columns, anonymous, trimmed, filtered, legend, legend_left_out, filter_warning?, label_note?}`.
- **Notes**: for sharing a map with collaborators, participants or readers: they can pan, zoom, search labels, and click a node for its ties and shared columns. What goes in is chosen, because the file outlives the session. `file` is an absolute path (or starts with `~`). Node ids never go in: a node with no label of its own is shown as "Node n". A label that repeats its node's id (a CSV import copies the id) is still a label and goes in; `label_note` counts such nodes, so ask whether the ids are names or addresses before sending, and export with `anonymous` if they are. Only the node columns named in `columns` (by id or title) carry values; an exact id or title always wins over a loose match (`interview notes` never reads `interview_notes`), and a loose name that fits two columns is refused. `anonymous` replaces every label with "Node 1", "Node 2", ... Edges carry only their ends, weight and colour. Read `columns` in the result back to the person before they send the file on. `caption` is required and shown on the page. The legend is `gephi_export_legend`'s, limited to mappings on shared columns and the edge weight; `legend_left_out` names any it dropped. Graphs over `max_nodes` are refused unless `allow_trim` keeps the highest-degree nodes, and then the page says how much it shows. With a Gephi filter on, the file holds the nodes the filter leaves visible; the page states how many of the whole graph's that is, and `filter_warning` says so. Recorded under `exports` in `gephi_session_receipt`.

### gephi_export_figure
- **Method**: exports the map, builds the key, and writes both as one figure: a PDF and a PNG at 300 dpi. Colour and size come from the mappings made through these tools; `partition_column` additionally reads each group's colour back off the graph, so a reopened project or a palette Gephi chose itself still gets a correct key.
- **Params**: `{file: str, title: str, subtitle?: str, partition_column?: str, extra_channels?: list, notes?: list[str], detail_column?: str, width?: int, height?: int}`.
- **Returns**: `{success, png, pdf, pages, channels, notes, warnings?}`.
- **Notes**: `title` and `notes` are claims about the world and are never generated, the same refusal `gephi_export_legend` makes about swatches. `extra_channels` carries a channel this server does not own (a plugin's shape mapping, say) as `{channel, column, items: [{label, glyph, note?, stat?}]}` where `glyph` is one of circle, square, triangle, diamond, star, pentagon, hexagon, cross; naming a glyph rather than a plugin keeps it coupled to nothing. `detail_column` adds a second page of magnified crops, one per value; the graph-to-pixel transform is derived from the image and then CHECKED against it, and the page is dropped with a warning if under half the sampled nodes land on drawn pixels, because a misaligned crop still looks plausible.

### gephi_session_receipt
- **Method**: reports the mappings in force, the statistics run and their parameters, the layout and its settings, and the plugin and server versions.
- **Params**: `{file?: str}`: writes JSON when given a path.
- **Returns**: `{success, legend, statistics, layout, analyses, exports, earlier, scope, versions: {server, plugin}, file?}`. `analyses` lists each `gephi_compare_partitions`, `gephi_community_stability`, `gephi_edge_sensitivity`, `gephi_group_mixing`, `gephi_compare_to_random` and `gephi_brokerage` run with its headline numbers; `exports` lists each `gephi_export_web_map` file with the columns it shares.
- **Notes**: for a methods section. Gephi does not record which layout ran with which settings, so without this a figure cannot be explained or reproduced later. `scope` states the limit: work done by hand in the Gephi window is not visible here. When the graph on screen changes (an import, another workspace, a time slice), the record so far moves to `earlier` with `ended_by` saying why, and a new record starts; `earlier` never describes the graph on screen now. Renaming a workspace and saving the project keep the record.

## Import

### gephi_import_file
- **Method**: POST `/import/file`
- **Params**: `{file: str, mode?: "new_workspace"|"append", max_node_size?: float}`
- **Returns**: `{success, node_count, edge_count, import_mode, import_issues?: [{level, message}], merged_rows_note?, merged_rows?: {rows, ties, merged}, direction_note?}`. `merged_rows_note` appears when Gephi merged repeated rows into weighted ties, with the counts in `merged_rows` when the file can be read; `direction_note` on a CSV or TSV edge list that has no Type column, because Gephi reads it as directed by default. Pass both on to the person
- **Notes**: Imports open in their own workspace, so no new project is needed. Auto-detects format by extension. Supports GEXF, GraphML, GML, CSV, DOT, Pajek. By default the file opens in its own workspace, as from Gephi's File > Open, so its time format and id type always fit; an empty workspace still under Gephi's default name is removed, and one holding a graph or one the person named is kept. `mode: "append"` adds the file to the current workspace, and fails when the two disagree on time format or id type; appending a node file attaches its columns to nodes whose ids already exist. An edge CSV with repeated source-target rows is merged on import (weights summed, one row's other values kept); load such rows with `gephi_add_edges` instead. Tell the user about `import_issues` that matter, such as nodes Gephi created because an edge names a node the file does not list.

### gephi_generate_graph
- **Method**: POST `/graph/generate`
- **Params**: `{model: "preferential_attachment"|"random", nodes: int, edges_per_node?: int, wiring_probability?: float, seed?: int}`
- **Returns**: `{success, node_count, edge_count, model, workspace, directed, reproducible, edges_per_node?, seed?, wiring_probability?, note?}`
- **Notes**: Gephi's own generators, in a new workspace named after the model. `preferential_attachment` (Barabasi-Albert, Gephi 0.11.4+, up to 100,000 nodes) grows from a star of `edges_per_node` + 1 nodes, each new node linking to `edges_per_node` (default 2) others in proportion to their degree; a seed is chosen and returned when none is given, so it can be made again. `random` (Erdos-Renyi, up to 20,000 nodes and about 2 million expected edges) links each pair with `wiring_probability` (default 0.05) and cannot be made again. Use it for teaching, for trying a layout or statistic on a known shape, or as a null model the size of a real network; never as data about the person's network. A model's heavy-tailed degrees say nothing about whether a real network is scale-free. Both models make an undirected graph (`directed: false`, plugin 1.6.0+; earlier plugins loaded them as directed). A seed reproduces the structure, not the node ids, which Gephi numbers from a counter.

### gephi_import_gexf
- **Method**: POST `/import/gexf`
- **Params**: `{file: str, mode?: "new_workspace"|"append"}`, as `gephi_import_file`

### gephi_import_graphml
- **Method**: POST `/import/graphml`
- **Params**: `{file: str, mode?: "new_workspace"|"append"}`, as `gephi_import_file`

### gephi_import_csv
- **Method**: POST `/import/csv`
- **Params**: `{file: str, mode?: "new_workspace"|"append"}`, as `gephi_import_file`

## Text Network Analysis

### gephi_text_to_network
- **Method**: builds a word co-occurrence graph from free text client-side, loads it via `/graph/nodes/add` and `/graph/edges/add`
- **Params**: `{text: str | list[str], window_size?: int (4), min_edge_weight?: float (0.0), extra_stopwords?: list[str], pos_filter?: "nouns", min_word_frequency?: int (1), merge_phrases?: bool (false), self_referential_threshold?: float (0.5), exclude_self_referential?: bool (false), context_snippets?: int (0), clear_existing?: bool (false)}`
- **Returns**: `{success, stats: {raw_word_count, kept_word_count, unique_words, words_filtered, edge_count, document_count, lemmatization, pos_filter_applied, phrases_detected, self_referential_candidates}, nodes_result, edges_result}`
- **Notes**: adds to the current workspace unless `clear_existing` is true; build in a new workspace (`gephi_new_workspace`) and rebuild there with `clear_existing: true`. Pass a list of strings, not one concatenated string, whenever the input is naturally many separate documents: the co-occurrence window resets at each list item rather than bridging between unrelated documents. Every node also carries a `document_frequency` attribute. Before trusting the result, check `stats.self_referential_candidates` (each entry: `word`, `document_frequency`, `document_ratio`, `peak_document_count`, plus `context` when `context_snippets > 0`): a word appearing in an unusually large share of documents can dominate the graph without discriminating anything, and raw frequency rank alone does not reliably catch it. See references/text-network-analysis.md for the full craft knowledge on stopword handling, window size, and reading community structure.
