"""The visual checks' thresholds, worked by hand.

analyze_graph decides what an agent is warned about before it exports a map: sizes too small
to see, colours that vanish on white, too many groups to tell apart, a layout thrown open by a
few runaway nodes, a grouping the ties do not support. Mutation testing moved every one of
those thresholds, and the outlier rule and the export size with them, without a test failing.
Each case here sits on a threshold or one step either side of it, with the arithmetic shown.
"""

from __future__ import annotations

import math

import pytest

from gephi_mcp_viewer import (
    _groups_coloured_by,
    _luminance,
    analyze_graph,
    parse_gexf,
    pick_cluster_hubs,
)

GREY = "rgb(90,90,90)"


def node(key, x=0.0, y=0.0, size=10.0, color=GREY, **attributes):
    return {"key": key, "label": key, "x": float(x), "y": float(y), "size": float(size),
            "color": color, "attributes": attributes}


def graph(nodes, edges=()):
    return {"nodes": list(nodes), "directed": False,
            "edges": [{"source": s, "target": t} for s, t in edges]}


def spread(count, **kw):
    """`count` nodes at distinct points, so no layout warning fires."""
    return [node(f"n{i}", x=i * 20.0, y=(i % 3) * 20.0, **kw) for i in range(count)]


def warned(result, fragment):
    return [w for w in result["warnings"] if fragment in w]


# ── luminance ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("colour, expected", [
    ("rgb(255,0,0)", 0.2126), ("rgb(0,255,0)", 0.7152), ("rgb(0,0,255)", 0.0722),
    ("rgb(255, 255, 255)", 1.0), ("#ff0000", 0.2126), ("#00FF00", 0.7152), ("#0000ff", 0.0722),
    ("#102030", (0.2126 * 16 + 0.7152 * 32 + 0.0722 * 48) / 255),
    ("#10203040", (0.2126 * 16 + 0.7152 * 32 + 0.0722 * 48) / 255),
])
def test_luminance_weighs_green_most_and_blue_least(colour, expected):
    assert _luminance(colour) == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize("colour", ["", "red", "#fff", "#12345", "1234567", "#g00000", "#00g000",
                                    "#0000g0", "rgb(a,b,c)", "rgb(1,2)", "rgba(255,255,255,0.5)"])
def test_a_colour_that_cannot_be_read_is_taken_for_mid_grey(colour):
    assert _luminance(colour) == 0.5


# ── sizes ─────────────────────────────────────────────────────────────────

def test_sizes_are_summarised_by_their_smallest_middle_and_largest():
    # Four sizes: the median is the mean of the middle two, (12 + 20) / 2.
    out = analyze_graph(graph([node("a", 0, 0, 9), node("b", 50, 0, 30), node("c", 0, 50, 12),
                               node("d", 50, 50, 20)]))
    assert out["sizes"] == {"min": 9.0, "median": 16.0, "max": 30.0, "flat": False}
    assert out["nodes"] == 4 and out["edges"] == 0 and out["directed"] is False


def test_an_empty_graph_has_no_sizes_to_speak_of():
    out = analyze_graph(graph([]))
    assert out["sizes"] == {"min": 0.0, "median": 0.0, "max": 0.0, "flat": True}
    assert out["colors"] == {"distinct": 0, "near_white": 0}


@pytest.mark.parametrize("sizes, flat", [([10, 10, 10], True), ([10, 10, 12], False),
                                        ([10, 12, 12], False), ([10], True)])
def test_sizes_are_flat_only_when_every_node_is_one_size(sizes, flat):
    nodes = [node(f"n{i}", x=i * 30, y=i * 7, size=s, color=f"rgb({i},0,0)") for i, s in enumerate(sizes)]
    out = analyze_graph(graph(nodes))
    assert out["sizes"]["flat"] is flat
    same = ["all nodes are the same size; size by degree (or another ranking) to create visual hierarchy"]
    assert warned(out, "same size") == (same if flat and len(sizes) > 1 else [])


def test_a_node_under_size_eight_is_warned_of_and_one_at_eight_is_not():
    small = analyze_graph(graph([node("a", 0, 0, 7.5), node("b", 40, 40, 12)]))
    assert warned(small, "specks") == [
        "smallest node size is 7.5; sizes under 8 render as invisible specks — re-run "
        "gephi_size_by_ranking with min_size >= 10"]
    assert warned(analyze_graph(graph([node("a", 0, 0, 8), node("b", 40, 40, 12)])), "specks") == []


# ── colours ───────────────────────────────────────────────────────────────

def test_near_white_colours_are_counted_and_warned_of():
    nodes = [node("a", 0, 0, 10, "rgb(250,250,250)"), node("b", 40, 0, 12, "#fefefe"),
             node("c", 0, 40, 14, "rgb(200,200,200)")]
    out = analyze_graph(graph(nodes))
    assert out["colors"] == {"distinct": 3, "near_white": 2}
    assert warned(out, "near-white") == [
        "2 node color(s) are near-white and will be invisible on white exports — use the "
        "validated palette (see gephi_color_by_partition)"]
    assert warned(analyze_graph(graph(nodes[2:] + [node("d", 9, 9, 11)])), "near-white") == []


def grouped(count, extra_colours=0):
    """`count` groups of two nodes, each group its own colour."""
    nodes = []
    for g in range(count):
        for member in range(2):
            nodes.append(node(f"g{g}m{member}", x=g * 30, y=member * 30 + g, size=10 + member,
                              color=f"rgb({g * 10},0,0)", team=f"t{g}"))
    return nodes


def test_more_than_eight_coloured_groups_is_too_many_to_tell_apart():
    eight = analyze_graph(graph(grouped(8)), categorical_column="team")
    assert warned(eight, "cannot be told") == []
    nine = analyze_graph(graph(grouped(9)), categorical_column="team")
    assert warned(nine, "cannot be told") == [
        "9 groups each have their own colour; past eight, colours cannot be told apart, so label "
        "the groups (gephi_label_clusters) or merge the smallest ones, and say in the caption "
        "that colour alone does not separate them"]


def test_colours_that_follow_a_grouping_are_never_called_a_gradient():
    thirteen = graph(grouped(13))
    assert warned(analyze_graph(thirteen, categorical_column="team"), "gradient") == []
    assert warned(analyze_graph(thirteen, partition_column="team"), "gradient") == []
    assert len(warned(analyze_graph(thirteen, partition_column="team"), "cannot be told")) == 1


def test_more_than_twelve_colours_with_no_grouping_reads_as_a_gradient():
    assert warned(analyze_graph(graph(grouped(12))), "gradient") == []
    assert warned(analyze_graph(graph(grouped(13))), "gradient") == [
        "13 distinct node colors — this looks like a continuous gradient; if color should show "
        "categories, use a categorical palette (and never double-encode the variable already "
        "shown by size)"]
    assert warned(analyze_graph(graph(grouped(3))), "gradient") == []


def test_a_graph_of_one_size_and_one_colour_looks_untouched():
    untouched = ("looks untouched: every node is the same size and color, so this graph has been "
                 "loaded but not laid out or styled — run a layout, size by degree, and color by "
                 "community (or /beautify) before exporting")
    two = [node("a", 0, 0), node("b", 50, 50)]
    assert warned(analyze_graph(graph(two)), "untouched") == [untouched]
    assert warned(analyze_graph(graph(two[:1])), "untouched") == []
    two_colours = [node("a", 0, 0), node("b", 50, 50, color="rgb(1,1,1)")]
    assert warned(analyze_graph(graph(two_colours)), "untouched") == []
    two_sizes = [node("a", 0, 0), node("b", 50, 50, size=20)]
    assert warned(analyze_graph(graph(two_sizes)), "untouched") == []


# ── which grouping the colours follow ─────────────────────────────────────

def test_colours_follow_a_column_when_each_value_has_one_colour_of_its_own():
    two = graph([node("a", color="red", team="x"), node("b", color="red", team="x"),
                 node("c", color="blue", team="y")])
    assert _groups_coloured_by(two, "team") == 2
    assert _groups_coloured_by(two, None) is None
    assert _groups_coloured_by(two, "absent") is None
    assert _groups_coloured_by(graph([node("a", color="red", team="x")]), "team") is None, "one group"
    mixed = graph([node("a", color="red", team="x"), node("b", color="pink", team="x"),
                   node("c", color="blue", team="y")])
    assert _groups_coloured_by(mixed, "team") is None, "a group in two colours"
    shared = graph([node("a", color="red", team="x"), node("c", color="red", team="y")])
    assert _groups_coloured_by(shared, "team") is None, "two groups in one colour"
    unassigned = two["nodes"] + [node("u1", color="grey"), node("u2", color="grey")]
    assert _groups_coloured_by(graph(unassigned), "team") == 2, "ungrouped nodes may share one more colour"
    assert _groups_coloured_by(graph(unassigned + [node("u3", color="black")]), "team") is None


# ── positions ─────────────────────────────────────────────────────────────

def test_nodes_with_a_position_that_is_not_a_number_are_counted_and_left_out_of_the_extent():
    nodes = [node("a", -10, 5, 10), node("b", 30, 25, 12), node("c", math.nan, 0, 14),
             node("d", 0, math.inf, 16)]
    out = analyze_graph(graph(nodes))
    assert warned(out, "non-finite") == [
        "2 node(s) have non-finite positions — the layout exploded numerically; reset with "
        "Random Layout (1 iteration) and rerun the force layout"]
    assert (out["extent"]["width"], out["extent"]["height"], out["extent"]["aspect"]) == (40.0, 20.0, 2.0)
    assert warned(analyze_graph(graph(nodes[:2])), "non-finite") == []


@pytest.mark.parametrize("width, height, export", [
    (400, 200, {"width": 2000, "height": 1000}),    # aspect 2
    (300, 200, {"width": 2000, "height": 1330}),    # aspect 1.5: 2000 / 1.5 = 1333, cut to tens
    (900, 100, {"width": 2000, "height": 800}),     # aspect 9: 222, held at the 800 floor
    (200, 200, {"width": 2000, "height": 2000}),    # square
    (200, 400, {"width": 1000, "height": 2000}),    # aspect 0.5
    (200, 300, {"width": 1330, "height": 2000}),    # aspect 2/3
    (100, 900, {"width": 800, "height": 2000}),
    (500, 0, {"width": 2000, "height": 2000}),      # on one line: no aspect to follow
])
def test_the_suggested_export_keeps_the_layouts_shape_two_thousand_pixels_on_its_long_side(
        width, height, export):
    nodes = [node("a", 5, 7, 10), node("b", 5 + width, 7 + height, 12)]
    extent = analyze_graph(graph(nodes))["extent"]
    assert extent["suggested_export"] == export
    assert (extent["width"], extent["height"]) == (float(width), float(height))
    assert extent["aspect"] == (round(width / height, 2) if height else 1.0)
    assert extent["outliers"] == {"count": 0, "nodes": []} and "robust" not in extent


def cloud_with_far_nodes(scale=1.0, drop=None):
    """Twenty nodes about the origin, which is the median on both axes.

    Three at the origin; eight along +x at 1..8; seven along +y at 1.5..7.5; two far up the y
    axis at 40 and 45. Sorted distances: 0, 0, 0, then fifteen from 1 to 8, then 40 and 45. The
    90th-percentile distance is entry int(0.9 * 19) = 17, which is 8, so a node is an outlier
    past 5 * 8 = 40: the one at 45 is, the one at exactly 40 is not.
    """
    nodes = [node(f"origin{i}", 0, 0, 10 + i) for i in range(3)]
    nodes += [node(f"x{k}", k * scale, 0, 20) for k in range(1, 9)]
    nodes += [node(f"y{k}", 0, (k + 0.5) * scale, 20) for k in range(1, 8)]
    nodes += [node("far40", 0, 40 * scale, 20), node("far45", 0, 45 * scale, 20)]
    return [n for n in nodes if n["key"] != drop]


def test_a_node_past_five_times_the_ninetieth_percentile_distance_is_an_outlier():
    out = analyze_graph(graph(cloud_with_far_nodes()))
    extent = out["extent"]
    assert extent["outliers"] == {"count": 1, "nodes": ["far45"]}
    assert (extent["width"], extent["height"], extent["aspect"]) == (8.0, 45.0, 0.18)
    assert extent["robust"] == {"width": 8.0, "height": 40.0, "aspect": 0.2}, "the cloud without it"
    assert extent["suggested_export"] == {"width": 800, "height": 2000}
    assert warned(out, "main cloud") == [
        "1 node(s) sit far outside the main cloud (e.g. 'far45') — suggested_export frames the "
        "main cloud, not the full bounding box; to pull them in, raise gravity temporarily or "
        "check whether those nodes belong in the graph"]


def test_the_outlier_rule_does_not_depend_on_the_layouts_units():
    small = analyze_graph(graph(cloud_with_far_nodes(scale=0.1)))["extent"]
    assert small["outliers"] == {"count": 1, "nodes": ["far45"]}
    assert small["robust"] == {"width": 0.8, "height": 4.0, "aspect": 0.2}


def test_fewer_than_twenty_nodes_are_too_few_to_call_any_an_outlier():
    out = analyze_graph(graph(cloud_with_far_nodes(drop="origin0")))
    assert out["extent"]["outliers"] == {"count": 0, "nodes": []}
    assert "robust" not in out["extent"] and warned(out, "main cloud") == []


def test_at_most_five_outliers_are_named_in_alphabetical_order():
    nodes = [node(f"c{i:02d}", 0, 0, 10 + i % 3) for i in range(30)]
    nodes += [node(f"m{i}", i + 1, 0, 20) for i in range(30)]
    nodes += [node(name, 0, 5000 + i, 20) for i, name in enumerate(["zed", "amy", "kim", "bob", "eve", "dan"])]
    outliers = analyze_graph(graph(nodes))["extent"]["outliers"]
    assert outliers == {"count": 6, "nodes": ["amy", "bob", "dan", "eve", "kim"]}


def test_a_layout_whose_largest_node_is_under_a_hundredth_of_its_extent_is_over_spread():
    def two(size):
        return analyze_graph(graph([node("a", 0, 0, size), node("b", 2000, 0, size - 5)]))

    assert warned(two(19.9), "over-spread") == [
        "layout is over-spread: largest node (19.9) is under 1% of the layout extent (2000) — "
        "nodes will render as specks; lower scalingRatio and rerun the layout, or raise node sizes"]
    assert warned(two(20), "over-spread") == []
    assert warned(analyze_graph(graph([node("a", 0, 0, 0.001)])), "over-spread") == []


def test_over_spread_is_judged_on_the_main_cloud_not_on_a_runaway_node():
    nodes = cloud_with_far_nodes() + []
    for n in nodes:
        if n["key"] == "far45":
            n["y"] = 1_000_000.0
    assert warned(analyze_graph(graph(nodes)), "over-spread") == []


# ── does a grouping match the ties ────────────────────────────────────────

def teams(sizes):
    nodes = []
    for team, size in sizes.items():
        nodes += [node(f"{team}{i}", x=len(nodes) * 20, y=i * 20, size=10 + i, color=f"rgb({len(nodes)},0,0)",
                       team=team) for i in range(size)]
    return nodes


def ties(within, between):
    """`within` ties inside team a, `between` ties from team a to team b."""
    return [("a0", "a1")] * within + [("a0", "b0")] * between


def partition(nodes, edges):
    return analyze_graph(graph(nodes, edges), partition_column="team")


def test_the_grouping_report_gives_the_share_of_ties_inside_groups_against_chance():
    # Three in a, one in b: chance of a tie falling inside a group is (3/4)^2 + (1/4)^2 = 0.625.
    # One tie in three is inside: 0.333, which is 0.53 of chance.
    nodes = teams({"a": 3, "b": 1}) + [node("loner", 900, 900, 30, "rgb(9,9,9)")]
    out = partition(nodes, ties(1, 2) + [("a0", "loner"), ("loner", "b0")])
    assert out["partition"] == {
        "column": "team", "groups": 2, "within_fraction": 0.333, "random_baseline": 0.625,
        "ratio_vs_random": 0.53, "verdict": "none", "edges_left_out": 2, "separation": None}
    assert warned(out, "does not match the topology") == [
        "'team' does not match the topology (within-group edge share 33% vs random baseline 62%) "
        "— coloring by it would be misleading; compute real communities with "
        "gephi_compute_modularity instead"]


EIGHT = {t: 2 for t in "abcdefgh"}   # chance = 8 * (1/8)^2 = 0.125
FOUR = {t: 2 for t in "abcd"}        # chance = 4 * (1/4)^2 = 0.25
TWO = {t: 2 for t in "ab"}           # chance = 2 * (1/2)^2 = 0.5


@pytest.mark.parametrize("sizes, within, between, verdict", [
    ({"a": 3, "b": 1}, 3, 2, "none"),     # 0.6 inside, but 0.96 of chance: chance explains it
    (FOUR, 3, 2, "strong"),               # 0.6 inside, 2.4 times chance
    (TWO, 3, 1, "strong"),                # 0.75 inside, exactly 1.5 times chance
    (TWO, 2, 1, "none"),                  # 0.67 inside, 1.33 times chance
    ({"a": 3, "b": 1}, 5, 4, "none"),     # 0.556 inside, 0.89 of chance
    (EIGHT, 3, 5, "strong"),              # 0.375 inside, exactly 3 times chance
    (EIGHT, 2, 6, "weak"),                # 0.25 inside, twice chance
    (FOUR, 3, 5, "weak"),                 # 0.375 inside, exactly 1.5 times chance
    (FOUR, 2, 6, "none"),                 # 0.25 inside, chance
    (FOUR, 4, 4, "weak"),                 # 0.5 inside, twice chance
])
def test_a_grouping_is_strong_weak_or_none_by_how_far_its_ties_beat_chance(sizes, within, between, verdict):
    out = partition(teams(sizes), ties(within, between))
    assert out["partition"]["verdict"] == verdict
    assert bool(warned(out, "does not match the topology")) is (verdict == "none")


def test_a_grouping_no_tie_can_test_is_undetermined_not_none():
    nodes = teams({"a": 2, "b": 2}) + [node("loner", 900, 900, 30, "rgb(9,9,9)")]
    out = partition(nodes, [("a0", "loner")])
    assert out["partition"]["verdict"] == "undetermined"
    assert out["partition"]["within_fraction"] == 0.0 and out["partition"]["edges_left_out"] == 1
    assert warned(out, "cannot be judged") == [
        "no tie joins two nodes that both have a value in 'team', so whether it matches the "
        "topology cannot be judged"]
    assert warned(out, "does not match the topology") == []


def test_no_grouping_report_without_a_column():
    assert "partition" not in analyze_graph(graph(teams({"a": 2, "b": 2}), ties(1, 1)))


# ── the node a group's caption sits on ────────────────────────────────────

def test_a_groups_hub_is_its_best_connected_node_then_its_largest_then_by_name():
    nodes = [node("a1", size=10, team="a"), node("a2", size=50, team="a"), node("a3", size=10, team="a"),
             node("b1", size=10, team="b"), node("b2", size=30, team="b"), node("b3", size=30, team="b"),
             node("solo", size=5, team="c"), node("unlabelled", size=99)]
    edges = [("a1", "a2"), ("a1", "a3"), ("a1", "b1"),          # a1: three ties, as source
             ("unlabelled", "a2"), ("unlabelled", "b1"), ("unlabelled", "b2"), ("unlabelled", "b3")]
    g = graph(nodes, edges)
    # b1 has two ties (one as a target); b2 and b3 have one each and one size: the later name wins.
    assert pick_cluster_hubs(g, "team") == {"a": "a1", "b": "b1", "c": "solo"}
    assert pick_cluster_hubs(g, "team", prefer="degree") == pick_cluster_hubs(g, "team")
    assert pick_cluster_hubs(g, "team", prefer="size") == {"a": "a2", "b": "b3", "c": "solo"}
    assert pick_cluster_hubs(g, "absent") == {}


def test_a_hub_is_found_by_whichever_name_the_column_goes_by():
    doc = ('<gexf xmlns="http://gexf.net/1.3"><graph><attributes class="node">'
           '<attribute id="modularity_class" title="Modularity Class" type="integer"/></attributes>'
           '<nodes><node id="p"><attvalues><attvalue for="modularity_class" value="0"/></attvalues></node>'
           '<node id="q"><attvalues><attvalue for="modularity_class" value="0"/></attvalues></node></nodes>'
           '<edges><edge source="p" target="q"/><edge source="p" target="p"/></edges></graph></gexf>')
    assert pick_cluster_hubs(parse_gexf(doc), "modularity_class") == {"0": "p"}


# ── cases a second mutation run still let through ─────────────────────────

def test_two_nodes_of_one_size_are_already_told_to_size_by_a_ranking():
    out = analyze_graph(graph([node("a", 0, 0, 10, "rgb(1,1,1)"), node("b", 50, 0, 10, "rgb(2,2,2)")]))
    assert len(warned(out, "all nodes are the same size")) == 1
    assert warned(analyze_graph(graph([node("a")])), "all nodes are the same size") == []


def stretched_cloud():
    """cloud_with_far_nodes with awkward lengths, so every figure has to be rounded.

    The x nodes run to 8 * 1.111 = 8.888, which is now the 90th-percentile distance, so the
    outlier line is 44.44. The far nodes sit at 40.26 (kept) and 45.67 (an outlier).
    """
    nodes = cloud_with_far_nodes()
    for n in nodes:
        n["x"] *= 1.111
        if n["key"] == "far40":
            n["y"] = 40.26
        if n["key"] == "far45":
            n["y"] = 45.67
    return nodes


def test_the_extent_is_given_to_one_decimal_and_its_shape_to_two():
    extent = analyze_graph(graph(stretched_cloud()))["extent"]
    assert extent["outliers"] == {"count": 1, "nodes": ["far45"]}
    # Whole layout: 8.888 wide, 45.67 tall, 8.888 / 45.67 = 0.1946.
    assert (extent["width"], extent["height"], extent["aspect"]) == (8.9, 45.7, 0.19)
    # Main cloud: 8.888 wide, 40.26 tall, 8.888 / 40.26 = 0.2208.
    assert extent["robust"] == {"width": 8.9, "height": 40.3, "aspect": 0.22}
    assert all(isinstance(extent[k], float) for k in ("width", "height"))


def test_a_tall_layout_is_measured_by_its_height_when_judging_over_spread():
    # 10 wide and 5000 tall: a size-20 node is 0.4% of the long side.
    out = analyze_graph(graph([node("a", 0, 0, 20), node("b", 10, 5000, 15)]))
    assert len(warned(out, "over-spread")) == 1 and "layout extent (5000)" in warned(out, "over-spread")[0]


def test_nodes_stacked_on_one_point_are_measured_against_an_extent_of_one():
    # No extent at all counts as 1, so a node of 0.015 is 1.5% of it: not over-spread.
    out = analyze_graph(graph([node("a", 5, 5, 0.015), node("b", 5, 5, 0.012)]))
    assert warned(out, "over-spread") == []


def test_over_spread_goes_by_the_largest_node_not_the_second_smallest():
    def three(sizes):
        return analyze_graph(graph([node(k, x, 0, s) for k, x, s in zip("abc", (0, 500, 1000), sizes, strict=True)]))

    assert warned(three([1, 1, 60]), "over-spread") == [], "60 is 6% of 1000"
    assert "largest node (5)" in warned(three([1, 2, 5]), "over-spread")[0]


def test_the_report_says_whether_the_graph_is_directed_and_assumes_not_when_unsaid():
    nodes = [node("a"), node("b", 50)]
    assert analyze_graph({"nodes": nodes, "edges": [], "directed": True})["directed"] is True
    assert analyze_graph({"nodes": nodes, "edges": [], "directed": False})["directed"] is False
    assert analyze_graph({"nodes": nodes, "edges": []})["directed"] is False


def test_a_column_no_node_has_a_value_in_is_reported_not_divided_by():
    out = analyze_graph(graph(spread(4), [("n0", "n1")]), partition_column="team")
    report = out["partition"]
    assert (report["groups"], report["within_fraction"], report["random_baseline"]) == (0, 0.0, 0)
    assert report["ratio_vs_random"] == 0.0 and report["verdict"] == "undetermined"
    assert report["edges_left_out"] == 1


def test_the_chance_baseline_is_given_to_three_decimals():
    # One in a, two in b: (1/3)^2 + (2/3)^2 = 0.5556.
    report = partition(teams({"a": 1, "b": 2}), [("a0", "b0")])
    assert report["partition"]["random_baseline"] == 0.556


def test_the_grouping_report_says_how_far_apart_the_groups_are_drawn():
    def drawn(gap):
        nodes = [node(f"a{i}", i % 4, i // 4, 10 + i, team="a") for i in range(12)]
        nodes += [node(f"b{i}", gap + i % 4, i // 4, 10 + i, team="b") for i in range(12)]
        return partition(nodes, [("a0", "a1")])["partition"]["separation"]

    apart, mixed = drawn(1000), drawn(0)
    assert apart is not None and apart < 0.05, "two tight groups a thousand units apart"
    assert mixed == pytest.approx(1.0, abs=0.25), "two groups drawn on top of each other"
    assert partition(teams({"a": 3, "b": 3}), [("a0", "a1")])["partition"]["separation"] is None


def test_a_hubs_ties_count_once_each_whichever_end_it_is_on():
    # receiver is named by two ties; sender names one. sender is larger, so it would win a draw.
    nodes = [node("receiver", size=10, team="a"), node("sender", size=50, team="a"),
             node("x"), node("y"), node("z")]
    edges = [("x", "receiver"), ("y", "receiver"), ("sender", "z")]
    assert pick_cluster_hubs(graph(nodes, edges), "team") == {"a": "receiver"}


def test_a_node_with_no_ties_has_degree_zero_when_hubs_are_picked():
    # tied has one tie; alone has none but is larger, so it would win if it were given one.
    nodes = [node("alone", size=50, team="a"), node("tied", size=10, team="a"), node("other")]
    assert pick_cluster_hubs(graph(nodes, [("tied", "other")]), "team") == {"a": "tied"}


def test_a_node_outside_every_group_does_not_end_the_search_for_hubs():
    nodes = [node("ungrouped"), node("a1", team="a"), node("b1", team="b")]
    assert pick_cluster_hubs(graph(nodes), "team") == {"a": "a1", "b": "b1"}
