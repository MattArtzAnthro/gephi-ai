"""A shareable map: the current graph as one HTML file anyone can open, offline.

`select` decides what leaves the project and is the only way into the page. A node's id never
goes in, because ids are often names or addresses and the id is a Gephi column like any other:
nodes are keyed by number and shown by label, or by "Node n" when the export is anonymous. Of
the node columns, only those the person exporting names go in; of the edges, only their ends,
weight and colour. (A node without a label shows its id, as it does in Gephi.)

`render` writes the page. The data goes in as JSON inside a script element, escaped so no value
can close that element, and the page writes every string with textContent, so a label that
looks like markup stays text. The two vendored libraries are inlined, so the page loads nothing.

Standard library only, so the browser tests can import it from any Python that has Playwright.
"""

from __future__ import annotations

import json
from importlib import resources
from typing import Any

from gephi_mcp_viewer import resolve_column_key

#: The node count past which an export is refused unless trimming is allowed.
DEFAULT_MAX_NODES = 5000


class WebMapError(ValueError):
    """A map that cannot be made as asked; the message says why and what to do."""


def _node_columns(graph: dict[str, Any]) -> list[str]:
    return sorted(set((graph.get("attr_key") or {}).values()))


def _resolve_columns(graph: dict[str, Any], columns: list[str] | None) -> list[str]:
    existing = set(_node_columns(graph))
    resolved, unknown = [], []
    for name in columns or []:
        key = resolve_column_key(graph, name)
        if key in existing:
            if key not in resolved:
                resolved.append(key)
        else:
            unknown.append(str(name))
    if unknown:
        listing = ", ".join(_node_columns(graph)) or "none"
        raise WebMapError(f"No node column named {', '.join(unknown)}. Node columns: {listing}.")
    return resolved


def select(graph: dict[str, Any], *, columns: list[str] | None, anonymous: bool) -> dict[str, Any]:
    """The page's data from a parse_gexf graph, holding only what was chosen."""
    nodes = graph["nodes"]
    if not nodes:
        raise WebMapError("The graph is empty, so there is nothing to map.")
    if len(nodes) > 1 and len({(n["x"], n["y"]) for n in nodes}) == 1:
        raise WebMapError("Every node sits at the same position, so the map would be one dot. "
                          "Run a layout first (gephi_run_layout).")
    included = _resolve_columns(graph, columns)

    keys: dict[str, str] = {}
    out_nodes = []
    for index, node in enumerate(nodes):
        key = str(index)
        keys[node["key"]] = key
        attrs = node.get("attributes") or {}
        # A node with no label of its own would show its id, which never goes in.
        named = node.get("labelled", node["label"] != node["key"])
        out_nodes.append({
            "k": key,
            "l": str(node["label"]) if named and not anonymous else f"Node {index + 1}",
            "x": float(node["x"]), "y": float(node["y"]),
            "s": float(node["size"]), "c": node["color"],
            "a": {col: attrs[col] for col in included if attrs.get(col) is not None},
        })
    out_edges = [{"s": keys[e["source"]], "t": keys[e["target"]],
                  "w": float(e.get("size", 1.0)), "c": e.get("color")}
                 for e in graph["edges"] if e["source"] in keys and e["target"] in keys]
    return {
        "directed": bool(graph.get("directed")),
        "nodes": out_nodes,
        "edges": out_edges,
        "columns": included,
        "shown": {"nodes": len(out_nodes), "edges": len(out_edges),
                  "total_nodes": graph.get("node_count_total", len(out_nodes)),
                  "total_edges": graph.get("edge_count_total", len(out_edges)),
                  "trimmed": bool(graph.get("truncated")),
                  "filtered": bool(graph.get("filtered"))},
    }


def _script_json(data: Any) -> str:
    """JSON that cannot end the script element it sits in, or open a comment or entity."""
    return (json.dumps(data, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def render(payload: dict[str, Any], *, title: str, caption: str, legend_svg: str | None) -> str:
    """The standalone page for a payload from `select`."""
    if not caption or not caption.strip():
        raise WebMapError("A shared map needs a caption: what the nodes and ties are, the "
                          "layout, and what colour and size encode.")
    pkg = resources.files("gephi_mcp_viewer")
    template = (pkg / "web_map.html").read_text(encoding="utf-8")
    graphology_js = (pkg / "assets" / "graphology.umd.min.js").read_text(encoding="utf-8")
    sigma_js = (pkg / "assets" / "sigma.min.js").read_text(encoding="utf-8")
    data = {**payload, "title": title.strip() or "Network map", "caption": caption.strip(),
            "legend": legend_svg}
    # The data goes in last, so a value that happens to read like a placeholder stays a value.
    return (template
            .replace("__GRAPHOLOGY_JS__", graphology_js)
            .replace("__SIGMA_JS__", sigma_js)
            .replace("__MAP_DATA__", _script_json(data)))
