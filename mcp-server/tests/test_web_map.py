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
