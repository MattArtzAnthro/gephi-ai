"""What parse_gexf fills in when a GEXF file leaves something out.

A GEXF file may omit almost everything: the namespace, a node's label, position, colour or
size, one channel of a colour, an edge's weight, the declaration of a column a value is filed
under. parse_gexf has a stated fallback for each, and mutation testing changed every one of
them without a test failing. Each case here leaves one thing out and checks what stands in.
"""

from __future__ import annotations

import pytest

from gephi_mcp_viewer import parse_gexf, resolve_column_key

NS = 'xmlns="http://gexf.net/1.3" xmlns:viz="http://gexf.net/1.3/viz"'


def doc(nodes="", edges="", attributes="", graph_attrs="", ns=NS):
    return (f'<gexf {ns}><graph {graph_attrs}>{attributes}<nodes>{nodes}</nodes>'
            f'<edges>{edges}</edges></graph></gexf>')


def only_node(xml, **kw):
    return parse_gexf(doc(nodes=xml, **kw))["nodes"][0]


def only_edge(xml, **kw):
    return parse_gexf(doc(nodes='<node id="a"/><node id="b"/>', edges=xml, **kw))["edges"][0]


# ── the input itself ──────────────────────────────────────────────────────

@pytest.mark.parametrize("nothing", ["", "   ", "\n\t"])
def test_empty_input_is_refused_in_words_that_say_what_was_expected(nothing):
    with pytest.raises(ValueError) as refused:
        parse_gexf(nothing)
    assert str(refused.value) == "GEXF input is empty: expected a file path or a GEXF document"


def test_a_document_may_start_with_blank_lines():
    parsed = parse_gexf("\n  " + doc(nodes='<node id="a"/>') + "\n")
    assert [n["key"] for n in parsed["nodes"]] == ["a"]


def test_a_document_with_no_namespace_is_read_the_same():
    parsed = parse_gexf(doc(
        ns="", nodes='<node id="a" label="A"><position x="3" y="4"/></node><node id="b"/>',
        edges='<edge source="a" target="b"/>'))
    assert [(n["key"], n["label"], n["x"], n["y"]) for n in parsed["nodes"]] == [
        ("a", "A", 3.0, 4.0), ("b", "b", 0.0, 0.0)]
    assert [(e["source"], e["target"]) for e in parsed["edges"]] == [("a", "b")]


def test_the_graphs_time_mode_is_reported_and_is_none_when_unstated():
    assert parse_gexf(doc(graph_attrs='mode="dynamic"'))["mode"] == "dynamic"
    assert parse_gexf(doc())["mode"] is None


# ── a node with parts missing ─────────────────────────────────────────────

def test_a_bare_node_is_grey_size_five_at_the_origin_and_labelled_with_its_id():
    assert only_node('<node id="n7"/>') == {
        "key": "n7", "label": "n7", "labelled": False, "x": 0.0, "y": 0.0, "size": 5.0,
        "color": "#999999", "attributes": {}, "spells": None}


@pytest.mark.parametrize("position, expected", [
    ('<viz:position x="3.5"/>', (3.5, 0.0)), ('<viz:position y="-2"/>', (0.0, -2.0)),
    ("<viz:position/>", (0.0, 0.0))])
def test_a_position_missing_a_coordinate_takes_zero_for_it(position, expected):
    node = only_node(f'<node id="a">{position}</node>')
    assert (node["x"], node["y"]) == expected


@pytest.mark.parametrize("channels, expected", [
    ('g="2" b="3"', "rgb(153,2,3)"), ('r="1" b="3"', "rgb(1,153,3)"), ('r="1" g="2"', "rgb(1,2,153)"),
    ('g="2" b="3" a="0.5"', "rgba(153,2,3,0.5)")])
def test_a_node_colour_missing_a_channel_takes_mid_grey_for_it(channels, expected):
    assert only_node(f'<node id="a"><viz:color {channels}/></node>')["color"] == expected


def test_a_size_element_with_no_value_is_size_five():
    assert only_node('<node id="a"><viz:size/></node>')["size"] == 5.0


def test_a_node_given_only_an_end_time_still_has_a_spell():
    assert only_node('<node id="a" end="9"/>')["spells"] == [[None, 9.0]]
    assert only_node('<node id="a" start="2"/>')["spells"] == [[2.0, None]]


# ── columns ───────────────────────────────────────────────────────────────

def test_a_value_filed_under_an_undeclared_column_is_kept_under_that_name():
    node = only_node('<node id="a"><attvalues><attvalue for="mystery" value="7"/></attvalues></node>')
    assert node["attributes"] == {"mystery": "7"}
    edge = only_edge('<edge source="a" target="b"><attvalues><attvalue for="kind" value="kin"/>'
                     '</attvalues></edge>')
    assert edge["attributes"] == {"kind": "kin"}


def test_a_column_declared_with_no_title_goes_by_its_id():
    parsed = parse_gexf(doc(
        attributes='<attributes class="node"><attribute id="role" type="string"/></attributes>',
        nodes='<node id="a"><attvalues><attvalue for="role" value="chair"/></attvalues></node>'))
    assert parsed["nodes"][0]["attributes"] == {"role": "chair"}
    assert parsed["attr_key"] == {"role": "role"}
    assert resolve_column_key(parsed, "Role") == "role"


def test_loose_names_are_filed_in_lower_case_with_spaces():
    parsed = parse_gexf(doc(attributes=(
        '<attributes class="node"><attribute id="c1" title="Interview_Notes" type="string"/>'
        '<attribute id="c2" title="interview-notes" type="string"/>'
        '<attribute id="c3" title="Home Town" type="string"/></attributes>')))
    assert parsed["attr_ambiguous"] == {"interview notes": ["Interview_Notes", "interview-notes"]}
    assert parsed["attr_key"]["home town"] == "Home Town"


# ── an edge with parts missing ────────────────────────────────────────────

def test_a_bare_edge_has_weight_one_no_colour_and_no_values():
    assert only_edge('<edge source="a" target="b"/>') == {
        "source": "a", "target": "b", "size": 1.0, "color": None, "spells": None, "attributes": {}}


@pytest.mark.parametrize("channels, expected", [
    ('g="2" b="3"', "rgb(153,2,3)"), ('r="1" b="3"', "rgb(1,153,3)"), ('r="1" g="2"', "rgb(1,2,153)")])
def test_an_edge_colour_missing_a_channel_takes_mid_grey_for_it(channels, expected):
    assert only_edge(f'<edge source="a" target="b"><viz:color {channels}/></edge>')["color"] == expected


# ── too many nodes to show ────────────────────────────────────────────────

def kept(order, ties, max_nodes):
    parsed = parse_gexf(doc(nodes="".join(f'<node id="{k}"/>' for k in order),
                            edges="".join(f'<edge source="{s}" target="{t}"/>' for s, t in ties)),
                        max_nodes=max_nodes)
    assert parsed["truncated"] is True and parsed["node_count_total"] == len(order)
    return [n["key"] for n in parsed["nodes"]]


def test_the_node_kept_is_the_one_with_most_ties_when_it_sends_them():
    # hub sends three ties. rival receives two, and comes first in the file, so it wins any draw.
    ties = [("hub", "t1"), ("hub", "t2"), ("hub", "t3"), ("t1", "rival"), ("t2", "rival")]
    assert kept(["rival", "hub", "t1", "t2", "t3"], ties, 1) == ["hub"]


def test_the_node_kept_is_the_one_with_most_ties_when_it_receives_them():
    # sink receives three ties. src sends two, and comes first in the file.
    ties = [("a", "sink"), ("b", "sink"), ("c", "sink"), ("src", "a"), ("src", "b")]
    assert kept(["src", "sink", "a", "b", "c"], ties, 1) == ["sink"]


def test_a_node_with_no_ties_is_the_first_to_go():
    assert kept(["lonely", "x", "y"], [("x", "y")], 2) == ["x", "y"]


def test_fifteen_hundred_nodes_are_shown_unless_told_otherwise():
    nodes = "".join(f'<node id="n{i}"/>' for i in range(1501))
    parsed = parse_gexf(doc(nodes=nodes))
    assert (len(parsed["nodes"]), parsed["node_count_total"], parsed["truncated"]) == (1500, 1501, True)
    assert parse_gexf(doc(nodes=nodes[:-len('<node id="n1500"/>')]))["truncated"] is False
