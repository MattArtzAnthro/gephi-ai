"""gephi_export_web_map: one HTML file someone else can open, holding only what was chosen.

Spec: specs/shareable-map
"""

import json

import pytest

import web_map
from gephi_mcp_viewer import parse_gexf

PRIVATE_ID = "participant-0042"
PRIVATE_NOTE = "SENTINEL-NOTE-91c2"
PRIVATE_EDGE = "SENTINEL-EDGE-55d0"


def gexf(nodes, edges, *, directed=False, node_attrs=("group", "notes"), edge_attrs=("said",)):
    """A GEXF document. nodes: (id, label, x, y, size, (r, g, b), {attr: value});
    edges: (source, target, weight, {attr: value})."""
    nattr = "".join(f'<attribute id="{a}" title="{a}" type="string"/>' for a in node_attrs)
    eattr = "".join(f'<attribute id="{a}" title="{a}" type="string"/>' for a in edge_attrs)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<gexf xmlns="http://gexf.net/1.3" xmlns:viz="http://gexf.net/1.3/viz" version="1.3">',
           f'<graph defaultedgetype="{"directed" if directed else "undirected"}">',
           f'<attributes class="node">{nattr}</attributes>',
           f'<attributes class="edge">{eattr}</attributes><nodes>']
    for nid, label, x, y, size, (r, g, b), attrs in nodes:
        values = "".join(f'<attvalue for="{k}" value="{v}"/>' for k, v in attrs.items())
        out.append(f'<node id="{nid}" label="{label}"><attvalues>{values}</attvalues>'
                   f'<viz:position x="{x}" y="{y}"/><viz:size value="{size}"/>'
                   f'<viz:color r="{r}" g="{g}" b="{b}"/></node>')
    out.append("</nodes><edges>")
    for i, (s, t, w, attrs) in enumerate(edges):
        values = "".join(f'<attvalue for="{k}" value="{v}"/>' for k, v in attrs.items())
        out.append(f'<edge id="e{i}" source="{s}" target="{t}" weight="{w}">'
                   f'<attvalues>{values}</attvalues></edge>')
    out.append("</edges></graph></gexf>")
    return "\n".join(out)


NODES = [
    (PRIVATE_ID, "Alice", 0, 0, 10, (200, 0, 0), {"group": "north", "notes": PRIVATE_NOTE}),
    ("n2", "Malik", 10, 5, 20, (0, 200, 0), {"group": "south", "notes": "x"}),
    ("n3", "Bea", -5, 8, 15, (0, 0, 200), {"group": "south", "notes": "y"}),
]
EDGES = [(PRIVATE_ID, "n2", 2.5, {"said": PRIVATE_EDGE}), ("n2", "n3", 1.0, {"said": "z"})]


@pytest.fixture
def graph():
    return parse_gexf(gexf(NODES, EDGES), max_nodes=10**9)


def test_r1_1_payload_holds_every_node_drawn_as_exported_and_every_edge(graph):
    p = web_map.select(graph, columns=None, anonymous=False)
    by_label = {n["l"]: n for n in p["nodes"]}
    assert set(by_label) == {"Alice", "Malik", "Bea"}
    assert (by_label["Malik"]["x"], by_label["Malik"]["y"]) == (10.0, 5.0)
    assert by_label["Malik"]["s"] == 20.0
    assert by_label["Malik"]["c"] == "rgb(0,200,0)"
    keys = {n["l"]: n["k"] for n in p["nodes"]}
    pairs = {frozenset((e["s"], e["t"])) for e in p["edges"]}
    assert pairs == {frozenset((keys["Alice"], keys["Malik"])),
                     frozenset((keys["Malik"], keys["Bea"]))}
    assert p["shown"] == {"nodes": 3, "edges": 2, "total_nodes": 3, "total_edges": 2,
                          "trimmed": False}


def test_r3_3_unchosen_values_and_ids_never_reach_the_payload(graph):
    p = web_map.select(graph, columns=["group"], anonymous=False)
    text = json.dumps(p)
    assert PRIVATE_NOTE not in text
    assert PRIVATE_EDGE not in text
    assert PRIVATE_ID not in text


def test_r3_1_only_the_chosen_columns_are_carried(graph):
    p = web_map.select(graph, columns=["group"], anonymous=False)
    assert all(set(n["a"]) == {"group"} for n in p["nodes"])
    assert p["columns"] == ["group"]


def test_r3_2_no_columns_chosen_means_no_values(graph):
    p = web_map.select(graph, columns=None, anonymous=False)
    assert all(n["a"] == {} for n in p["nodes"])
    assert p["columns"] == []


def test_r3_4_edges_carry_weight_and_colour_only(graph):
    graph["edges"][0]["label"] = PRIVATE_EDGE
    graph["edges"][0]["attributes"] = {"said": PRIVATE_EDGE}
    p = web_map.select(graph, columns=["group", "notes"], anonymous=False)
    assert all(set(e) == {"s", "t", "w", "c"} for e in p["edges"])
    assert sorted(e["w"] for e in p["edges"]) == [1.0, 2.5]
    assert PRIVATE_EDGE not in json.dumps(p)


def test_r3_5_anonymous_names_nodes_by_number_and_drops_ids_and_labels(graph):
    p = web_map.select(graph, columns=["group"], anonymous=True)
    text = json.dumps(p)
    for real in (PRIVATE_ID, "n2", "n3", "Alice", "Malik", "Bea"):
        assert f'"{real}"' not in text
    assert sorted(n["l"] for n in p["nodes"]) == ["Node 1", "Node 2", "Node 3"]


def test_r3_6_an_unknown_column_is_refused_with_the_columns_that_exist(graph):
    with pytest.raises(web_map.WebMapError) as err:
        web_map.select(graph, columns=["group", "nope", "also_nope"], anonymous=False)
    message = str(err.value)
    assert "nope" in message and "also_nope" in message
    assert "group" in message and "notes" in message


def test_a_column_can_be_named_by_a_variant_of_its_title(graph):
    p = web_map.select(graph, columns=["Group"], anonymous=False)
    assert p["columns"] == ["group"]


def test_r1_5_a_graph_laid_out_at_one_point_is_refused():
    flat = [(n[0], n[1], 0, 0, n[4], n[5], n[6]) for n in NODES]
    graph = parse_gexf(gexf(flat, EDGES), max_nodes=10**9)
    with pytest.raises(web_map.WebMapError, match="gephi_run_layout"):
        web_map.select(graph, columns=None, anonymous=False)


def test_a_single_node_is_not_a_graph_laid_out_at_one_point():
    graph = parse_gexf(gexf(NODES[:1], []), max_nodes=10**9)
    assert len(web_map.select(graph, columns=None, anonymous=False)["nodes"]) == 1


def test_an_empty_graph_is_refused():
    graph = parse_gexf(gexf([], []), max_nodes=10**9)
    with pytest.raises(web_map.WebMapError, match="empty"):
        web_map.select(graph, columns=None, anonymous=False)


def test_a_trimmed_graph_reports_what_it_shows_of_the_whole():
    graph = parse_gexf(gexf(NODES, EDGES), max_nodes=2)
    p = web_map.select(graph, columns=None, anonymous=False)
    assert p["shown"] == {"nodes": 2, "edges": 1, "total_nodes": 3, "total_edges": 2,
                          "trimmed": True}


# ─── The page ────────────────────────────────────────────────────────────────

import re  # noqa: E402
from importlib import resources  # noqa: E402

HOSTILE = '</script><img src=x onerror="window.pwned=1">&amp;<!--'


def page(graph, **kw):
    payload = web_map.select(graph, columns=kw.pop("columns", ["group"]),
                             anonymous=kw.pop("anonymous", False))
    return web_map.render(payload, title=kw.pop("title", "Kin and work"),
                          caption=kw.pop("caption", "Who works with whom; ForceAtlas2."),
                          legend_svg=kw.pop("legend_svg", None))


def embedded(html):
    match = re.search(r'<script type="application/json" id="map-data">(.*?)</script>', html, re.S)
    assert match, "the page carries its data in a JSON script element"
    return json.loads(match.group(1))


def test_r1_2_the_page_loads_nothing_from_the_network(graph):
    template = (resources.files("gephi_mcp_viewer") / "web_map.html").read_text(encoding="utf-8")
    own = re.sub(r"__[A-Z_]+__", "", template)
    assert not re.search(r"""\b(src|href|action|poster)\s*=""", own, re.I)
    assert not re.search(r"url\(|@import|fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon"
                         r"|importScripts|<link|<iframe|<img|<object|<embed", own, re.I)
    html = page(graph)
    assert not re.search(r"<script[^>]*\bsrc=|<link\b|<iframe\b", html, re.I)
    assert "__GRAPHOLOGY_JS__" not in html and "__SIGMA_JS__" not in html
    assert "__MAP_DATA__" not in html


def test_r1_1_the_page_embeds_the_payload_as_given(graph):
    html = page(graph)
    data = embedded(html)
    assert data["nodes"] == web_map.select(graph, columns=["group"], anonymous=False)["nodes"]
    assert (data["title"], data["caption"]) == ("Kin and work", "Who works with whom; ForceAtlas2.")


def test_a_hostile_label_cannot_leave_the_data_element(graph):
    graph["nodes"][0]["label"] = HOSTILE
    html = page(graph, caption=HOSTILE, title=HOSTILE)
    assert "<img" not in html.split('id="map-data">', 1)[1].split("</script>", 1)[0]
    assert html.count("</script>") == page(parse_gexf(gexf(NODES, EDGES), max_nodes=99)
                                           ).count("</script>")
    data = embedded(html)
    assert data["caption"] == HOSTILE
    assert any(n["l"] == HOSTILE for n in data["nodes"])


def test_a_value_that_reads_like_a_placeholder_stays_a_value(graph):
    graph["nodes"][0]["label"] = "__SIGMA_JS__"
    data = embedded(page(graph))
    assert any(n["l"] == "__SIGMA_JS__" for n in data["nodes"])


def test_r2_4_the_search_box_has_an_accessible_label(graph):
    html = page(graph)
    field = re.search(r"<input[^>]*\bid=\"search\"[^>]*>", html)
    assert field, "a search field"
    labelled = re.search(r'<label[^>]*\bfor="search"[^>]*>\s*\S', html) or "aria-label=" in field.group(0)
    assert labelled


@pytest.mark.parametrize("caption", ["", "   ", None])
def test_r4_1_a_blank_caption_is_refused(graph, caption):
    payload = web_map.select(graph, columns=None, anonymous=False)
    with pytest.raises(web_map.WebMapError, match="caption"):
        web_map.render(payload, title="t", caption=caption, legend_svg=None)


def test_the_legend_goes_in_as_given(graph):
    svg = '<svg xmlns="http://www.w3.org/2000/svg"><text>north</text></svg>'
    assert embedded(page(graph, legend_svg=svg))["legend"] == svg


# ─── The record ──────────────────────────────────────────────────────────────

from session_ledger import Ledger  # noqa: E402


def test_r6_1_the_receipt_records_what_was_shared():
    ledger = Ledger()
    ledger.record("web_map", file="/tmp/m.html", columns=["group"], anonymous=True,
                  nodes=3, edges=2)
    assert ledger.receipt()["exports"] == [
        {"operation": "web_map", "file": "/tmp/m.html", "columns": ["group"],
         "anonymous": True, "nodes": 3, "edges": 2}]


def test_an_export_is_kept_with_the_graph_it_showed():
    ledger = Ledger()
    ledger.record("web_map", file="/tmp/m.html", columns=[], anonymous=False, nodes=1, edges=0)
    ledger.start_new_graph("gephi_import_file")
    assert ledger.receipt()["exports"] == []
    assert ledger.receipt()["earlier"][0]["exports"][0]["file"] == "/tmp/m.html"
