"""What the GEXF reader, the map diagnostics and the structural profile make of awkward input.

Dates in place of numbers on a timeline, column declarations that carry more than a default,
colours written in a form the luminance check does not know, a layout piled on one point, a
grouping that holds only weakly, and an export trimmed so that some ties have lost an end.
"""

from __future__ import annotations

from gephi_mcp_viewer import analyze_graph, parse_gexf
from gephi_mcp_viewer.profile import structural_profile

HEAD = ('<?xml version="1.0" encoding="UTF-8"?>'
        '<gexf xmlns="http://gexf.net/1.3" xmlns:viz="http://gexf.net/1.3/viz" version="1.3">')


def _node(key, x=0.0, y=0.0, colour="#333333", **attributes):
    return {"key": key, "label": "", "x": float(x), "y": float(y), "size": 12.0,
            "color": colour, "attributes": attributes}


def _graph(nodes, pairs=(), directed=False):
    return {"nodes": nodes, "edges": [{"source": s, "target": t} for s, t in pairs],
            "directed": directed}


# ── reading GEXF ──

def test_times_written_as_dates_are_kept_as_written():
    gexf = HEAD + """<graph defaultedgetype="undirected" mode="dynamic" timeformat="date">
      <nodes>
        <node id="a" label="A" start="2020-01-01" end="2021-06-30"/>
        <node id="b" label="B"><spells><note/><spell start="2020-03-01"/></spells></node>
      </nodes><edges/></graph></gexf>"""

    nodes = {n["key"]: n for n in parse_gexf(gexf)["nodes"]}

    assert nodes["a"]["spells"] == [["2020-01-01", "2021-06-30"]]
    assert nodes["b"]["spells"] == [["2020-03-01", None]], "only <spell> elements are spells"


def test_a_column_default_is_its_default_element_and_not_its_list_of_options():
    gexf = HEAD + """<graph defaultedgetype="undirected">
      <attributes class="node">
        <attribute id="role" title="role" type="string">
          <default>member</default><options>member|chair</options>
        </attribute>
        <attribute id="team" title="team" type="string"><options>red|blue</options></attribute>
      </attributes>
      <nodes>
        <node id="a" label="A"/>
        <node id="b" label="B"><attvalues><attvalue for="role" value="chair"/></attvalues></node>
      </nodes><edges/></graph></gexf>"""

    nodes = {n["key"]: n["attributes"] for n in parse_gexf(gexf)["nodes"]}

    assert nodes["a"].get("role") == "member"
    assert nodes["b"].get("role") == "chair"
    assert nodes["a"].get("team") is None, "a column with options and no default has no value"


# ── map diagnostics ──

def test_a_colour_the_check_cannot_read_is_not_reported_as_near_white():
    graph = _graph([_node("a", 0, 0, "red"), _node("b", 5, 5, "rgb(a,b,c)"),
                    _node("c", 9, 1, "#ffffff")], [("a", "b")])

    colours = analyze_graph(graph)["colors"]

    assert colours == {"distinct": 3, "near_white": 1}, "only the white that can be read counts"


def test_colours_follow_a_grouping_only_if_ungrouped_nodes_share_one_colour():
    """Gephi gives ungrouped nodes one default colour. Two further colours among them mean the
    colours came from something other than the grouping, so the gradient warning stands."""
    grouped = [_node(f"g{g}", g, 0, f"#{g + 16:02x}4060", community=g) for g in range(13)]

    def warnings(extra_colours):
        loose = [_node(f"u{i}", i, 5, colour) for i, colour in enumerate(extra_colours)]
        return " ".join(analyze_graph(_graph(grouped + loose), categorical_column="community")["warnings"])

    assert "13 groups each have their own colour" in warnings(["#a0a0a0", "#a0a0a0"])
    mixed = warnings(["#a0a0a0", "#b0b0b0"])
    assert "gradient" in mixed and "groups each have their own colour" not in mixed


def test_a_layout_with_nearly_every_node_on_one_point_names_no_outliers():
    """Outliers are judged against the spread of the main cloud. A cloud with no spread gives no
    scale to judge by, so the one node elsewhere is not called an outlier."""
    nodes = [_node(f"n{i}") for i in range(19)] + [_node("far", 1000, 0)]

    extent = analyze_graph(_graph(nodes))["extent"]

    assert extent["outliers"] == {"count": 0, "nodes": []}
    assert extent["width"] == 1000.0


def test_a_grouping_that_beats_chance_without_dominating_is_weak_and_draws_no_mismatch_warning():
    # four groups of two: chance puts 25% of ties inside a group; here half of them are
    nodes = [_node(f"{g}{i}", i, ord(g), community=g) for g in "abcd" for i in (0, 1)]
    pairs = [("a0", "a1"), ("b0", "b1"), ("a0", "b0"), ("c0", "d0")]

    d = analyze_graph(_graph(nodes, pairs), partition_column="community")

    assert d["partition"]["verdict"] == "weak"
    assert d["partition"]["within_fraction"] == 0.5 and d["partition"]["ratio_vs_random"] == 2.0
    assert not any("does not match" in w for w in d["warnings"])


# ── structural profile ──

def _signals(profile):
    return {s["type"]: s for s in profile["type_signals"]}


def test_two_modes_in_several_pieces_are_signalled_without_set_sizes():
    """Each separate piece can be split either way round, so the two sets have no one size.
    The signal is still raised; the sizes are left out rather than made up."""
    def square(p):
        return [(f"{p}1", f"{p}2"), (f"{p}2", f"{p}3"), (f"{p}3", f"{p}4"), (f"{p}4", f"{p}1")]

    pairs = square("a") + square("b") + square("c")
    nodes = [{"key": k} for k in sorted({k for pair in pairs for k in pair})]

    two_mode = _signals(structural_profile(_graph(nodes, pairs)))["two_mode"]

    assert "set_sizes" not in two_mode["evidence"]
    one_piece = structural_profile(_graph(nodes[:4] + [{"key": f"x{i}"} for i in range(8)],
                                          [("a1", f"x{i}") for i in range(8)]
                                          + [("a2", f"x{i}") for i in range(8)]))
    assert sorted(_signals(one_piece)["two_mode"]["evidence"]["set_sizes"]) == [2, 8]


def test_a_tie_whose_end_was_trimmed_from_the_export_is_not_counted_in_degrees():
    nodes = [{"key": k} for k in "abc"]
    pairs = [("a", "b"), ("b", "c"), ("a", "gone"), ("gone", "c")]

    profile = structural_profile(_graph(nodes, pairs))

    assert profile["degree"]["max"] == 2 and profile["degree"]["min"] == 1
    assert profile["components"]["count"] == 1 and profile["isolates"] == 0


def test_a_directed_graph_whose_only_ties_are_self_loops_has_no_reciprocity():
    profile = structural_profile(_graph([{"key": "a"}, {"key": "b"}], [("a", "a"), ("b", "b")],
                                        directed=True))

    assert "reciprocity" not in profile
    assert _signals(profile)["self_loops"]["evidence"] == {"self_loops": 2}
