# Design Document

## Overview

A new tool, `gephi_export_web_map`, writes the current graph as one HTML file. It exports the
graph from Gephi as GEXF exactly as `gephi_export_gexf` does, parses it with the viewer's existing
`parse_gexf`, chooses what may leave the project, and renders a standalone page. The page draws
the graph with the sigma.js and graphology copies already vendored for `gephi_view_graph`,
inlined, so it needs no network.

All the work happens in the server. The Gephi plugin is untouched and nothing in Gephi changes:
the only request that reaches it is the GEXF export to a temporary file, which is the same call
`gephi_view_graph` makes.

Three decisions carry the requirements:
- **What goes in is decided in one place.** A pure function, `web_map.select`, builds the payload
  from the parsed graph and the user's choices, and nothing reaches the page except through it.
  Node ids never go in: every node is keyed by a sequential number, and the label stands in for
  it. Ids are often names or e-mail addresses, and the id is a Gephi column like any other [R3.3].
- **Data goes in as data.** The payload is embedded as JSON in a
  `<script type="application/json">` element with `<`, `>` and `&` escaped, and the page writes
  every string with `textContent`. A label such as `</script><img onerror=…>` stays text.
- **The legend obeys the column choice.** It is the same SVG `gephi_export_legend` draws (the same
  item resolution, now shared), filtered to mappings on included columns or on the edge weight
  [R4.3, R4.5].

## Architecture

```mermaid
flowchart LR
  T[gephi_export_web_map] -->|POST /export/gexf file=tmp| G[(Gephi plugin)]
  T --> P[parse_gexf]
  P --> S[web_map.select]
  L[LEDGER legend items] --> R[shared legend resolution]
  R --> F[filter to included columns]
  S --> H[web_map.render]
  F --> H
  H -->|temp file, then os.replace| O[file.html]
  T -->|record web_map| LEDGER
```

Dependencies: none new. `web_map.py` uses only the standard library and the vendored assets in
`gephi_mcp_viewer/assets/`, so the browser tests can import it from any Python with Playwright.

Scale: the payload is O(nodes + edges). Parsing a 5,000-node, 20,000-edge GEXF and rendering it
takes well under the 10-second budget [R5.4]; sigma draws graphs of that size with WebGL.

## Components and Interfaces

### `mcp-server/web_map.py` (new)

```python
class WebMapError(ValueError): ...          # message is shown to the user as the error

DEFAULT_MAX_NODES = 5000

def select(graph: dict, *, columns: list[str] | None, anonymous: bool) -> dict
    """Payload from a parse_gexf graph. Raises WebMapError for an empty graph, a graph whose
    nodes all share one position, or a column that does not exist."""

def render(payload: dict, *, title: str, caption: str, legend_svg: str | None) -> str
    """The standalone HTML page. Raises WebMapError when the caption is blank."""
```

`select` resolves each requested column with `gephi_mcp_viewer.resolve_column_key`, so a column
can be named by id or title, as it can everywhere else. Unknown columns are refused together,
with the list of node columns that exist.

### `mcp-server/gephi_mcp_viewer/web_map.html` (new)

The page template, with placeholders for the two vendored scripts and the JSON payload. It holds:
- the sigma renderer, with drag to pan and wheel to zoom (sigma's defaults) [R1.4];
- a labelled search box: typing highlights every node whose label contains the text, ignoring
  case, and lists the matches; clearing it restores every node [R2.1, R2.4, R2.5];
- a details panel: a click shows the node's label and the included columns, highlights its
  neighbours and dims the rest; clicking the background closes it [R2.2, R2.3];
- the caption, always visible below the title, and a "showing X of Y nodes and A of B edges"
  line when the map was trimmed [R4.2, R5.3];
- the legend SVG, when there is one [R4.3].

It exposes `window.webMap = {graph, renderer, state}` so the browser tests can find node
positions and read the highlight state without screen scraping.

### `gephi_export_web_map` (tool, in `gephi_mcp.py`)

```python
async def gephi_export_web_map(file: str, caption: str, columns: list[str] | None = None,
                               anonymous: bool = False, title: str = "Network map",
                               max_nodes: int = 5000, allow_trim: bool = False) -> str
```

Steps:
1. Refuse a blank caption before touching Gephi [R4.1].
2. Export GEXF to a temporary file with `_export_gexf_to_file`, the helper
   `gephi_export_gexf(file=…)` uses, so both write the same nodes and edges [R1.7].
3. `parse_gexf(path, max_nodes=max_nodes if allow_trim else 10**9)`; if the graph is over
   `max_nodes` and trimming is not allowed, refuse with both numbers [R5.1, R5.2].
4. `web_map.select`, then the legend items, filtered.
5. `web_map.render`, then write to a temporary file beside the target and `os.replace` it into
   place, so a reader never sees half a file [R1.6].
6. Record `web_map` in the ledger and return
   `{success, file, nodes, edges, columns, anonymous, trimmed, legend, legend_left_out}`, plus
   `label_note` when labels repeat node ids (a CSV import copies the id into the label: it is
   still the label Gephi shows, so it goes in, and the note counts those nodes).

### Shared legend resolution (refactor in `gephi_mcp.py`)

The loop in `gephi_export_legend` that resolves partition colours from the graph moves into
`_resolved_legend_items()`. Both tools call it, so "the entries `gephi_export_legend` would draw"
is true by construction. The web map then keeps an item when its column is included or the
channel is an edge channel on the edge weight.

### Ledger (`session_ledger.py`)

A new `_EXPORTS = ("web_map",)` tuple: `record` keeps these entries, and `_summary` returns them
under `"exports"`, so the session receipt shows what was shared [R6.1].

## Data Models

The payload, owned by `web_map.select`:

| Field | Type | Rule |
|---|---|---|
| `directed` | bool | from the GEXF |
| `nodes[]` | `{k, l, x, y, s, c, a}` | `k` = "0".."n-1" in GEXF order; `l` = label, or "Node k+1" when anonymous; `a` = only the included columns, keyed by their titles |
| `edges[]` | `{s, t, w, c}` | `s`, `t` = node keys; `w` = weight; `c` = colour or null; no other edge field |
| `columns` | list[str] | the included column titles, in the order asked |
| `shown` | `{nodes, edges, total_nodes, total_edges, trimmed}` | counts for the trimming note |

Page data adds `title` and `caption` (strings, written with `textContent`). The legend is markup
from `legend.legend_document` with its XML declaration removed; `legend.py` already escapes every
text value and validates every colour.

## State and Invariants

| State | Written by | Read by | Others who can act | Invariant |
|---|---|---|---|---|
| Temporary GEXF | the tool | `parse_gexf` | none (private temp name) | deleted in `finally`, whatever the outcome |
| Output file | the tool, by `os.replace` | readers, any time | the user, another export to the same path | the file at the path is either the previous file or a complete new one, never a partial write |
| Ledger entry `web_map` | the tool, after the file is in place | `gephi_session_receipt` | `start_new_graph` moves it to `earlier` | an entry exists only for a file that was written, and its `columns` equal the columns in that file |

What must never be true:
- the file contains a value of a node or edge column the user did not include, or a node id
  [R3.3, R3.4, R3.5];
- the file loads anything from the network [R1.2];
- the tool sends a request that changes the graph, layout or styling [R6.2];
- a trimmed map does not say it is trimmed [R5.3].

## Error Handling

| Criterion | Condition | Handled in | User sees |
|---|---|---|---|
| R1.5 | every node at one position (two or more nodes) | `select` | "Every node sits at the same position, so the map would be one dot. Run a layout first (gephi_run_layout)." |
| R1.6 | write or replace fails | tool | "Could not write <file>: <reason>", `success: false`, no ledger entry |
| R3.6 | unknown column | `select` | "No node column named X. Node columns: …" |
| R4.1 | blank caption | tool, before any request | "A shared map needs a caption: what the nodes and ties are, the layout, and what colour and size encode." |
| R4.4 | no recorded mapping | tool | success, `legend: null`, `legend_left_out` explains why |
| R4.5 | mapping on an excluded column | tool | success; `legend_left_out` names the column |
| R5.1 | over `max_nodes`, no `allow_trim` | tool | "The graph has N nodes; the limit is M. Pass allow_trim=true to keep the M highest-degree nodes, or raise max_nodes." |
| — | empty graph | `select` | "The graph is empty." |
| — | GEXF export fails | tool | Gephi's error, passed on |

## Testing Strategy

Unit tests (`tests/test_web_map.py`) run in the gate with a recorded fake Gephi, the same
`Recorder` pattern the edge-sensitivity tests use. It stands in for the plugin's `/export/gexf`
by copying a fixture GEXF to the requested path.

Browser tests (`tests/web_map_browser.py`) open a generated file in headless Chromium through
Playwright, with every request other than the file itself aborted and logged. pytest does not
collect them in the gate, because the project environment has no browser. They are run by hand
like the live tests, with `python3.12 -m pytest tests/web_map_browser.py`, before every
release that touches the page. A gate test imports the module, so it cannot rot unseen.

| Criterion | Layer | What the test checks |
|---|---|---|
| R1.1 | unit | the embedded payload holds every node's x, y, colour, size and label, and every edge |
| R1.2 | unit + browser | unit: the template has no `src`/`href`/`url()`/`@import` pointing off the page; browser: no request leaves the page |
| R1.3 | browser | offline, every exported node is in the drawn graph and the canvas is painted |
| R1.4 | browser | a wheel event changes the camera ratio; a drag changes the camera position |
| R1.5 | unit | a graph with all nodes at (0, 0) is refused with the layout hint |
| R1.6 | unit | a target inside a read-only folder gives an error naming the path and no ledger entry |
| R1.7 | unit | the request sent matches the one `gephi_export_gexf(file=…)` sends, and the payload's nodes and edges match the parsed fixture |
| R2.1 | browser | typing "ali" highlights "Alice" and "Malik" and nothing else |
| R2.2 | browser | clicking a node shows its label and each included column's value |
| R2.3 | browser | after a click, the neighbours are highlighted and the other nodes dimmed |
| R2.4 | unit + browser | unit: the input has an accessible label; browser: the first Tab focuses it |
| R2.5 | browser | clearing the search restores every node's exported colour |
| R3.1 | unit | with columns=["group"], nodes carry exactly that column |
| R3.2 | unit | with no columns, nodes carry no column values |
| R3.3 | unit | sentinel values planted in an excluded node column, an edge column and the node ids appear nowhere in the file |
| R3.4 | unit | edges carry only source, target, weight and colour |
| R3.5 | unit | anonymous: no node id or label from the graph appears in the file; nodes are named by number |
| R3.6 | unit | an unknown column is refused and the message lists the existing columns |
| R3.7 | unit | the result lists exactly the columns written |
| R4.1 | unit | a blank caption is refused before any request reaches Gephi |
| R4.2 | browser | the caption is visible on load |
| R4.3 | unit | with a partition mapping on an included column, the page's legend SVG equals the one `gephi_export_legend` writes |
| R4.4 | unit | with no mapping, no legend is written and the result says why |
| R4.5 | unit | a mapping on an excluded column is left out and named in the result |
| R5.1 | unit | 6 nodes with max_nodes=4 and no allow_trim are refused with both numbers |
| R5.2 | unit | with allow_trim, the 4 highest-degree nodes are kept |
| R5.3 | browser | a trimmed map shows "4 of 6 nodes" on load |
| R5.4 | unit | a 5,000-node, 20,000-edge fixture is written within 10 s |
| R6.1 | unit | the receipt's `exports` entry has the path, columns, anonymity and counts |
| R6.2 | unit | the only requests sent are the GEXF export |
| R6.3 | unit | the existing doc tests find the tool and each parameter in both `tool-reference.md` copies |

### Threats (STRIDE)

| Threat | Control | Evidence |
|---|---|---|
| Information disclosure: a column, an id or a name leaves the project unchosen | `select` is the only path into the payload; ids are never written; anonymous mode | R3.3, R3.5 sentinel tests |
| Tampering: a label containing markup or `</script>` runs in a reader's browser | JSON with `<`, `>` and `&` escaped; `textContent` only | unit test for the escaped `</script>`; browser test that a hostile label sets no global and makes no request |
| Denial of service: a huge graph produces a file no browser can open | node limit with refusal, trimming only when asked | R5.1, R5.2 |
| Repudiation: no record of what was shared | ledger entry | R6.1 |
| Spoofing, elevation of privilege | not applicable: a static file with no network and no credentials | none |

### Proving it in the running app

The browser tests drive the real page. Before the release, one live run makes a map from the
live workflow test's graph in a second Gephi and opens it.
