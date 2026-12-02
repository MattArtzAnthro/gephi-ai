"""gephi_export_web_map: one HTML file someone else can open, holding only what was chosen.

Spec: specs/shareable-map
"""

import json
import math
import os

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
        named = "" if label is None else f' label="{label}"'
        out.append(f'<node id="{nid}"{named}><attvalues>{values}</attvalues>'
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
                          "trimmed": False, "filtered": False}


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
                          "trimmed": True, "filtered": False}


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

import session_ledger  # noqa: E402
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


# ─── The tool ────────────────────────────────────────────────────────────────

import random  # noqa: E402
import time  # noqa: E402

import gephi_mcp  # noqa: E402


class FakeGephi:
    """Stands in for the plugin's /export/gexf: a file export copies the fixture to the path,
    an inline export returns it."""

    def __init__(self, document):
        self.document = document
        self.calls = []

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        self.calls.append((method, endpoint, dict(json_data or {})))
        if method == "POST" and endpoint == "/export/gexf":
            if (json_data or {}).get("inline"):
                return {"success": True, "content": self.document}
            with open(json_data["file"], "w", encoding="utf-8") as fh:
                fh.write(self.document)
            return {"success": True, "file": json_data["file"]}
        raise AssertionError(f"unexpected request {method} {endpoint}")


@pytest.fixture
def fake(monkeypatch):
    f = FakeGephi(gexf(NODES, EDGES))
    monkeypatch.setattr(gephi_mcp.gephi, "request", f)
    gephi_mcp.LEDGER.reset()
    return f


async def export(**kw):
    kw.setdefault("caption", "Who works with whom; ForceAtlas2.")
    return json.loads(await gephi_mcp.gephi_export_web_map(**kw))


async def test_r1_7_the_map_holds_what_a_gexf_export_holds(fake, tmp_path):
    out = await export(file=str(tmp_path / "map.html"), columns=["group"])
    assert out["success"] is True, out
    map_call = fake.calls[0]
    fake.calls.clear()
    await gephi_mcp.gephi_export_gexf(file=str(tmp_path / "g.gexf"))
    gexf_call = fake.calls[0]
    assert (map_call[0], map_call[1], set(map_call[2])) == (gexf_call[0], gexf_call[1],
                                                            set(gexf_call[2]))
    data = embedded((tmp_path / "map.html").read_text(encoding="utf-8"))
    parsed = parse_gexf(str(tmp_path / "g.gexf"), max_nodes=10**9)
    assert sorted(n["l"] for n in data["nodes"]) == sorted(n["label"] for n in parsed["nodes"])
    assert len(data["edges"]) == len(parsed["edges"])


async def test_r3_7_the_result_lists_the_columns_written(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"), columns=["Group"])
    assert out["columns"] == ["group"]
    assert (out["nodes"], out["edges"], out["anonymous"]) == (3, 2, False)


async def test_r4_1_a_blank_caption_is_refused_before_gephi_is_asked(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"), caption="  ")
    assert out["success"] is False and "caption" in out["error"]
    assert fake.calls == []
    assert not (tmp_path / "m.html").exists()


async def test_r1_6_a_failed_write_names_the_path_and_records_nothing(fake, tmp_path):
    target = tmp_path / "taken"
    target.mkdir()
    (target / "keep").write_text("x")
    out = await export(file=str(target), columns=None)
    assert out["success"] is False
    assert str(target) in out["error"]
    assert gephi_mcp.LEDGER.receipt()["exports"] == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["taken"], "no temporary file left"


async def test_r6_2_the_only_request_is_the_gexf_export(fake, tmp_path):
    gephi_mcp.LEDGER.record("color_by_partition", column="group")
    await export(file=str(tmp_path / "m.html"), columns=["group"])
    assert {(m, e) for m, e, _ in fake.calls} == {("POST", "/export/gexf")}


async def test_the_temporary_gexf_is_removed(fake, tmp_path):
    await export(file=str(tmp_path / "m.html"))
    temp = fake.calls[0][2]["file"]
    assert not os.path.exists(temp)


async def test_r6_1_a_written_map_is_on_the_receipt(fake, tmp_path):
    path = str(tmp_path / "m.html")
    await export(file=path, columns=["group"], anonymous=True)
    assert gephi_mcp.LEDGER.receipt()["exports"] == [
        {"operation": "web_map", "file": path, "columns": ["group"], "anonymous": True,
         "nodes": 3, "edges": 2, "trimmed": False, "filtered": False}]


async def test_r4_3_the_legend_is_the_one_export_legend_draws(fake, tmp_path):
    gephi_mcp.LEDGER.record("color_by_partition", column="group")
    out = await export(file=str(tmp_path / "m.html"), columns=["group"])
    assert out["legend"] is True and out["legend_left_out"] is None
    await gephi_mcp.gephi_export_legend(file=str(tmp_path / "legend.svg"))
    drawn = (tmp_path / "legend.svg").read_text(encoding="utf-8")
    drawn = drawn.split("?>", 1)[1].strip()
    legend = embedded((tmp_path / "m.html").read_text(encoding="utf-8"))["legend"]
    assert legend.strip() == drawn
    assert "north" in legend and "south" in legend


async def test_r4_4_with_no_mapping_there_is_no_legend_and_the_result_says_why(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"), columns=["group"])
    assert out["legend"] is False
    assert "no colour or size mapping" in out["legend_left_out"]
    assert embedded((tmp_path / "m.html").read_text(encoding="utf-8"))["legend"] is None


async def test_r4_5_a_mapping_on_an_unshared_column_is_left_out_and_named(fake, tmp_path):
    gephi_mcp.LEDGER.record("color_by_partition", column="notes")
    gephi_mcp.LEDGER.record("edge_thickness_by_weight", column="weight")
    out = await export(file=str(tmp_path / "m.html"), columns=["group"])
    html = (tmp_path / "m.html").read_text(encoding="utf-8")
    assert PRIVATE_NOTE not in html
    assert "notes" in out["legend_left_out"]
    legend = embedded(html)["legend"]
    assert legend and "notes" not in legend and "weight" in legend


def ring(n, extra):
    """n nodes on a circle with a ring of edges plus `extra` random chords."""
    rnd = random.Random(7)
    nodes = [(f"v{i}", f"v{i}", round(100 * math.cos(i), 3), round(100 * math.sin(i), 3),
              1 + i % 9, (i % 255, 80, 160), {"group": f"g{i % 7}", "notes": ""})
             for i in range(n)]
    edges = [(f"v{i}", f"v{(i + 1) % n}", 1, {}) for i in range(n)]
    edges += [(f"v{rnd.randrange(n)}", f"v{rnd.randrange(n)}", 1, {}) for _ in range(extra)]
    return nodes, edges


async def test_r5_1_a_graph_over_the_limit_is_refused_with_both_numbers(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"), max_nodes=2)
    assert out["success"] is False
    assert "3 nodes" in out["error"] and "2" in out["error"] and "allow_trim" in out["error"]
    assert not (tmp_path / "m.html").exists()


async def test_r5_2_trimming_when_allowed_keeps_the_highest_degree_nodes(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"), max_nodes=2, allow_trim=True)
    assert out["success"] is True and out["trimmed"] is True
    data = embedded((tmp_path / "m.html").read_text(encoding="utf-8"))
    labels = {n["l"] for n in data["nodes"]}
    assert "Malik" in labels and len(labels) == 2
    assert data["shown"]["total_nodes"] == 3


async def test_r5_4_a_map_of_5000_nodes_and_20000_edges_is_written_within_10_seconds(
        monkeypatch, tmp_path):
    nodes, edges = ring(5000, 15000)
    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(gexf(nodes, edges)))
    start = time.perf_counter()
    out = await export(file=str(tmp_path / "big.html"))
    elapsed = time.perf_counter() - start
    assert out["success"] is True and out["nodes"] == 5000 and out["edges"] == 20000
    assert elapsed < 10, f"took {elapsed:.1f} s"


async def test_a_failed_gexf_export_is_passed_on(monkeypatch, tmp_path):
    async def failing(method, endpoint, params=None, json_data=None, timeout=None):
        return {"success": False, "error": "Gephi is not responding"}
    monkeypatch.setattr(gephi_mcp.gephi, "request", failing)
    out = await export(file=str(tmp_path / "m.html"))
    assert out == {"success": False, "error": "Gephi is not responding"}


async def test_a_refusal_from_select_is_an_error_result(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"), columns=["nope"])
    assert out["success"] is False and "nope" in out["error"]


async def test_a_missing_folder_is_created(fake, tmp_path):
    out = await export(file=str(tmp_path / "a" / "b" / "m.html"))
    assert out["success"] is True and (tmp_path / "a" / "b" / "m.html").exists()


def test_the_browser_tests_import_and_cover_the_page_criteria():
    """They run by hand, so the gate checks they still import and still name each criterion."""
    import web_map_browser as browser

    names = " ".join(n for n in dir(browser) if n.startswith("test_"))
    for criterion in ("r1_2", "r1_3", "r1_4", "r2_1", "r2_2", "r2_3", "r2_4", "r2_5", "r4_2",
                      "r5_3"):
        assert f"test_{criterion}_" in names, criterion
    graph = browser.graph(trimmed=True)
    page = web_map.render(web_map.select(graph, columns=["group"], anonymous=False),
                          title="t", caption="c", legend_svg=None)
    assert embedded(page)["shown"]["trimmed"] is True


@pytest.mark.parametrize("package", ["claude-code", "gephi-network-analysis"])
def test_r6_3_both_tool_references_document_every_parameter(package):
    import inspect
    from pathlib import Path

    reference = (Path(__file__).resolve().parents[2] / "plugins" / package / "skills" / "gephi"
                 / "references" / "tool-reference.md").read_text(encoding="utf-8")
    section = reference.split("### gephi_export_web_map\n", 1)[1].split("\n### ", 1)[0]
    params = next(line for line in section.splitlines() if line.startswith("- **Params**"))
    for name in inspect.signature(gephi_mcp.gephi_export_web_map).parameters:
        assert re.search(rf"\b{name}\??:", params), f"{name} missing from {package}'s Params"


# ─── Boundaries the first mutation run found unguarded ───────────────────────

def hand_graph(nodes, edges, **extra):
    """A graph in parse_gexf's shape, built directly, without the counts parse_gexf adds."""
    return {"nodes": nodes, "edges": edges, "attr_key": {}, **extra}


def hand_node(key, x, y):
    return {"key": key, "label": key.upper(), "x": x, "y": y, "size": 5.0, "color": "rgb(1,2,3)",
            "attributes": {}}


def test_node_keys_are_distinct_numbers_in_export_order(graph):
    p = web_map.select(graph, columns=None, anonymous=False)
    assert [n["k"] for n in p["nodes"]] == ["0", "1", "2"]


def test_the_direction_of_the_graph_is_carried():
    directed = parse_gexf(gexf(NODES, EDGES, directed=True), max_nodes=99)
    assert web_map.select(directed, columns=None, anonymous=False)["directed"] is True
    undirected = parse_gexf(gexf(NODES, EDGES), max_nodes=99)
    assert web_map.select(undirected, columns=None, anonymous=False)["directed"] is False


def test_two_nodes_at_one_point_are_refused_with_the_exact_reason():
    graph = hand_graph([hand_node("a", 3, 3), hand_node("b", 3, 3)], [])
    with pytest.raises(web_map.WebMapError) as err:
        web_map.select(graph, columns=None, anonymous=False)
    assert str(err.value) == ("Every node sits at the same position, so the map would be one dot. "
                              "Run a layout first (gephi_run_layout).")


def test_the_empty_graph_message_is_exact():
    with pytest.raises(web_map.WebMapError) as err:
        web_map.select(hand_graph([], []), columns=None, anonymous=False)
    assert str(err.value) == "The graph is empty, so there is nothing to map."


def test_the_unknown_column_message_lists_names_exactly(graph):
    with pytest.raises(web_map.WebMapError) as err:
        web_map.select(graph, columns=["nope", "also_nope"], anonymous=False)
    assert str(err.value) == ("No node column named nope, also_nope. "
                              "Node columns: group, notes.")


def test_a_graph_without_columns_says_so_when_one_is_asked_for():
    graph = hand_graph([hand_node("a", 0, 0), hand_node("b", 1, 1)], [])
    with pytest.raises(web_map.WebMapError) as err:
        web_map.select(graph, columns=["x"], anonymous=False)
    assert str(err.value).endswith("Node columns: none.")


def test_edge_colour_and_default_weight_and_dangling_edges():
    nodes = [hand_node("a", 0, 0), hand_node("b", 1, 1)]
    edges = [{"source": "a", "target": "b", "color": "rgb(9,8,7)"},
             {"source": "a", "target": "gone", "size": 3.0, "color": None},
             {"source": "gone", "target": "b", "size": 3.0, "color": None}]
    p = web_map.select(hand_graph(nodes, edges), columns=None, anonymous=False)
    assert p["edges"] == [{"s": "0", "t": "1", "w": 1.0, "c": "rgb(9,8,7)"}]


def test_counts_default_to_what_is_shown_when_the_graph_does_not_give_them():
    p = web_map.select(hand_graph([hand_node("a", 0, 0)], []), columns=None, anonymous=False)
    assert p["shown"] == {"nodes": 1, "edges": 0, "total_nodes": 1, "total_edges": 0,
                          "trimmed": False, "filtered": False}


def test_every_character_that_could_end_or_bend_the_script_is_escaped(graph):
    tricky = "a<b>c&d\u2028e\u2029f"
    graph["nodes"][0]["label"] = tricky
    html = page(graph)
    raw = html.split('id="map-data">', 1)[1].split("</script>", 1)[0]
    for ch in ("<", ">", "&", "\u2028", "\u2029"):
        assert ch not in raw, repr(ch)
    assert any(n["l"] == tricky for n in embedded(html)["nodes"])


def test_a_blank_title_falls_back_and_the_caption_message_is_exact(graph):
    payload = web_map.select(graph, columns=None, anonymous=False)
    assert embedded(web_map.render(payload, title="  ", caption="c", legend_svg=None)
                    )["title"] == "Network map"
    with pytest.raises(web_map.WebMapError) as err:
        web_map.render(payload, title="t", caption="", legend_svg=None)
    assert str(err.value) == ("A shared map needs a caption: what the nodes and ties are, the "
                              "layout, and what colour and size encode.")


# ─── Gaps the test audit found ────────────────────────────────────────────────

UNLABELLED_ID = "jane.doe@example.org"
EMPTY_LABEL_ID = "participant-0077"


async def test_r3_3_a_node_without_a_label_never_puts_its_id_in_the_file(monkeypatch, tmp_path):
    nodes = [(UNLABELLED_ID, None, 0, 0, 10, (200, 0, 0), {"group": "north", "notes": "a"}),
             (EMPTY_LABEL_ID, "", 10, 5, 20, (0, 200, 0), {"group": "south", "notes": "b"}),
             ("n3", "Bea", -5, 8, 15, (0, 0, 200), {"group": "south", "notes": "c"})]
    edges = [(UNLABELLED_ID, EMPTY_LABEL_ID, 1, {}), (EMPTY_LABEL_ID, "n3", 1, {})]
    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(gexf(nodes, edges)))
    out = await export(file=str(tmp_path / "m.html"), columns=["group"])
    assert out["success"] is True
    html = (tmp_path / "m.html").read_text(encoding="utf-8")
    assert UNLABELLED_ID not in html and EMPTY_LABEL_ID not in html
    assert [n["l"] for n in embedded(html)["nodes"]] == ["Node 1", "Node 2", "Bea"]


async def test_r3_3_a_legend_never_reads_a_column_that_only_looks_like_the_shared_one(
        monkeypatch, tmp_path):
    attrs = ("secret role", "SecretRole")
    nodes = [("a", "Ann", 0, 0, 10, (200, 0, 0), {"secret role": "SENTINEL-ROLE-1",
                                                  "SecretRole": "lead"}),
             ("b", "Ben", 10, 5, 10, (0, 0, 200), {"secret role": "SENTINEL-ROLE-2",
                                                   "SecretRole": "member"})]
    monkeypatch.setattr(gephi_mcp.gephi, "request",
                        FakeGephi(gexf(nodes, [("a", "b", 1, {})], node_attrs=attrs)))
    gephi_mcp.LEDGER.reset()
    gephi_mcp.LEDGER.record("color_by_partition", column="SecretRole")
    out = await export(file=str(tmp_path / "m.html"), columns=["SecretRole"])
    html = (tmp_path / "m.html").read_text(encoding="utf-8")
    assert out["legend"] is True
    assert "SENTINEL-ROLE" not in html
    legend = embedded(html)["legend"]
    assert "lead" in legend and "member" in legend


class FilteredGephi(FakeGephi):
    """The plugin's reply when a Gephi filter is on: the file holds the visible graph only."""

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        reply = await super().__call__(method, endpoint, params, json_data, timeout)
        return {**reply, "view": "visible", "filter_active": True, "full_node_count": 10,
                "full_edge_count": 14, "visible_node_count": 3, "visible_edge_count": 2}


async def test_r5_3_a_map_of_a_filtered_graph_says_how_much_it_shows(monkeypatch, tmp_path):
    monkeypatch.setattr(gephi_mcp.gephi, "request", FilteredGephi(gexf(NODES, EDGES)))
    gephi_mcp.LEDGER.reset()
    out = await export(file=str(tmp_path / "m.html"))
    assert out["success"] is True and out["filtered"] is True
    assert "filter" in out["filter_warning"] and "10" in out["filter_warning"]
    shown = embedded((tmp_path / "m.html").read_text(encoding="utf-8"))["shown"]
    assert shown == {"nodes": 3, "edges": 2, "total_nodes": 10, "total_edges": 14,
                     "trimmed": False, "filtered": True}
    assert gephi_mcp.LEDGER.receipt()["exports"][0]["filtered"] is True


async def test_an_unfiltered_map_says_nothing_about_a_filter(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"))
    assert out["filtered"] is False and "filter_warning" not in out
    shown = embedded((tmp_path / "m.html").read_text(encoding="utf-8"))["shown"]
    assert shown["filtered"] is False


async def test_r5_2_trimming_keeps_the_hub_even_when_it_comes_last(monkeypatch, tmp_path):
    nodes = [(f"v{i}", f"Leaf {i}", i, i, 5, (0, 0, 200), {"group": "g", "notes": ""})
             for i in range(4)]
    nodes.append(("hub", "Hub", 50, 50, 5, (200, 0, 0), {"group": "g", "notes": ""}))
    edges = [(f"v{i}", "hub", 1, {}) for i in range(4)]
    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(gexf(nodes, edges)))
    out = await export(file=str(tmp_path / "m.html"), max_nodes=1, allow_trim=True)
    assert out["success"] is True
    assert [n["l"] for n in embedded((tmp_path / "m.html").read_text("utf-8"))["nodes"]] == ["Hub"]


async def test_r5_3_a_graph_exactly_at_the_limit_is_not_called_trimmed(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"), max_nodes=3, allow_trim=True)
    assert out["trimmed"] is False
    assert embedded((tmp_path / "m.html").read_text("utf-8"))["shown"]["trimmed"] is False


async def test_a_limit_below_one_node_is_refused(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"), max_nodes=0)
    assert out == {"success": False, "error": "max_nodes must be at least 1."}
    assert fake.calls == []


async def test_the_legend_and_the_map_come_from_one_read_of_gephi(fake, tmp_path):
    gephi_mcp.LEDGER.record("color_by_partition", column="group")
    await export(file=str(tmp_path / "m.html"), columns=["group"])
    assert [c[:2] for c in fake.calls] == [("POST", "/export/gexf")]


async def test_a_trimmed_map_lists_only_the_groups_it_shows(monkeypatch, tmp_path):
    nodes = [("hub", "Hub", 0, 0, 5, (200, 0, 0), {"group": "kept", "notes": ""}),
             ("p", "P", 1, 1, 5, (200, 0, 0), {"group": "kept", "notes": ""}),
             ("q", "Q", 2, 2, 5, (0, 0, 200), {"group": "SENTINEL-GONE", "notes": ""})]
    edges = [("hub", "p", 1, {}), ("hub", "q", 1, {}), ("p", "hub", 1, {})]
    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(gexf(nodes, edges)))
    gephi_mcp.LEDGER.reset()
    gephi_mcp.LEDGER.record("color_by_partition", column="group")
    await export(file=str(tmp_path / "m.html"), columns=["group"], max_nodes=2, allow_trim=True)
    assert "SENTINEL-GONE" not in (tmp_path / "m.html").read_text(encoding="utf-8")


async def test_r6_1_a_relative_path_is_refused_before_gephi_is_asked(fake):
    out = await export(file="maps/m.html")
    assert out["success"] is False and "absolute" in out["error"]
    assert fake.calls == []


async def test_a_home_relative_path_is_expanded_in_the_result_and_the_receipt(
        fake, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    out = await export(file="~/m.html")
    assert out["file"] == str(tmp_path / "m.html") and (tmp_path / "m.html").exists()
    assert gephi_mcp.LEDGER.receipt()["exports"][0]["file"] == str(tmp_path / "m.html")


async def test_r6_1_an_export_stays_on_the_receipt_however_many_graphs_follow(fake, tmp_path):
    path = str(tmp_path / "m.html")
    await export(file=path)
    for i in range(session_ledger.EARLIER_KEPT + 5):
        gephi_mcp.LEDGER.record("statistic", metric=f"m{i}")
        gephi_mcp.LEDGER.start_new_graph("import")
    files = [e["file"] for section in gephi_mcp.LEDGER.receipt()["earlier"]
             for e in section["exports"]]
    assert files == [path]
    assert len(gephi_mcp.LEDGER.receipt()["earlier"]) == session_ledger.EARLIER_KEPT


async def test_non_ascii_labels_arrive_unchanged(monkeypatch, tmp_path):
    nodes = [("a", "Zoë Łukasz 東京", 0, 0, 5, (200, 0, 0), {"group": "g", "notes": ""}),
             ("b", "Bea", 1, 1, 5, (0, 0, 200), {"group": "g", "notes": ""})]
    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(gexf(nodes, [("a", "b", 1, {})])))
    await export(file=str(tmp_path / "m.html"))
    html = (tmp_path / "m.html").read_bytes().decode("utf-8")
    assert embedded(html)["nodes"][0]["l"] == "Zoë Łukasz 東京"


async def test_an_existing_file_is_replaced(fake, tmp_path):
    (tmp_path / "m.html").write_text("old", encoding="utf-8")
    out = await export(file=str(tmp_path / "m.html"))
    assert out["success"] is True
    assert (tmp_path / "m.html").read_text(encoding="utf-8") != "old"


async def test_a_write_that_fails_part_way_leaves_no_temporary_file(fake, tmp_path, monkeypatch):
    real_fdopen = os.fdopen

    class Full:
        def __init__(self, fd, *a, **kw):
            self.fh = real_fdopen(fd, *a, **kw)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.fh.close()

        def write(self, text):
            raise OSError(28, "No space left on device")

    monkeypatch.setattr(gephi_mcp.os, "fdopen", Full)
    out = await export(file=str(tmp_path / "m.html"))
    assert out["success"] is False and "No space left" in out["error"]
    assert list(tmp_path.iterdir()) == []


async def test_r3_5_an_anonymous_file_with_a_legend_holds_no_label_or_id(fake, tmp_path):
    gephi_mcp.LEDGER.record("color_by_partition", column="group")
    out = await export(file=str(tmp_path / "m.html"), columns=["group"], anonymous=True)
    html = (tmp_path / "m.html").read_text(encoding="utf-8")
    assert out["legend"] is True
    for nid, label, *_ in NODES:
        assert f'"{nid}"' not in html and f'"{label}"' not in html
        assert f">{label}<" not in html


async def test_r4_5_a_node_size_mapping_on_a_column_called_weight_is_not_the_edge_weight(
        monkeypatch, tmp_path):
    nodes = [("a", "Ann", 0, 0, 10, (200, 0, 0), {"weight": "SENTINEL-W-1"}),
             ("b", "Ben", 10, 5, 20, (0, 0, 200), {"weight": "SENTINEL-W-2"})]
    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(
        gexf(nodes, [("a", "b", 1, {})], node_attrs=("weight",))))
    gephi_mcp.LEDGER.reset()
    gephi_mcp.LEDGER.record("size_by_ranking", column="weight", min_size=5, max_size=20)
    out = await export(file=str(tmp_path / "m.html"))
    assert out["legend"] is False and "weight" in out["legend_left_out"]


async def test_export_legend_reads_swatches_from_the_named_column_only(monkeypatch, tmp_path):
    attrs = ("secret role", "SecretRole")
    nodes = [("a", "Ann", 0, 0, 10, (200, 0, 0), {"secret role": "SENTINEL-ROLE-1",
                                                  "SecretRole": "lead"}),
             ("b", "Ben", 10, 5, 10, (0, 0, 200), {"secret role": "SENTINEL-ROLE-2",
                                                   "SecretRole": "member"})]
    monkeypatch.setattr(gephi_mcp.gephi, "request",
                        FakeGephi(gexf(nodes, [("a", "b", 1, {})], node_attrs=attrs)))
    gephi_mcp.LEDGER.reset()
    gephi_mcp.LEDGER.record("color_by_partition", column="SecretRole")
    await gephi_mcp.gephi_export_legend(file=str(tmp_path / "legend.svg"))
    drawn = (tmp_path / "legend.svg").read_text(encoding="utf-8")
    assert "SENTINEL-ROLE" not in drawn and "lead" in drawn and "member" in drawn


# ─── Audit: columns that look alike, broken positions and text, colours with alpha ───

LOOKALIKE_RAW = "SENTINEL-RAW-NOTE"


@pytest.mark.parametrize("attrs", [("interview notes", "interview_notes"),
                                   ("interview_notes", "interview notes")])
def test_r3_3_a_column_named_exactly_wins_over_one_that_only_looks_like_it(attrs):
    nodes = [("a", "Ann", 0, 0, 10, (200, 0, 0),
              {"interview notes": "shared-a", "interview_notes": LOOKALIKE_RAW}),
             ("b", "Ben", 10, 5, 10, (0, 0, 200),
              {"interview notes": "shared-b", "interview_notes": LOOKALIKE_RAW})]
    graph = parse_gexf(gexf(nodes, [("a", "b", 1, {})], node_attrs=attrs), max_nodes=10**9)
    text = json.dumps(web_map.select(graph, columns=["interview notes"], anonymous=False))
    assert LOOKALIKE_RAW not in text and "shared-a" in text
    text = json.dumps(web_map.select(graph, columns=["interview_notes"], anonymous=False))
    assert LOOKALIKE_RAW in text and "shared-a" not in text


def test_r3_6_a_name_that_only_loosely_matches_two_columns_is_refused():
    attrs = ("interview notes", "interview_notes")
    graph = parse_gexf(gexf(NODES[:2], [], node_attrs=attrs), max_nodes=10**9)
    with pytest.raises(web_map.WebMapError) as err:
        web_map.select(graph, columns=["Interview Notes"], anonymous=False)
    message = str(err.value)
    assert "more than one" in message
    assert "interview notes" in message and "interview_notes" in message


def test_two_columns_with_one_title_keep_their_own_values():
    doc = ('<gexf xmlns="http://gexf.net/1.3" xmlns:viz="http://gexf.net/1.3/viz"><graph>'
           '<attributes class="node"><attribute id="a1" title="Notes" type="string"/>'
           '<attribute id="a2" title="Notes" type="string"/></attributes><nodes>'
           '<node id="x" label="X"><attvalues><attvalue for="a1" value="kept"/>'
           f'<attvalue for="a2" value="{LOOKALIKE_RAW}"/></attvalues>'
           '<viz:position x="0" y="0"/></node>'
           '<node id="y" label="Y"><viz:position x="1" y="1"/></node></nodes></graph></gexf>')
    graph = parse_gexf(doc, max_nodes=10**9)
    assert len(graph["nodes"][0]["attributes"]) == 2
    text = json.dumps(web_map.select(graph, columns=["a1"], anonymous=False))
    assert "kept" in text and LOOKALIKE_RAW not in text
    with pytest.raises(web_map.WebMapError, match="more than one"):
        web_map.select(graph, columns=["Notes"], anonymous=False)


@pytest.mark.parametrize("bad", ["NaN", "inf", "-inf"])
def test_r1_5_a_position_that_is_not_a_number_is_refused(bad):
    nodes = [("a", "Ann", bad, 0, 10, (200, 0, 0), {}), *NODES[1:]]
    graph = parse_gexf(gexf(nodes, []), max_nodes=10**9)
    with pytest.raises(web_map.WebMapError, match="gephi_run_layout"):
        web_map.select(graph, columns=None, anonymous=False)


def test_r1_5_a_size_that_is_not_a_number_is_refused():
    nodes = [("a", "Ann", 0, 0, "NaN", (200, 0, 0), {}), *NODES[1:]]
    graph = parse_gexf(gexf(nodes, []), max_nodes=10**9)
    with pytest.raises(web_map.WebMapError, match="size"):
        web_map.select(graph, columns=None, anonymous=False)


async def test_a_caption_that_cannot_be_written_is_an_error_and_leaves_no_file(fake, tmp_path):
    out = await export(file=str(tmp_path / "m.html"), caption="Who works with whom \ud800")
    assert out["success"] is False and "caption" in out["error"]
    assert list(tmp_path.iterdir()) == []


async def test_a_gexf_gephi_wrote_badly_is_an_error_result(monkeypatch, tmp_path):
    bad = FakeGephi('<gexf xmlns="http://gexf.net/1.3"><graph><nodes><node id="a"')
    monkeypatch.setattr(gephi_mcp.gephi, "request", bad)
    out = await export(file=str(tmp_path / "m.html"))
    assert out["success"] is False and "GEXF" in out["error"]
    assert not os.path.exists(bad.calls[0][2]["file"])
    assert list(tmp_path.iterdir()) == []


def test_partition_swatches_are_read_from_colours_with_alpha():
    doc = gexf(NODES, EDGES).replace('<viz:color r="200" g="0" b="0"/>',
                                     '<viz:color r="200" g="0" b="0" a="0.5"/>')
    graph = parse_gexf(doc, max_nodes=10**9)
    assert graph["nodes"][0]["color"].startswith("rgba(")
    assert gephi_mcp._partition_colours(graph, "group") == {"north": "#c80000",
                                                            "south": "#00c800"}


async def test_r3_3_a_label_that_is_its_id_goes_in_and_the_result_says_so(monkeypatch, tmp_path):
    nodes = [(PRIVATE_ID, PRIVATE_ID, 0, 0, 10, (200, 0, 0), {}), *NODES[1:]]
    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(gexf(nodes, EDGES)))
    gephi_mcp.LEDGER.reset()
    out = await export(file=str(tmp_path / "m.html"))
    assert out["success"] is True
    assert "1 node" in out["label_note"] and "anonymous=true" in out["label_note"]
    labels = [n["l"] for n in embedded((tmp_path / "m.html").read_text(encoding="utf-8"))["nodes"]]
    assert labels[0] == PRIVATE_ID
    out = await export(file=str(tmp_path / "a.html"), anonymous=True)
    assert "label_note" not in out
    assert PRIVATE_ID not in (tmp_path / "a.html").read_text(encoding="utf-8")


async def test_r3_5_an_anonymous_file_holds_no_trace_of_any_label_or_id(monkeypatch, tmp_path):
    nodes = [(f"SENTINEL-ID-{i}", f"SENTINEL-LABEL-{i}", i, i * i, 10, (200, 0, 0),
              {"group": "north" if i % 2 else "south"}) for i in range(5)]
    edges = [(f"SENTINEL-ID-{i}", f"SENTINEL-ID-{i + 1}", 1, {}) for i in range(4)]
    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(gexf(nodes, edges)))
    gephi_mcp.LEDGER.reset()
    gephi_mcp.LEDGER.record("color_by_partition", column="group")
    out = await export(file=str(tmp_path / "m.html"), columns=["group"], anonymous=True)
    html = (tmp_path / "m.html").read_text(encoding="utf-8")
    assert out["success"] is True and out["legend"] is True
    assert "SENTINEL-ID" not in html and "SENTINEL-LABEL" not in html


async def test_r4_5_an_edge_colour_legend_is_left_out_because_edge_columns_are_not_shared(
        fake, tmp_path):
    """Its groups would name an edge column's values, and the map shares only edges' ends."""
    gephi_mcp.LEDGER.record("color_edges_by_partition", column="said")
    out = await export(file=str(tmp_path / "m.html"), columns=["group"])
    html = (tmp_path / "m.html").read_text(encoding="utf-8")
    assert PRIVATE_EDGE not in html
    assert out["legend"] is False
    assert "said" in out["legend_left_out"] and "edge column" in out["legend_left_out"]
    assert "Add it to `columns`" not in out["legend_left_out"]


async def test_r4_5_an_edge_colour_legend_stays_out_when_a_node_column_shares_its_name(
        monkeypatch, tmp_path):
    nodes = [("a", "Ann", 0, 0, 10, (200, 0, 0), {"group": "north"}),
             ("b", "Ben", 10, 5, 20, (0, 0, 200), {"group": "south"})]
    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(gexf(
        nodes, [("a", "b", 1, {"group": PRIVATE_EDGE})], node_attrs=("group",),
        edge_attrs=("group",))))
    gephi_mcp.LEDGER.reset()
    gephi_mcp.LEDGER.record("color_edges_by_partition", column="group")
    out = await export(file=str(tmp_path / "m.html"), columns=["group"])
    assert PRIVATE_EDGE not in (tmp_path / "m.html").read_text(encoding="utf-8")
    assert "edge column" in out["legend_left_out"]


# ── Gaps mutation testing found ───────────────────────────────────────────

def _bare(nodes):
    """A graph as a caller other than parse_gexf might hand it over: no `labelled` flag."""
    return {"nodes": [{"key": k, "label": lab, "x": float(i), "y": 0.0, "size": 5.0,
                       "color": "rgb(1,2,3)", "attributes": {}} for i, (k, lab) in enumerate(nodes)],
            "edges": [], "attr_key": {}}


def test_without_a_labelled_flag_a_label_that_repeats_the_id_is_not_shown():
    # The id never goes in. Where nothing says whether the label is the node's own, a label
    # equal to the id is taken for the id; any other label is the node's.
    p = web_map.select(_bare([("participant-7", "participant-7"), ("participant-8", "Bea")]),
                       columns=None, anonymous=False)
    assert [n["l"] for n in p["nodes"]] == ["Node 1", "Bea"]
    assert "participant" not in json.dumps(p)
    assert web_map.id_labels(_bare([("a", "a"), ("b", "Bea")])) == 0


def test_the_refusals_say_what_is_wrong_and_which_tool_puts_it_right():
    broken = _bare([("a", "A"), ("b", "B")])
    broken["nodes"][1]["x"] = float("nan")
    with pytest.raises(web_map.WebMapError) as exc:
        web_map.select(broken, columns=None, anonymous=False)
    assert str(exc.value) == ("A node has a position that is not a number, which a broken layout "
                              "leaves behind. Run a layout again (gephi_run_layout).")

    unsized = _bare([("a", "A"), ("b", "B")])
    unsized["nodes"][0]["size"] = float("inf")
    with pytest.raises(web_map.WebMapError) as exc:
        web_map.select(unsized, columns=None, anonymous=False)
    assert str(exc.value) == ("A node has a size that is not a number. Size the nodes again "
                              "(gephi_size_by_ranking).")


def test_a_name_that_fits_two_columns_is_refused_with_both_named():
    nodes = [("a", "A", 0, 0, 5, (1, 2, 3), {"interview notes": "x", "interview_notes": "y"}),
             ("b", "B", 1, 1, 5, (1, 2, 3), {"interview notes": "x", "interview_notes": "y"})]
    two = parse_gexf(gexf(nodes, [], node_attrs=("interview notes", "interview_notes")),
                     max_nodes=10**9)
    with pytest.raises(web_map.WebMapError) as exc:
        web_map.select(two, columns=["Interview-Notes"], anonymous=False)
    assert str(exc.value) == ("Interview-Notes matches more than one node column "
                              "(interview notes, interview_notes); give its exact name.")


@pytest.mark.parametrize("part", ["title", "caption"])
def test_text_that_cannot_be_written_to_a_file_is_refused_by_name(graph, part):
    # A lone surrogate (half of a pair, as a bad paste leaves) cannot be encoded.
    text = {"title": "Map", "caption": "Who works with whom."}
    text[part] = "ab\ud800cd"
    with pytest.raises(web_map.WebMapError) as exc:
        web_map.render(web_map.select(graph, columns=None, anonymous=False), legend_svg=None, **text)
    assert str(exc.value) == (f"The {part} holds a character that cannot be written to a file "
                              "(position 2); remove it and try again.")
