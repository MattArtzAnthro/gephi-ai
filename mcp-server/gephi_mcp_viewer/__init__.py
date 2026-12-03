"""Parse Gephi GEXF exports and serve the sigma.js MCP App viewer.

GEXF spec coverage (gephi/gexf): namespace-agnostic, viz position/size/color
(with alpha), node attributes including attribute-level <default> values.
Consciously unsupported for now: per-edge type overrides in mixed graphs,
viz:shape, hierarchical (nested) nodes, and dynamic graphs (spells/timestamps
— a time-aware viewer is a candidate future feature).
"""
import math
import statistics
from importlib import resources

import defusedxml.ElementTree as ET  # noqa: N817 — stdlib-conventional alias


def _local(tag: str) -> str:
    """Strip any XML namespace: '{http://gexf.net/1.3}node' -> 'node'."""
    return tag.rsplit("}", 1)[-1]


def _children(elem, name):
    return [c for c in elem.iter() if _local(c.tag) == name]


def _time(value):
    """Coerce a GEXF time value: float when possible, else the raw string."""
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return value


def _spells(elem):
    """GEXF dynamics: [[start, end], ...] from start/end attrs or <spells>, else None."""
    spells = []
    for c in elem:
        if _local(c.tag) == "spells":
            for sp in c:
                if _local(sp.tag) == "spell":
                    spells.append([_time(sp.get("start")), _time(sp.get("end"))])
    if not spells and (elem.get("start") is not None or elem.get("end") is not None):
        spells.append([_time(elem.get("start")), _time(elem.get("end"))])
    return spells or None


def _norm_col(name) -> str:
    """Normalize a column name for id-or-title matching (case/underscore/space)."""
    return str(name).strip().lower().replace("_", " ").replace("-", " ")


def resolve_column_key(graph: dict, name, *, edges: bool = False):
    """Map a caller-supplied column name (id, title, or a normalized variant) to
    the key actually used in node["attributes"] (edge["attributes"] with `edges`).
    Falls back to the raw name so a genuinely absent column still surfaces as
    'not found' downstream."""
    if name is None:
        return None
    prefix = "edge_" if edges else ""
    ak = graph.get(f"{prefix}attr_key") or {}
    if name in ak:
        return ak[name]
    if _norm_col(name) in (graph.get(f"{prefix}attr_ambiguous") or ()):
        return name
    return ak.get(_norm_col(name)) or name


def ambiguous_columns(graph: dict, name) -> list[str]:
    """The columns a loosely written name could mean, when it could mean more than one."""
    if name is None or name in (graph.get("attr_key") or {}):
        return []
    return list((graph.get("attr_ambiguous") or {}).get(_norm_col(name), []))


def _declared_columns(graph_el, kind: str) -> tuple[dict, dict, dict, dict]:
    """The columns a GEXF graph declares for its nodes or its edges (`kind`): each id's key,
    the defaults, every name a caller may use for a column, and the loose names two share."""
    # Attributes are keyed by TITLE, but callers often pass a column's
    # ID (e.g. Gephi's modularity column is id "modularity_class" / title
    # "Modularity Class"). attr_key maps id, title, and normalized forms of both to
    # the title key actually used in node["attributes"] (or an edge's), so
    # resolve_column_key can accept whichever name the caller has.
    # An exact id or title always wins over a loose match, and a loose form that two columns
    # share matches neither: "interview notes" must never read "interview_notes". Two columns
    # with one title are keyed "title (id)", so their values stay apart.
    declared = [(a.get("id"), a.get("title", a.get("id")), a)
                for attrs_el in _children(graph_el, "attributes")
                if attrs_el.get("class") == kind
                for a in _children(attrs_el, "attribute")]
    title_count: dict[str, int] = {}
    for _aid, title, _a in declared:
        title_count[title] = title_count.get(title, 0) + 1
    titles: dict[str, str] = {}
    defaults: dict[str, str] = {}
    attr_key: dict[str, str] = {}
    loose: dict[str, set[str]] = {}
    for aid, title, a in declared:
        key = title if title_count[title] == 1 else f"{title} ({aid})"
        titles[aid] = key
        for alias in (key, aid) + ((title,) if title_count[title] == 1 else ()):
            if alias:
                attr_key.setdefault(alias, key)
        for alias in (aid, title):
            if alias:
                loose.setdefault(_norm_col(alias), set()).add(key)
        for child in a:
            if _local(child.tag) == "default" and child.text is not None:
                defaults[key] = child.text
    attr_ambiguous = {form: sorted(keys) for form, keys in loose.items() if len(keys) > 1}
    for form, keys in loose.items():
        if len(keys) == 1:
            attr_key.setdefault(form, next(iter(keys)))
    return titles, defaults, attr_key, attr_ambiguous


def parse_gexf(path: str, max_nodes: int = 1500) -> dict:
    """Parse GEXF from a file path or a GEXF document string."""
    if not path.strip():
        raise ValueError("GEXF input is empty: expected a file path or a GEXF document")
    if path.lstrip().startswith("<"):
        root = ET.fromstring(path)
    else:
        root = ET.parse(path).getroot()
    graph_el = _children(root, "graph")[0]
    directed = graph_el.get("defaultedgetype", "undirected") == "directed"

    titles, defaults, attr_key, attr_ambiguous = _declared_columns(graph_el, "node")
    edge_titles, edge_defaults, edge_attr_key, edge_attr_ambiguous = _declared_columns(
        graph_el, "edge")

    nodes = []
    for n in _children(graph_el, "node"):
        node = {
            "key": n.get("id"),
            "label": n.get("label") or n.get("id"),
            # False when the label above is only the id standing in for a missing one.
            "labelled": bool((n.get("label") or "").strip()),
            "x": 0.0, "y": 0.0, "size": 5.0, "color": "#999999",
            "attributes": {},
        }
        for c in n:
            name = _local(c.tag)
            if name == "position":
                node["x"] = float(c.get("x", 0))
                # Both Gephi and sigma v3 render y-up, so GEXF y passes through
                # unchanged (verified against Gephi's own renders).
                node["y"] = float(c.get("y", 0))
            elif name == "color":
                r, g, b = c.get("r", 153), c.get("g", 153), c.get("b", 153)
                a = c.get("a")
                node["color"] = (f'rgba({r},{g},{b},{a})' if a is not None
                                 else f'rgb({r},{g},{b})')
            elif name == "size":
                node["size"] = float(c.get("value", 5))
            elif name == "attvalues":
                for av in c:
                    key = titles.get(av.get("for"), av.get("for"))
                    node["attributes"][key] = av.get("value")
        for title, value in defaults.items():
            node["attributes"].setdefault(title, value)
        node["spells"] = _spells(n)
        nodes.append(node)

    edges = []
    for e in _children(graph_el, "edge"):
        color = None
        values: dict[str, str] = {}
        for c in e:
            if _local(c.tag) == "color":
                color = f'rgb({c.get("r", 153)},{c.get("g", 153)},{c.get("b", 153)})'
            elif _local(c.tag) == "attvalues":
                for av in c:
                    values[edge_titles.get(av.get("for"), av.get("for"))] = av.get("value")
        for title, value in edge_defaults.items():
            values.setdefault(title, value)
        edges.append({
            "source": e.get("source"), "target": e.get("target"),
            "size": float(e.get("weight", 1)), "color": color,
            "spells": _spells(e), "attributes": values,
        })

    node_count_total, edge_count_total = len(nodes), len(edges)
    truncated = len(nodes) > max_nodes
    if truncated:
        degree: dict[str, int] = {}
        for e in edges:
            degree[e["source"]] = degree.get(e["source"], 0) + 1
            degree[e["target"]] = degree.get(e["target"], 0) + 1
        nodes.sort(key=lambda n: degree.get(n["key"], 0), reverse=True)
        nodes = nodes[:max_nodes]
        kept = {n["key"] for n in nodes}
        edges = [e for e in edges if e["source"] in kept and e["target"] in kept]

    times = [t for item in nodes + edges for sp in (item.get("spells") or [])
             for t in sp if isinstance(t, (int, float))]
    return {
        "nodes": nodes, "edges": edges, "directed": directed,
        "node_count_total": node_count_total,
        "edge_count_total": edge_count_total, "truncated": truncated,
        "dynamic": any(item.get("spells") for item in nodes + edges),
        "mode": graph_el.get("mode"),
        "time_min": min(times) if times else None,
        "time_max": max(times) if times else None,
        "attr_key": attr_key,
        "attr_ambiguous": attr_ambiguous,
        "edge_attr_key": edge_attr_key,
        "edge_attr_ambiguous": edge_attr_ambiguous,
    }


def build_app_html() -> str:
    """The static MCP App page (ui://gephi/graph-view).

    Fully self-contained: vendored graphology + sigma.js are inlined so the
    sandboxed iframe needs no network. Graph data arrives at runtime via the
    host's ui/notifications/tool-result message, never baked into the HTML.
    """
    pkg = resources.files("gephi_mcp_viewer")
    template = (pkg / "template.html").read_text(encoding="utf-8")
    graphology_js = (pkg / "assets" / "graphology.umd.min.js").read_text(encoding="utf-8")
    sigma_js = (pkg / "assets" / "sigma.min.js").read_text(encoding="utf-8")
    return (template
            .replace("__GRAPHOLOGY_JS__", graphology_js)
            .replace("__SIGMA_JS__", sigma_js))


def _luminance(color: str) -> float:
    """Approximate relative luminance (0-1) of 'rgb(r,g,b)' or '#rrggbb' strings."""
    try:
        if color.startswith("rgb"):
            r, g, b = (int(v) for v in color[color.index("(") + 1:color.index(")")].split(","))
        elif color.startswith("#") and len(color) >= 7:
            r, g, b = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
        else:
            return 0.5
    except ValueError:
        return 0.5
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255


def _groups_coloured_by(graph: dict, column) -> int | None:
    """How many groups of `column` the node colours follow, or None if they do not follow it.

    They follow it when each value has a single colour of its own; nodes without a value may
    share one more colour (Gephi's default for unassigned nodes).
    """
    if column is None:
        return None
    key = resolve_column_key(graph, column)
    by_value: dict = {}
    for n in graph["nodes"]:
        value = n["attributes"].get(key)
        if value is not None:
            by_value.setdefault(value, set()).add(n["color"])
    if len(by_value) < 2 or any(len(c) > 1 for c in by_value.values()):
        return None
    colours = {next(iter(c)) for c in by_value.values()}
    if len(colours) < len(by_value):
        return None
    if len({n["color"] for n in graph["nodes"]} - colours) > 1:
        return None
    return len(by_value)


def analyze_graph(graph: dict, partition_column: str | None = None,
                  categorical_column: str | None = None) -> dict:
    """Visual-design diagnostics over a parsed graph (see parse_gexf).

    Checks the things that make renders unreadable: invisible node sizes,
    near-white colors on white exports, gradient-instead-of-categorical color
    use, layout extent vs export aspect — and, when partition_column is given,
    whether that grouping is topologically real (within-group edge share vs
    the random baseline, over edges whose two ends both carry a value) or would
    mislead if used for coloring. categorical_column names the column colours
    were set from, when known; colours that follow it, or partition_column, are
    categories, never a gradient.
    """
    nodes, edges = graph["nodes"], graph["edges"]
    warnings = []

    sizes = sorted(n["size"] for n in nodes) or [0.0]
    size_info = {"min": sizes[0], "median": statistics.median(sizes), "max": sizes[-1],
                 "flat": sizes[0] == sizes[-1]}
    if size_info["min"] < 8:
        warnings.append(
            f"smallest node size is {size_info['min']:g}; sizes under 8 render as "
            "invisible specks — re-run gephi_size_by_ranking with min_size >= 10")
    if size_info["flat"] and len(nodes) > 1:
        warnings.append("all nodes are the same size; size by degree (or another "
                        "ranking) to create visual hierarchy")

    colors = {n["color"] for n in nodes}
    near_white = [c for c in colors if _luminance(c) > 0.85]
    color_info = {"distinct": len(colors), "near_white": len(near_white)}
    if near_white:
        warnings.append(
            f"{len(near_white)} node color(s) are near-white and will be invisible "
            "on white exports — use the validated palette (see gephi_color_by_partition)")
    groups = next((g for g in (_groups_coloured_by(graph, c)
                               for c in (categorical_column, partition_column)) if g), None)
    if groups and groups > 8:
        warnings.append(
            f"{groups} groups each have their own colour; past eight, colours cannot be told "
            "apart, so label the groups (gephi_label_clusters) or merge the smallest ones, and "
            "say in the caption that colour alone does not separate them")
    elif not groups and len(colors) > 12:
        warnings.append(
            f"{len(colors)} distinct node colors — this looks like a continuous "
            "gradient; if color should show categories, use a categorical palette "
            "(and never double-encode the variable already shown by size)")
    if size_info["flat"] and len(colors) == 1 and len(nodes) > 1:
        # Uniform size and a single color is what a graph looks like straight
        # after loading: nothing has been laid out or styled yet. Exporting it
        # gives the block of overlapping default nodes, not a map.
        warnings.append(
            "looks untouched: every node is the same size and color, so this "
            "graph has been loaded but not laid out or styled — run a layout, "
            "size by degree, and color by community (or /beautify) before exporting")

    finite = [n for n in nodes
              if math.isfinite(n["x"]) and math.isfinite(n["y"])]
    if len(finite) < len(nodes):
        warnings.append(
            f"{len(nodes) - len(finite)} node(s) have non-finite positions — the "
            "layout exploded numerically; reset with Random Layout (1 iteration) "
            "and rerun the force layout")
    xs = [n["x"] for n in finite] or [0.0]
    ys = [n["y"] for n in finite] or [0.0]
    w, h = max(xs) - min(xs), max(ys) - min(ys)

    # Robust extent: hub-and-spoke graphs push a few nodes far outside the
    # cloud, blowing up the bounding box (and with it, export framing). Frame
    # on the main cloud instead: nodes beyond 5x the 90th-percentile radius
    # from the median center are outliers and excluded from suggested_export.
    outlier_keys: list[str] = []
    core = finite
    if len(finite) >= 20:
        cx = statistics.median(xs)
        cy = statistics.median(ys)
        radii = sorted(math.dist((n["x"], n["y"]), (cx, cy)) for n in finite)
        p90 = radii[int(0.9 * (len(radii) - 1))]
        if p90 > 0:
            threshold = 5 * p90
            outlier_keys = [n["key"] for n in finite
                            if math.dist((n["x"], n["y"]), (cx, cy)) > threshold]
            if outlier_keys:
                core = [n for n in finite if n["key"] not in set(outlier_keys)]
    rxs = [n["x"] for n in core] or [0.0]
    rys = [n["y"] for n in core] or [0.0]
    rw, rh = max(rxs) - min(rxs), max(rys) - min(rys)
    aspect = (rw / rh) if rh else 1.0
    long_side = 2000
    if aspect >= 1:
        sug = {"width": long_side, "height": max(800, int(long_side / max(aspect, 0.1) / 10) * 10)}
    else:
        sug = {"width": max(800, int(long_side * aspect / 10) * 10), "height": long_side}
    extent = {"width": round(w, 1), "height": round(h, 1),
              "aspect": round((w / h) if h else 1.0, 2),
              "outliers": {"count": len(outlier_keys),
                           "nodes": sorted(outlier_keys)[:5]},
              "suggested_export": sug}
    if outlier_keys:
        extent["robust"] = {"width": round(rw, 1), "height": round(rh, 1),
                            "aspect": round(aspect, 2)}
        warnings.append(
            f"{len(outlier_keys)} node(s) sit far outside the main cloud (e.g. "
            f"'{sorted(outlier_keys)[0]}') — suggested_export frames the main "
            "cloud, not the full bounding box; to pull them in, raise gravity "
            "temporarily or check whether those nodes belong in the graph")
    # Node presence: when the biggest node is under ~1% of the extent's long
    # side, exports show specks in whitespace (found live: LinLog with a high
    # scalingRatio exploded a 500-node layout to 17k units against size-60 nodes).
    # Judged on the robust extent so a single runaway node doesn't trip it.
    long_side = max(rw, rh, 1.0)
    if len(nodes) > 1 and sizes[-1] / long_side < 0.01:
        warnings.append(
            f"layout is over-spread: largest node ({sizes[-1]:g}) is under 1% of the "
            f"layout extent ({long_side:g}) — nodes will render as specks; lower "
            "scalingRatio and rerun the layout, or raise node sizes")

    result = {
        "nodes": len(nodes), "edges": len(edges),
        "directed": graph.get("directed", False),
        "sizes": size_info, "colors": color_info, "extent": extent,
        "warnings": warnings,
    }

    if partition_column:
        partition_column = resolve_column_key(graph, partition_column)
        group = {n["key"]: n["attributes"].get(partition_column) for n in nodes}
        counted = [g for g in group.values() if g is not None]
        shares: dict[object, int] = {}
        for g in counted:
            shares[g] = shares.get(g, 0) + 1
        n_total = len(counted) or 1
        baseline = sum((c / n_total) ** 2 for c in shares.values())
        # Only ties between two nodes that both carry a value can show whether the grouping
        # holds; a tie to an unlabelled node is neither within nor between groups.
        judged = [e for e in edges
                  if group.get(e["source"]) is not None and group.get(e["target"]) is not None]
        within = sum(1 for e in judged if group[e["source"]] == group[e["target"]])
        fraction = within / len(judged) if judged else 0.0
        ratio = fraction / baseline if baseline else 0.0
        if not judged:
            verdict = "undetermined"
            warnings.append(
                f"no tie joins two nodes that both have a value in '{partition_column}', so "
                "whether it matches the topology cannot be judged")
        elif len(shares) == 1:
            # One group holds every tie, and chance says the same (a share of 1 against a
            # baseline of 1): the column tells no two nodes apart, so nothing can match.
            verdict = "undetermined"
            warnings.append(
                f"every node with a value in '{partition_column}' has the same one, so there "
                "are no groups to judge against the topology")
        elif ratio >= 3 or (fraction >= 0.6 and ratio >= 1.5):
            # A majority of ties inside groups counts only when it also beats chance: with one
            # large group, chance alone puts most ties inside it.
            verdict = "strong"
        elif ratio >= 1.5:
            verdict = "weak"
        else:
            verdict = "none"
            warnings.append(
                f"'{partition_column}' does not match the topology (within-group edge "
                f"share {fraction:.0%} vs random baseline {baseline:.0%}) — coloring by "
                "it would be misleading; compute real communities with "
                "gephi_compute_modularity instead")
        # Spatial separation of the partition in the CURRENT layout: mean
        # intra-group pair distance over mean random pair distance (1.0 =
        # fully mixed, near 0 = tight distinct clusters). This is the
        # objective form of "did the communities separate" — compare it
        # across parameter changes instead of eyeballing exports.
        from .community_layout import separation_score
        # Measured over the main cloud only: a handful of runaway outliers
        # (reported in extent.outliers) would otherwise swamp the pair
        # distances and make the score meaningless.
        positions = {n["key"]: (n["x"], n["y"]) for n in core}
        separation = separation_score(graph, positions, partition_column)
        result["partition"] = {
            "column": partition_column, "groups": len(shares),
            "within_fraction": round(fraction, 3),
            "random_baseline": round(baseline, 3),
            "ratio_vs_random": round(ratio, 2), "verdict": verdict,
            "edges_left_out": len(edges) - len(judged),
            "separation": separation,
        }

    return result


def pick_cluster_hubs(graph: dict, partition_column: str, prefer: str = "degree") -> dict:
    """Most salient node per partition value: {group_value: node_key}.

    prefer="degree" ranks by degree then rendered size; prefer="size" ranks by
    rendered size then degree (use when captions should sit on the visually
    biggest circle). Lexicographic key breaks remaining ties, so the result is
    deterministic. Nodes without the attribute are ignored.
    """
    partition_column = resolve_column_key(graph, partition_column)
    degree: dict[str, int] = {}
    for e in graph["edges"]:
        degree[e["source"]] = degree.get(e["source"], 0) + 1
        degree[e["target"]] = degree.get(e["target"], 0) + 1
    best: dict = {}
    for n in graph["nodes"]:
        g = n["attributes"].get(partition_column)
        if g is None:
            continue
        d, sz = degree.get(n["key"], 0), n["size"]
        score = (sz, d, n["key"]) if prefer == "size" else (d, sz, n["key"])
        if g not in best or score > best[g][0]:
            best[g] = (score, n["key"])
    return {g: key for g, (_, key) in best.items()}
