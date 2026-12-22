"""edge_sensitivity: does a structural claim survive a change in what counts as a tie?

A claim like "x bridges the two groups" rests on one definition of an edge: every coded tie, at
any weight, of any type. These tests hold the module to the question it exists to answer: rebuild
the graph under each other defensible definition and report where the claim holds and where it
breaks, with the numbers.

The fixture is two triangles joined through one broker, x, by two weak, low-certainty ties of
different types. Every claim about x as a bridge holds on the full graph and should break the
moment the weak or uncertain ties are dropped.
"""

import pytest

from edge_sensitivity import SensitivityError, run


def edge(s, t, w=3.0, kind="work", certainty="high", directed=False, label=None):
    e = {"source": s, "target": t, "weight": w, "directed": directed,
         "attributes": {"kind": kind, "certainty": certainty}}
    if label is not None:
        e["label"] = label
    return e


NODES = [{"id": n, "label": n.upper()} for n in "abcdefx"]
BROKERED = [
    edge("a", "b"), edge("b", "c"), edge("a", "c"),
    edge("d", "e"), edge("e", "f"), edge("d", "f"),
    edge("c", "x", w=1.0, kind="kin", certainty="low"),
    edge("x", "d", w=1.0, kind="work", certainty="low"),
]


def variants_by_name(result):
    return {v["name"]: v for v in result["variants"]}


# ── The question itself ──────────────────────────────────────────────────────

def test_a_broker_on_weak_ties_holds_on_the_full_graph_and_breaks_without_them():
    result = run(NODES, BROKERED, {"kind": "cut_node", "node": "x"},
                 directed=False, drop_weight_below=[2.0])
    by = variants_by_name(result)
    assert by["all ties"]["holds"] is True
    assert by["weight >= 2"]["holds"] is False
    assert by["weight >= 2"]["edges_dropped"] == 2
    assert result["summary"]["holds_on_full_graph"] is True
    assert result["summary"]["holds_in"] == 1
    assert result["summary"]["out_of"] == 2
    assert result["summary"]["breaks_in"] == ["weight >= 2"]


def test_the_sentence_reports_the_count_and_names_where_it_breaks():
    result = run(NODES, BROKERED, {"kind": "cut_node", "node": "x"},
                 directed=False, drop_weight_below=[2.0])
    sentence = result["summary"]["sentence"]
    assert "1 of 2" in sentence
    assert "weight >= 2" in sentence


def test_a_claim_that_survives_every_definition_says_so():
    result = run(NODES, BROKERED, {"kind": "same_group", "a": "a", "b": "b"},
                 directed=False, drop_weight_below=[2.0],
                 uncertain={"column": "certainty", "values": ["low"]})
    # Dropping the low-certainty ties drops exactly the ties below weight 2, so that is one
    # definition, listed once.
    assert result["summary"]["holds_in"] == result["summary"]["out_of"] == 2
    assert result["summary"]["breaks_in"] == []
    assert "every" in result["summary"]["sentence"]


def test_a_claim_false_on_the_full_graph_is_reported_as_such():
    result = run(NODES, BROKERED, {"kind": "cut_node", "node": "a"},
                 directed=False, drop_weight_below=[2.0])
    assert result["summary"]["holds_on_full_graph"] is False
    assert "does not hold on the full graph" in result["summary"]["sentence"]


# ── Claim kinds ──────────────────────────────────────────────────────────────

def test_top_rank_on_betweenness_finds_the_broker_and_reports_its_rank():
    result = run(NODES, BROKERED, {"kind": "top_rank", "metric": "betweenness",
                                   "node": "x", "top": 1},
                 directed=False, drop_weight_below=[2.0])
    full = variants_by_name(result)["all ties"]
    assert full["holds"] is True
    assert full["rank"] == 1
    # x sits on every path between the triangles: 3 x 3 pairs.
    assert full["value"] == pytest.approx(9.0)
    assert variants_by_name(result)["weight >= 2"]["holds"] is False


def test_ties_share_a_rank_rather_than_losing_to_list_order():
    # In a plain square every node has degree 2: each is rank 1, not 1..4 by order.
    nodes = [{"id": n} for n in "pqrs"]
    square = [edge("p", "q"), edge("q", "r"), edge("r", "s"), edge("s", "p")]
    claim = {"kind": "top_rank", "metric": "degree", "node": "s", "top": 1}
    full = variants_by_name(run(nodes, square, claim, directed=False))["all ties"]
    assert full["rank"] == 1
    assert full["tied_with"] == 3
    # Tied with three others, s is not "the" top node, but it is in the top four.
    assert full["holds"] is False
    full4 = variants_by_name(run(nodes, square, {**claim, "top": 4}, directed=False))["all ties"]
    assert full4["holds"] is True


def test_a_requested_definition_is_listed_over_an_automatic_cut_with_the_same_ties():
    result = run(NODES, BROKERED, {"kind": "cut_node", "node": "x"}, directed=False,
                 uncertain={"column": "certainty", "values": ["low"]})
    names = [v["name"] for v in result["variants"]]
    assert "without uncertain ties (certainty in low)" in names
    assert not [n for n in names if n.startswith("weight")]


def test_higher_compares_two_nodes_and_reports_both_values():
    result = run(NODES, BROKERED, {"kind": "higher", "metric": "degree", "a": "c", "b": "x"},
                 directed=False)
    full = variants_by_name(result)["all ties"]
    assert full["holds"] is True
    assert full["values"] == {"c": 3, "x": 2}


def test_weighted_degree_sums_weights():
    result = run(NODES, BROKERED, {"kind": "higher", "metric": "weighted_degree",
                                   "a": "x", "b": "a"}, directed=False)
    full = variants_by_name(result)["all ties"]
    assert full["values"] == {"x": 2.0, "a": 6.0}
    assert full["holds"] is False


def test_connected_holds_across_the_broker_and_breaks_without_weak_ties():
    result = run(NODES, BROKERED, {"kind": "connected", "a": "a", "b": "f"},
                 directed=False, drop_weight_below=[2.0])
    by = variants_by_name(result)
    assert by["all ties"]["holds"] is True
    assert by["weight >= 2"]["holds"] is False


def test_same_group_reports_the_share_of_seeds_that_grouped_the_pair():
    result = run(NODES, BROKERED, {"kind": "same_group", "a": "a", "b": "e", "seeds": 3},
                 directed=False)
    full = variants_by_name(result)["all ties"]
    assert full["holds"] is False
    assert full["together_in"] == "0 of 3 seeds"


def test_directed_betweenness_respects_direction():
    # a -> b <- c: b lies on no directed path, though it sits between them undirected.
    nodes = [{"id": n} for n in "abc"]
    edges = [edge("a", "b", directed=True), edge("c", "b", directed=True)]
    claim = {"kind": "top_rank", "metric": "betweenness", "node": "b", "top": 1}
    directed = variants_by_name(run(nodes, edges, claim, directed=True))["all ties"]
    undirected = variants_by_name(run(nodes, edges, claim, directed=False))["all ties"]
    assert directed["value"] == 0
    assert undirected["value"] == 1


def test_parallel_edges_count_in_degree_like_gephi():
    nodes = [{"id": "a"}, {"id": "b"}]
    edges = [edge("a", "b", kind="work"), edge("a", "b", kind="kin")]
    result = run(nodes, edges, {"kind": "higher", "metric": "degree", "a": "a", "b": "b"},
                 directed=False)
    assert variants_by_name(result)["all ties"]["values"] == {"a": 2, "b": 2}


# ── Building the definitions ─────────────────────────────────────────────────

def test_automatic_weight_cuts_drop_something_and_never_repeat_a_definition():
    result = run(NODES, BROKERED, {"kind": "connected", "a": "a", "b": "f"}, directed=False)
    weight_variants = [v for v in result["variants"] if v["family"] == "weight"]
    assert weight_variants, "weights vary, so at least one weight cut is expected"
    dropped_sets = [v["edges_dropped"] for v in weight_variants]
    assert all(0 < d < len(BROKERED) for d in dropped_sets)
    names = [v["name"] for v in result["variants"]]
    assert len(names) == len(set(names))


def test_uniform_weights_give_no_weight_cut_and_say_why():
    edges = [{**e, "weight": 1.0} for e in BROKERED]
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False)
    assert not [v for v in result["variants"] if v["family"] == "weight"]
    assert any("weight" in n for n in result["notes"])


def test_a_cut_that_drops_every_edge_is_not_a_definition():
    result = run(NODES, BROKERED, {"kind": "connected", "a": "a", "b": "f"},
                 directed=False, drop_weight_below=[100.0])
    assert [v["name"] for v in result["variants"]] == ["all ties"]
    assert any("100" in n for n in result["notes"])


def test_uncertain_ties_by_value_match_case_insensitively_and_keep_unlabelled_edges():
    edges = BROKERED + [{"source": "a", "target": "e", "weight": 3.0, "directed": False,
                         "attributes": {"kind": "work"}}]
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 uncertain={"column": "certainty", "values": ["LOW"]})
    v = variants_by_name(result)["without uncertain ties (certainty in LOW)"]
    assert v["edges_dropped"] == 2
    # a-e carries no certainty value: kept, and counted so nobody mistakes it for checked.
    assert v["edges_without_value"] == 1
    assert v["holds"] is True


def test_uncertain_ties_by_threshold():
    edges = [{**e, "attributes": {**e["attributes"],
                                  "confidence": 0.2 if e["weight"] < 2 else 0.9}}
             for e in BROKERED]
    result = run(NODES, edges, {"kind": "cut_node", "node": "x"}, directed=False,
                 uncertain={"column": "confidence", "below": 0.5})
    v = variants_by_name(result)["without uncertain ties (confidence < 0.5)"]
    assert v["edges_dropped"] == 2
    assert v["holds"] is False


def test_each_edge_type_alone_and_each_one_removed():
    edges = BROKERED + [edge("a", "b", kind="friend")]
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 type_column="kind")
    by = variants_by_name(result)
    assert by["only kind = work"]["holds"] is False
    assert by["only kind = kin"]["holds"] is False
    assert by["without kind = kin"]["holds"] is False
    assert by["without kind = friend"]["holds"] is True
    assert by["without kind = friend"]["edges_dropped"] == 1


def test_two_types_list_each_split_once():
    # With two types, "without kin" keeps exactly the ties "only work" keeps.
    result = run(NODES, BROKERED, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 type_column="kind")
    by = variants_by_name(result)
    assert "only kind = work" in by and "without kind = kin" not in by
    assert any("without kind = kin keeps the same ties as only kind = work" in n
               for n in result["notes"])


def test_edge_type_can_be_read_from_the_edge_label():
    edges = [{**e, "label": e["attributes"]["kind"]} for e in BROKERED]
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 type_column="label")
    assert "only label = kin" in variants_by_name(result)


def test_a_single_edge_type_gives_no_type_variants_and_says_why():
    edges = [{**e, "attributes": {**e["attributes"], "kind": "work"}} for e in BROKERED]
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 type_column="kind")
    assert not [v for v in result["variants"] if v["family"].startswith("type")]
    assert any("one value" in n for n in result["notes"])


def test_types_beyond_the_cap_are_named_not_silently_dropped():
    edges = [edge(f"n{i}", f"n{i + 1}", kind=f"t{i}") for i in range(6)]
    nodes = [{"id": f"n{i}"} for i in range(7)]
    result = run(nodes, edges, {"kind": "connected", "a": "n0", "b": "n6"}, directed=False,
                 type_column="kind", max_types=3)
    only = [v for v in result["variants"] if v["family"] == "type_only"]
    assert len(only) == 3
    assert any("t5" in n or "3 more" in n for n in result["notes"])


def test_nodes_named_only_by_edges_are_still_in_the_graph():
    result = run([{"id": "a"}], [edge("a", "b")], {"kind": "connected", "a": "a", "b": "b"},
                 directed=False)
    assert variants_by_name(result)["all ties"]["holds"] is True


def test_a_node_can_be_named_by_its_label():
    result = run(NODES, BROKERED, {"kind": "cut_node", "node": "X"}, directed=False)
    assert result["claim"]["node"] == "x"


# ── Refusals: every one names what was wrong ────────────────────────────────

@pytest.mark.parametrize("claim, fragment", [
    ({"kind": "cut_node", "node": "nobody"}, "nobody"),
    ({"kind": "orbit", "node": "x"}, "orbit"),
    ({"kind": "top_rank", "metric": "charisma", "node": "x", "top": 1}, "charisma"),
    ({"kind": "top_rank", "metric": "degree", "node": "x", "top": 0}, "top"),
    ({"kind": "higher", "metric": "degree", "a": "x"}, "b"),
])
def test_a_malformed_claim_is_refused_with_its_reason(claim, fragment):
    with pytest.raises(SensitivityError, match=fragment):
        run(NODES, BROKERED, claim, directed=False)


def test_an_uncertainty_column_no_edge_carries_is_refused():
    with pytest.raises(SensitivityError, match="certainity"):
        run(NODES, BROKERED, {"kind": "cut_node", "node": "x"}, directed=False,
            uncertain={"column": "certainity", "values": ["low"]})


def test_an_uncertainty_rule_needs_values_or_a_threshold():
    with pytest.raises(SensitivityError, match="values"):
        run(NODES, BROKERED, {"kind": "cut_node", "node": "x"}, directed=False,
            uncertain={"column": "certainty"})


def test_a_type_column_no_edge_carries_is_refused():
    with pytest.raises(SensitivityError, match="relation"):
        run(NODES, BROKERED, {"kind": "cut_node", "node": "x"}, directed=False,
            type_column="relation")


def test_a_graph_with_no_edges_is_refused():
    with pytest.raises(SensitivityError, match="no edges"):
        run(NODES, [], {"kind": "cut_node", "node": "x"}, directed=False)


def test_betweenness_on_a_graph_past_the_cap_is_refused_before_any_work():
    nodes = [{"id": str(i)} for i in range(30)]
    edges = [edge(str(i), str(i + 1)) for i in range(29)]
    with pytest.raises(SensitivityError, match="betweenness"):
        run(nodes, edges, {"kind": "top_rank", "metric": "betweenness", "node": "0", "top": 1},
            directed=False, betweenness_node_cap=10)


# ── Edge cases named by the coverage report ─────────────────────────────────

def test_a_label_shared_by_two_nodes_is_refused_and_asks_for_the_id():
    nodes = NODES + [{"id": "x2", "label": "X"}]
    with pytest.raises(SensitivityError, match="2 nodes"):
        run(nodes, BROKERED, {"kind": "cut_node", "node": "X"}, directed=False)


@pytest.mark.parametrize("seeds", [0, True, "five"])
def test_seeds_must_be_a_positive_whole_number(seeds):
    with pytest.raises(SensitivityError, match="seeds"):
        run(NODES, BROKERED, {"kind": "same_group", "a": "a", "b": "b", "seeds": seeds},
            directed=False)


def test_an_uncertainty_rule_needs_a_column():
    with pytest.raises(SensitivityError, match="column"):
        run(NODES, BROKERED, {"kind": "cut_node", "node": "x"}, directed=False,
            uncertain={"values": ["low"]})


def test_a_non_numeric_value_under_a_threshold_rule_is_kept_and_counted():
    edges = [{**e, "attributes": {**e["attributes"],
                                  "confidence": "unsure" if e["source"] == "a" else 0.9}}
             for e in BROKERED]
    edges[6]["attributes"]["confidence"] = 0.1
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 uncertain={"column": "confidence", "below": 0.5})
    v = variants_by_name(result)["without uncertain ties (confidence < 0.5)"]
    assert v["edges_dropped"] == 1
    assert v["edges_without_value"] == 2


def test_a_cut_below_every_weight_drops_nothing_and_is_not_used():
    result = run(NODES, BROKERED, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 drop_weight_below=[0.5])
    assert [v["name"] for v in result["variants"]] == ["all ties"]
    assert any("weight >= 0.5 drops no tie" in n for n in result["notes"])


def test_edges_with_no_type_form_their_own_group():
    edges = [dict(e, attributes={k: v for k, v in e["attributes"].items() if k != "kind"})
             if e["source"] == "c" else e for e in BROKERED]
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 type_column="kind")
    assert "only kind = (no value)" in variants_by_name(result)


def test_same_group_finds_the_pair_in_whichever_group_holds_it():
    # The second triangle is listed first in node order, so a's group is not the first found.
    result = run(list(reversed(NODES)), BROKERED,
                 {"kind": "same_group", "a": "f", "b": "e", "seeds": 2}, directed=False)
    assert variants_by_name(result)["all ties"]["together_in"] == "2 of 2 seeds"
    result = run(NODES, BROKERED, {"kind": "same_group", "a": "f", "b": "a", "seeds": 2},
                 directed=False)
    assert variants_by_name(result)["all ties"]["together_in"] == "0 of 2 seeds"


# ── Gaps named by mutation testing ──────────────────────────────────────────

def test_automatic_cuts_drop_the_lightest_ties_then_those_below_the_median():
    nodes = [{"id": n} for n in "pqrst"]
    edges = [edge("p", "q", w=1.0), edge("q", "r", w=2.0), edge("r", "s", w=3.0),
             edge("s", "t", w=4.0)]
    result = run(nodes, edges, {"kind": "connected", "a": "p", "b": "t"}, directed=False)
    assert [v["name"] for v in result["variants"] if v["family"] == "weight"] == [
        "weight >= 2", "weight >= 3"]


def test_a_missing_weight_counts_as_one():
    nodes = [{"id": n} for n in "pqr"]
    edges = [{"source": "p", "target": "q", "directed": False},
             edge("q", "r", w=2.0)]
    result = run(nodes, edges, {"kind": "higher", "metric": "weighted_degree", "a": "q",
                                "b": "p"}, directed=False, drop_weight_below=[1.5])
    by = variants_by_name(result)
    assert by["all ties"]["values"] == {"q": 3.0, "p": 1.0}
    assert by["weight >= 1.5"]["edges_dropped"] == 1


def test_a_value_equal_to_the_threshold_is_kept():
    edges = [{**e, "attributes": {**e["attributes"], "confidence": 0.5}} for e in BROKERED]
    edges[0]["attributes"]["confidence"] = 0.4
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 uncertain={"column": "confidence", "below": 0.5})
    v = variants_by_name(result)["without uncertain ties (confidence < 0.5)"]
    assert v["edges_dropped"] == 1
    assert v["family"] == "uncertain"
    assert v["edges_kept"] == len(BROKERED) - 1


def test_rank_counts_the_nodes_strictly_above():
    # Degrees: c and d 3, everyone else 2, so x ranks 3rd, tied with four others.
    result = run(NODES, BROKERED, {"kind": "top_rank", "metric": "degree", "node": "x",
                                   "top": 3}, directed=False)
    full = variants_by_name(result)["all ties"]
    assert (full["rank"], full["tied_with"], full["holds"]) == (3, 4, False)


def test_top_rank_measures_the_metric_it_names():
    # c ties d for top degree, but x outranks both on betweenness.
    claim = {"kind": "top_rank", "node": "c", "top": 2}
    by_degree = run(NODES, BROKERED, {**claim, "metric": "degree"}, directed=False)
    by_between = run(NODES, BROKERED, {**claim, "metric": "betweenness"}, directed=False)
    assert variants_by_name(by_degree)["all ties"]["holds"] is True
    assert variants_by_name(by_between)["all ties"]["holds"] is False


def test_higher_on_betweenness():
    result = run(NODES, BROKERED, {"kind": "higher", "metric": "betweenness", "a": "x",
                                   "b": "c"}, directed=False)
    assert variants_by_name(result)["all ties"]["values"] == {"x": 9.0, "c": 8.0}


def test_equal_values_are_not_higher():
    result = run(NODES, BROKERED, {"kind": "higher", "metric": "degree", "a": "a", "b": "b"},
                 directed=False)
    assert variants_by_name(result)["all ties"]["holds"] is False


def test_connected_ignores_direction():
    nodes = [{"id": n} for n in "abc"]
    edges = [edge("a", "b", directed=True), edge("c", "b", directed=True)]
    result = run(nodes, edges, {"kind": "connected", "a": "a", "b": "c"}, directed=True)
    assert variants_by_name(result)["all ties"]["holds"] is True


def test_a_cut_node_reports_its_degree():
    result = run(NODES, BROKERED, {"kind": "cut_node", "node": "x"}, directed=False)
    assert variants_by_name(result)["all ties"]["degree"] == 2


def test_an_isolated_node_is_in_the_graph():
    nodes = NODES + [{"id": "z"}]
    result = run(nodes, BROKERED, {"kind": "connected", "a": "a", "b": "z"}, directed=False)
    assert variants_by_name(result)["all ties"]["holds"] is False
    assert result["graph"]["nodes"] == 8


def test_parallel_ties_add_their_weights():
    from edge_sensitivity import _Graphs
    edges = [edge("a", "b", w=2.0), edge("a", "b", w=3.0), edge("b", "c", w=1.0)]
    simple = _Graphs(["a", "b", "c"], edges, frozenset(range(3)), directed=False).simple
    assert simple["a"]["b"]["weight"] == 5.0
    assert simple["b"]["c"]["weight"] == 1.0


def test_groups_follow_the_weights():
    # Two light triangles joined by one heavy tie: weighted, c and d belong together;
    # counted without weights they would sit in separate triangles.
    edges = [edge(u, v, w=1.0) for u, v in
             [("a", "b"), ("b", "c"), ("a", "c"), ("d", "e"), ("e", "f"), ("d", "f")]]
    edges.append(edge("c", "d", w=100.0))
    result = run(NODES[:6], edges, {"kind": "same_group", "a": "c", "b": "d", "seeds": 3},
                 directed=False)
    assert variants_by_name(result)["all ties"]["together_in"] == "3 of 3 seeds"


@pytest.mark.parametrize("top", [True, "five", 1.5])
def test_top_must_be_a_whole_number(top):
    with pytest.raises(SensitivityError, match="top"):
        run(NODES, BROKERED, {"kind": "top_rank", "metric": "degree", "node": "x", "top": top},
            directed=False)


def test_one_seed_is_allowed():
    result = run(NODES, BROKERED, {"kind": "same_group", "a": "a", "b": "b", "seeds": 1},
                 directed=False)
    assert variants_by_name(result)["all ties"]["together_in"] == "1 of 1 seeds"


def test_two_weights_give_a_cut_at_the_heavier():
    nodes = [{"id": n} for n in "pqr"]
    edges = [edge("p", "q", w=1.0), edge("q", "r", w=2.0)]
    result = run(nodes, edges, {"kind": "connected", "a": "p", "b": "r"}, directed=False)
    assert [v["name"] for v in result["variants"]] == ["all ties", "weight >= 2"]


def test_automatic_cuts_count_a_missing_weight_as_one():
    nodes = [{"id": n} for n in "pqrs"]
    edges = [{"source": "p", "target": "q", "directed": False}, edge("q", "r", w=1.0),
             edge("r", "s", w=3.0)]
    result = run(nodes, edges, {"kind": "connected", "a": "p", "b": "s"}, directed=False)
    assert [v["name"] for v in result["variants"] if v["family"] == "weight"] == ["weight >= 3"]


def test_a_type_column_reads_the_label_only_when_asked_to():
    edges = [{**e, "label": "tie"} for e in BROKERED]
    edges[0] = {**edges[0], "attributes": {"certainty": "high"}}  # no kind on this edge
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 type_column="kind")
    assert "only kind = (no value)" in variants_by_name(result)
    with pytest.raises(SensitivityError, match="relation"):
        run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
            type_column="relation")


def test_a_node_named_only_as_a_source_can_be_claimed():
    result = run([{"id": "b"}], [edge("a", "b")], {"kind": "connected", "a": "a", "b": "b"},
                 directed=False)
    assert variants_by_name(result)["all ties"]["holds"] is True


def test_betweenness_is_allowed_at_the_cap_itself():
    nodes = [{"id": str(i)} for i in range(10)]
    edges = [edge(str(i), str(i + 1)) for i in range(9)]
    result = run(nodes, edges, {"kind": "top_rank", "metric": "betweenness", "node": "4",
                                "top": 2}, directed=False, betweenness_node_cap=10)
    assert variants_by_name(result)["all ties"]["holds"] is True


# ── Findings from the live run and the independent test audit ───────────────

def test_mostly_minimum_weights_still_get_a_cut():
    # Heavy-tailed: most ties at the lowest weight, so the lower quartile and the median are
    # that weight too. The weights still vary, so the weakest ties are dropped.
    nodes = [{"id": n} for n in "pqrstu"]
    edges = [edge("p", "q", w=1.0), edge("q", "r", w=1.0), edge("r", "s", w=1.0),
             edge("s", "t", w=1.0), edge("t", "u", w=9.0)]
    result = run(nodes, edges, {"kind": "connected", "a": "t", "b": "u"}, directed=False)
    assert [v["name"] for v in result["variants"] if v["family"] == "weight"] == ["weight >= 9"]


def test_equal_betweenness_computed_with_rounding_is_a_tie():
    import networkx as nx
    g = nx.gnm_random_graph(12, 20, seed=24)
    nodes = [{"id": str(n)} for n in g.nodes]
    edges = [edge(str(u), str(v)) for u, v in g.edges]
    for a, b in (("3", "4"), ("4", "3")):
        result = run(nodes, edges, {"kind": "higher", "metric": "betweenness", "a": a, "b": b},
                     directed=False)
        assert variants_by_name(result)["all ties"]["holds"] is False


def test_equal_weighted_degree_computed_with_rounding_is_a_tie():
    nodes = [{"id": n} for n in "pqrs"]
    edges = [edge("p", "r", w=0.1), edge("p", "s", w=0.2), edge("q", "r", w=0.3)]
    higher = run(nodes, edges, {"kind": "higher", "metric": "weighted_degree", "a": "p",
                                "b": "q"}, directed=False)
    assert variants_by_name(higher)["all ties"]["holds"] is False
    top = run(nodes, edges, {"kind": "top_rank", "metric": "weighted_degree", "node": "q",
                             "top": 1}, directed=False)
    full = variants_by_name(top)["all ties"]
    assert full["holds"] is False
    assert full["tied_with"] >= 1


def test_directed_groups_count_both_directions_of_a_tie():
    # Two directed triangles; m points weakly at a, and has a two-way tie with d. Measured on
    # the summed undirected graph, m belongs with d.
    nodes = [{"id": n} for n in "abcdfgm"]
    edges = [edge(u, v, directed=True) for u, v in
             [("a", "b"), ("b", "c"), ("c", "a"), ("d", "f"), ("f", "g"), ("g", "d")]]
    edges += [edge("m", "a", w=1.5, directed=True), edge("m", "d", w=1.0, directed=True),
              edge("d", "m", w=1.0, directed=True)]
    result = run(nodes, edges, {"kind": "same_group", "a": "m", "b": "d", "seeds": 5},
                 directed=True)
    assert variants_by_name(result)["all ties"]["together_in"] == "5 of 5 seeds"


def test_a_split_across_seeds_is_decided_by_majority_and_flagged():
    import networkx as nx
    g = nx.les_miserables_graph()
    nodes = [{"id": n} for n in g.nodes]
    edges = [edge(u, v, w=d["weight"]) for u, v, d in g.edges(data=True)]
    result = run(nodes, edges, {"kind": "same_group", "a": "Valjean", "b": "Perpetue",
                                "seeds": 5}, directed=False)
    full = variants_by_name(result)["all ties"]
    together = int(full["together_in"].split()[0])
    # Which seeds group them depends on Louvain's internals; that they disagree does not.
    assert 0 < together < 5, full["together_in"]
    assert full["holds"] is (together >= 3)
    assert full["seeds_split"] is True
    assert "all ties" in result["summary"]["seeds_split_in"]
    assert "seeds disagreed" in result["summary"]["sentence"]


def test_half_the_seeds_is_not_a_majority():
    import networkx as nx
    g = nx.les_miserables_graph()
    nodes = [{"id": n} for n in g.nodes]
    edges = [edge(u, v, w=d["weight"]) for u, v, d in g.edges(data=True)]
    found = None
    for seeds in (2, 4):
        result = run(nodes, edges, {"kind": "same_group", "a": "Valjean", "b": "Perpetue",
                                    "seeds": seeds}, directed=False)
        full = variants_by_name(result)["all ties"]
        if full["together_in"] == f"{seeds // 2} of {seeds} seeds":
            found = full
    assert found is not None, "expected an even split at 2 or 4 seeds"
    assert found["holds"] is False


def test_numbers_in_a_value_rule_match_numbers_gephi_sends_as_floats():
    edges = [{**e, "attributes": {**e["attributes"], "flag": 0.0 if e["weight"] < 2 else 1.0}}
             for e in BROKERED]
    result = run(NODES, edges, {"kind": "cut_node", "node": "x"}, directed=False,
                 uncertain={"column": "flag", "values": [0]})
    assert variants_by_name(result)["without uncertain ties (flag in 0)"]["edges_dropped"] == 2


def test_numbers_stored_as_text_work_under_a_threshold():
    edges = [{**e, "attributes": {**e["attributes"],
                                  "conf": "0.2" if e["weight"] < 2 else "0.9"}}
             for e in BROKERED]
    result = run(NODES, edges, {"kind": "cut_node", "node": "x"}, directed=False,
                 uncertain={"column": "conf", "below": 0.5})
    assert variants_by_name(result)["without uncertain ties (conf < 0.5)"]["edges_dropped"] == 2


def test_a_threshold_on_a_column_with_no_numbers_is_refused():
    edges = [{**e, "attributes": {**e["attributes"], "conf": "unsure"}} for e in BROKERED]
    with pytest.raises(SensitivityError, match="no edge has a number"):
        run(NODES, edges, {"kind": "cut_node", "node": "x"}, directed=False,
            uncertain={"column": "conf", "below": 0.5})


def test_a_boolean_column_works_as_a_value_rule_and_is_refused_as_a_threshold():
    edges = [{**e, "attributes": {**e["attributes"], "verified": e["weight"] >= 2}}
             for e in BROKERED]
    result = run(NODES, edges, {"kind": "cut_node", "node": "x"}, directed=False,
                 uncertain={"column": "verified", "values": [False]})
    v = variants_by_name(result)["without uncertain ties (verified in False)"]
    assert v["edges_dropped"] == 2
    with pytest.raises(SensitivityError, match="no edge has a number"):
        run(NODES, edges, {"kind": "cut_node", "node": "x"}, directed=False,
            uncertain={"column": "verified", "below": 1})


def test_a_unanimous_result_is_not_a_split():
    together = run(NODES, BROKERED, {"kind": "same_group", "a": "a", "b": "b", "seeds": 3},
                   directed=False)
    apart = run(NODES, BROKERED, {"kind": "same_group", "a": "a", "b": "e", "seeds": 3},
                directed=False)
    for result in (together, apart):
        assert variants_by_name(result)["all ties"]["seeds_split"] is False
        assert result["summary"]["seeds_split_in"] == []
        assert "seeds disagreed" not in result["summary"]["sentence"]


def test_louvain_runs_are_seeded_so_a_check_repeats_exactly():
    import networkx as nx
    g = nx.les_miserables_graph()
    nodes = [{"id": n} for n in g.nodes]
    edges = [edge(u, v, w=d["weight"]) for u, v, d in g.edges(data=True)]
    claim = {"kind": "same_group", "a": "Valjean", "b": "Perpetue", "seeds": 5}
    runs = {variants_by_name(run(nodes, edges, claim, directed=False))["all ties"]["together_in"]
            for _ in range(6)}
    assert len(runs) == 1, runs


def test_a_value_rule_can_read_the_edge_label():
    edges = [{**e, "label": "maybe" if e["weight"] < 2 else "sure"} for e in BROKERED]
    result = run(NODES, edges, {"kind": "cut_node", "node": "x"}, directed=False,
                 uncertain={"column": "label", "values": ["maybe"]})
    assert variants_by_name(result)["without uncertain ties (label in maybe)"][
        "edges_dropped"] == 2


# ── Gephi's own edge type (sent as `type` by plugin 1.8.0 and later) ─────────

def test_type_column_type_reads_gephis_own_edge_type():
    edges = [{**e, "type": e["attributes"]["kind"],
              "attributes": {"certainty": e["attributes"]["certainty"]}} for e in BROKERED]
    edges.append({"source": "a", "target": "b", "weight": 3.0, "directed": False,
                  "type": "friend"})
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 type_column="type")
    by = variants_by_name(result)
    assert by["only type = kin"]["edges_kept"] == 1
    assert by["without type = friend"]["holds"] is True


def test_a_column_named_type_wins_over_gephis_own_type():
    edges = [{**e, "type": "native", "attributes": {**e["attributes"], "type": "column"}}
             for e in BROKERED]
    edges[0]["attributes"]["type"] = "other"
    result = run(NODES, edges, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
                 type_column="type")
    assert "only type = other" in variants_by_name(result)


def test_asking_for_gephis_type_from_an_older_plugin_says_what_to_update():
    with pytest.raises(SensitivityError, match="1.8.0"):
        run(NODES, BROKERED, {"kind": "connected", "a": "a", "b": "f"}, directed=False,
            type_column="type")


def test_any_disagreement_among_seeds_is_a_split_and_only_that():
    # Every pair with node 0 in the karate club: unanimous rows are not splits, every other
    # row is, including one seed in five (0 and 10, with networkx 3.7).
    import networkx as nx
    g = nx.karate_club_graph()
    nodes = [{"id": str(n)} for n in g.nodes]
    edges = [edge(str(u), str(v)) for u, v in g.edges]
    counts = set()
    for b in range(1, 34):
        full = variants_by_name(run(nodes, edges, {"kind": "same_group", "a": "0", "b": str(b),
                                                   "seeds": 5}, directed=False))["all ties"]
        together = int(full["together_in"].split()[0])
        counts.add(together)
        assert full["seeds_split"] is (0 < together < 5), (b, full)
    assert counts & {1, 2, 3, 4}, "expected at least one split pair"


def test_the_split_warning_follows_the_verdict_rather_than_replacing_it():
    import networkx as nx
    g = nx.les_miserables_graph()
    nodes = [{"id": n} for n in g.nodes]
    edges = [edge(u, v, w=d["weight"]) for u, v, d in g.edges(data=True)]
    result = run(nodes, edges, {"kind": "same_group", "a": "Valjean", "b": "Perpetue",
                                "seeds": 5}, directed=False)
    sentence = result["summary"]["sentence"]
    assert sentence.startswith(("Holds", "The claim does not hold")), sentence
    assert "seeds disagreed" in sentence


def test_the_graph_summary_counts_nodes_and_edges():
    result = run(NODES, BROKERED, {"kind": "cut_node", "node": "x"}, directed=False)
    assert result["graph"] == {"nodes": 7, "edges": 8, "directed": False}


# ── Brokerage metrics ────────────────────────────────────────────────────────
# Spec: specs/brokerage

SIDES = {"a": "L", "b": "L", "c": "L", "d": "R", "e": "R", "f": "R", "x": "M"}


def _plain(edges_):
    import networkx as nx
    g = nx.Graph()
    g.add_nodes_from(n["id"] for n in NODES)
    g.add_edges_from((e["source"], e["target"]) for e in edges_)
    return g


def test_r4_1_an_effective_size_claim_ranks_highest_first():
    import networkx as nx
    result = run(NODES, BROKERED, {"kind": "top_rank", "metric": "effective_size", "node": "c",
                                   "top": 2}, directed=False, drop_weight_below=[2.0])
    by = variants_by_name(result)
    full = by["all ties"]
    assert full["value"] == pytest.approx(nx.effective_size(_plain(BROKERED))["c"])
    assert full["rank"] == 1 and full["tied_with"] == 1 and full["holds"] is True
    # Without x's ties c's alters a and b are tied to each other: effective size 1, as for a.
    assert by["weight >= 2"]["holds"] is False


def test_r4_1_higher_on_effective_size():
    result = run(NODES, BROKERED, {"kind": "higher", "metric": "effective_size", "a": "c",
                                   "b": "a"}, directed=False)
    full = result["variants"][0]
    assert full["holds"] is True
    assert full["values"] == {"c": pytest.approx(7 / 3), "a": pytest.approx(1.0)}


def test_r4_2_a_constraint_claim_ranks_lowest_first():
    result = run(NODES, BROKERED, {"kind": "top_rank", "metric": "constraint", "node": "x",
                                   "top": 1}, directed=False, drop_weight_below=[2.0])
    by = variants_by_name(result)
    full = by["all ties"]
    # x's two contacts are not tied to each other: constraint 2 * (1/2)^2 = 0.5, the lowest.
    assert full["value"] == pytest.approx(0.5)
    assert full["rank"] == 1 and full["holds"] is True
    # Without its weak ties x has no contacts, so it has no constraint and cannot rank.
    assert by["weight >= 2"]["value"] is None
    assert by["weight >= 2"]["rank"] is None and by["weight >= 2"]["holds"] is False


@pytest.mark.parametrize("metric, other", [("constraint", "effective_size"),
                                           ("effective_size", "constraint")])
def test_a_claim_on_one_hole_measure_does_not_compute_the_other(monkeypatch, metric, other):
    import networkx as nx

    import brokerage
    computed_by = {"constraint": (nx, "constraint"),
                   "effective_size": (brokerage, "_effective_size")}
    claim = {"kind": "higher", "metric": metric, "a": "c", "b": "a"}
    expected = run(NODES, BROKERED, claim, directed=False, drop_weight_below=[2.0])

    def not_wanted(*args, **kwargs):
        raise AssertionError(f"{other} was computed, once per edge definition")

    monkeypatch.setattr(*computed_by[other], not_wanted)
    with pytest.raises(AssertionError, match=f"{other} was computed"):
        run(NODES, BROKERED, {**claim, "metric": other}, directed=False)
    assert run(NODES, BROKERED, claim, directed=False, drop_weight_below=[2.0]) == expected


def test_r4_2_higher_on_constraint_means_lower_constraint():
    def holds(a, b):
        return run(NODES, BROKERED, {"kind": "higher", "metric": "constraint", "a": a, "b": b},
                   directed=False)["variants"][0]["holds"]
    assert holds("x", "c") is True
    assert holds("c", "x") is False


def test_r4_2_a_node_with_no_constraint_ranks_below_every_node_with_one():
    with_isolate = [*NODES, {"id": "z", "label": "Z"}]
    result = run(with_isolate, BROKERED, {"kind": "higher", "metric": "constraint", "a": "a",
                                          "b": "z"}, directed=False)
    full = result["variants"][0]
    assert full["holds"] is True and full["values"]["z"] is None
    result = run(with_isolate, BROKERED, {"kind": "higher", "metric": "constraint", "a": "z",
                                          "b": "a"}, directed=False)
    assert result["variants"][0]["holds"] is False


def test_r4_3_a_role_claim_ranks_by_that_role_in_each_definition():
    claim = {"kind": "top_rank", "metric": "brokerage", "role": "liaison",
             "group_column": "side", "node": "x", "top": 1}
    result = run(NODES, BROKERED, claim, directed=False, drop_weight_below=[2.0], groups=SIDES)
    by = variants_by_name(result)
    # c - x - d joins three groups: x's one liaison path.
    assert by["all ties"]["value"] == 1 and by["all ties"]["holds"] is True
    assert by["weight >= 2"]["value"] == 0 and by["weight >= 2"]["holds"] is False
    assert result["claim"] == claim


def test_r4_3_a_role_claim_on_a_directed_graph_uses_the_directed_roles():
    directed = [edge("c", "x", directed=True), edge("x", "d", directed=True),
                edge("a", "c", directed=True)]
    claim = {"kind": "higher", "metric": "brokerage", "role": "gatekeeper",
             "group_column": "side", "a": "c", "b": "x"}
    # a -> c -> x: a and c share group L, x is M, so c carries its group's tie out:
    # representative, not gatekeeper. x has c -> x -> d, three groups: liaison.
    out = run(NODES, directed, claim, directed=True, groups=SIDES)["variants"][0]
    assert out["values"] == {"c": 0, "x": 0} and out["holds"] is False
    claim["role"] = "representative"
    out = run(NODES, directed, claim, directed=True, groups=SIDES)["variants"][0]
    assert out["values"] == {"c": 1, "x": 0} and out["holds"] is True


def test_r4_3_the_total_across_roles_can_be_claimed():
    claim = {"kind": "higher", "metric": "brokerage", "role": "total",
             "group_column": "side", "a": "c", "b": "a"}
    out = run(NODES, BROKERED, claim, directed=False, groups=SIDES)["variants"][0]
    # c: a - c - x and b - c - x are open (L, L, M); a - c - b is closed.
    assert out["values"] == {"c": 2, "a": 0} and out["holds"] is True


def test_r4_3_a_node_with_no_group_has_no_role_count():
    claim = {"kind": "top_rank", "metric": "brokerage", "role": "liaison",
             "group_column": "side", "node": "x", "top": 3}
    out = run(NODES, BROKERED, claim, directed=False,
              groups={**SIDES, "x": None})["variants"][0]
    assert out["value"] is None and out["holds"] is False


@pytest.mark.parametrize("claim", [
    {"kind": "top_rank", "metric": "brokerage", "node": "x", "top": 1, "role": "liaison"},
    {"kind": "top_rank", "metric": "brokerage", "node": "x", "top": 1, "group_column": "side"},
    {"kind": "higher", "metric": "brokerage", "a": "x", "b": "c", "role": "",
     "group_column": "side"},
])
def test_a_brokerage_claim_needs_group_column_and_role(claim):
    with pytest.raises(SensitivityError) as refused:
        run(NODES, BROKERED, claim, directed=False, groups=SIDES)
    assert str(refused.value) == "A brokerage claim needs group_column and role."


def test_a_role_the_graph_cannot_separate_is_refused_with_the_roles_it_can():
    claim = {"kind": "top_rank", "metric": "brokerage", "role": "gatekeeper",
             "group_column": "side", "node": "x", "top": 1}
    with pytest.raises(SensitivityError) as refused:
        run(NODES, BROKERED, claim, directed=False, groups=SIDES)
    assert str(refused.value) == (
        "unknown role 'gatekeeper' for an undirected graph; use one of coordinator, itinerant, "
        "representative_or_gatekeeper, liaison, total")


def test_a_group_column_no_node_holds_is_refused_by_name():
    claim = {"kind": "top_rank", "metric": "brokerage", "role": "liaison",
             "group_column": "side", "node": "x", "top": 1}
    with pytest.raises(SensitivityError) as refused:
        run(NODES, BROKERED, claim, directed=False, groups={})
    assert str(refused.value) == ("No node has a value in column side. Check the column name "
                                  "with gephi_get_columns.")


@pytest.mark.parametrize("metric", ["constraint", "effective_size", "brokerage"])
def test_brokerage_metrics_past_the_edge_cap_are_refused_before_any_work(metric):
    claim = {"kind": "top_rank", "metric": metric, "node": "x", "top": 1, "role": "liaison",
             "group_column": "side"}
    with pytest.raises(SensitivityError, match="past the 7-edge limit"):
        run(NODES, BROKERED, claim, directed=False, groups=SIDES, brokerage_edge_cap=7)
    assert run(NODES, BROKERED, claim, directed=False, groups=SIDES,
               brokerage_edge_cap=8)["variants"]


def test_self_loops_do_not_reach_the_brokerage_measures():
    looped = [*BROKERED, edge("x", "x")]
    out = run(NODES, looped, {"kind": "top_rank", "metric": "constraint", "node": "x", "top": 1},
              directed=False)["variants"][0]
    assert out["value"] == pytest.approx(0.5)


def test_r4_2_an_isolate_in_the_same_definition_is_not_counted_as_tied():
    out = run([*NODES, {"id": "z", "label": "Z"}], BROKERED,
              {"kind": "top_rank", "metric": "constraint", "node": "x", "top": 1},
              directed=False)["variants"][0]
    assert (out["rank"], out["tied_with"], out["holds"]) == (1, 0, True)


# ── Each graph is built when asked for, and Louvain is networkx's ─────────────

def random_ties(seed, n=30, ties=90, weights=(1.0, 2.0, 3.0)):
    """A graph in three loose blocks, with repeated ties, both directions and ties to self."""
    import random
    rnd = random.Random(seed)
    nodes = [{"id": f"n{i}"} for i in range(n)]
    edges = []
    while len(edges) < ties:
        i, j = rnd.randrange(n), rnd.randrange(n)
        if i % 3 == j % 3 or rnd.random() < 0.15:
            edges.append(edge(f"n{i}", f"n{j}", w=rnd.choice(weights),
                              kind=rnd.choice(["kin", "work"])))
    return nodes, edges


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("weights", [(1.0, 2.0, 3.0), (0.5, 1.25, 3.0), (1.0,)])
def test_same_group_counts_the_seeds_networkx_s_louvain_puts_the_pair_together(
        directed, weights):
    """The groups come from a faster Louvain than networkx's. It must find networkx's groups for
    every seed, on the graph of every edge definition, whatever the weights."""
    import networkx as nx

    from edge_sensitivity import _definitions, _Graphs
    counts = set()
    for case in range(4):
        nodes, edges = random_ties(case, weights=weights)
        ids = sorted(n["id"] for n in nodes)
        expected = {}
        for name, _, keep, _ in _definitions(edges, directed=directed, drop_weight_below=None,
                                             uncertain=None,
                                             type_column="kind", max_types=5, notes=[]):
            g = _Graphs(ids, edges, keep, directed).undirected
            assert not g.is_directed()
            together = 0
            for seed in range(4):
                groups = nx.community.louvain_communities(g, weight="weight", seed=seed)
                together += "n3" in next(group for group in groups if "n0" in group)
            expected[name] = f"{together} of 4 seeds"
        result = run(nodes, edges, {"kind": "same_group", "a": "n0", "b": "n3", "seeds": 4},
                     directed=directed, type_column="kind")
        found = {v["name"]: v["together_in"] for v in result["variants"]}
        assert found == expected, case
        assert len(found) >= 3
        counts |= set(found.values())
    assert len(counts) >= 2   # the pair is together in some graphs and apart in others


def test_same_group_on_ties_that_weigh_nothing_puts_no_pair_together():
    """A definition can keep only ties of weight 0. networkx's Louvain then leaves every node
    on its own, so the claim breaks there; it must not stop the whole check."""
    edges = [edge("a", "b", w=0.0, kind="kin"), edge("b", "c", w=0.0, kind="kin"),
             edge("a", "b", w=2.0), edge("a", "c", w=2.0)]
    result = run(NODES[:3], edges, {"kind": "same_group", "a": "a", "b": "b", "seeds": 2},
                 directed=False, type_column="kind")
    by = variants_by_name(result)
    assert by["all ties"]["together_in"] == "2 of 2 seeds"
    assert by["only kind = kin"]["together_in"] == "0 of 2 seeds"


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("metric", ["degree", "weighted_degree"])
def test_a_degree_claim_builds_no_graph_of_merged_ties(metric, directed, monkeypatch):
    """Degree is read from the ties as they are. Merging them into one tie per pair costs as
    much as the measure, once per edge definition, and nothing reads the result."""
    import edge_sensitivity
    monkeypatch.setattr(edge_sensitivity, "_collapse",
                        lambda *args: pytest.fail("merged the ties for a degree claim"))
    result = run(NODES, BROKERED, {"kind": "top_rank", "metric": metric, "node": "c", "top": 3},
                 directed=directed, drop_weight_below=[2.0])
    assert [v["value"] for v in result["variants"]] == ([3, 2] if metric == "degree"
                                                        else [7.0, 6.0])


@pytest.mark.parametrize("kind", ["connected", "cut_node", "same_group"])
def test_a_directed_graph_s_ties_are_merged_once_for_a_claim_that_ignores_direction(
        kind, monkeypatch):
    import edge_sensitivity
    merged = []
    collapse = edge_sensitivity._collapse

    def counted(multi, simple):
        merged.append(simple.is_directed())
        return collapse(multi, simple)

    monkeypatch.setattr(edge_sensitivity, "_collapse", counted)
    claim = {"kind": kind, "node": "x", "a": "a", "b": "f", "seeds": 2}
    result = run(NODES, BROKERED, claim, directed=True, drop_weight_below=[2.0])
    assert merged == [False] * len(result["variants"]) == [False, False]
    # x joins the two triangles only through its weak ties; a and f are in different triangles,
    # so no Louvain run groups them.
    assert [v["holds"] for v in result["variants"]] == (
        [False, False] if kind == "same_group" else [True, False])


# ── A weight cut reads the weight of a tie between two nodes, all its parallel ties added ────

def test_a_weight_cut_keeps_a_pair_whose_parallel_ties_add_up_to_the_cut():
    """Two ties of weight 1 between p and q are one tie of weight 2 in every measure here, so a
    cut at 2 keeps them both. Cut tie by tie, it dropped both and cut p off."""
    nodes = [{"id": n} for n in "pqr"]
    edges = [edge("p", "q", w=1.0), edge("p", "q", w=1.0), edge("q", "r", w=2.0)]
    result = run(nodes, edges, {"kind": "connected", "a": "p", "b": "r"},
                 directed=False, drop_weight_below=[2.0])
    by = variants_by_name(result)
    assert "weight >= 2" not in by
    assert "weight >= 2 drops no tie, so it is not used" in result["notes"]


def test_a_weight_cut_adds_both_directions_only_when_the_graph_is_undirected():
    nodes = [{"id": n} for n in "pqr"]
    edges = [edge("p", "q", w=1.0, directed=True), edge("q", "p", w=1.0, directed=True),
             edge("q", "r", w=2.0, directed=True)]
    directed = variants_by_name(run(nodes, edges, {"kind": "connected", "a": "p", "b": "r"},
                                    directed=True, drop_weight_below=[2.0]))
    assert directed["weight >= 2"]["edges_dropped"] == 2
    undirected = run(nodes, edges, {"kind": "connected", "a": "p", "b": "r"},
                     directed=False, drop_weight_below=[2.0])
    assert "weight >= 2 drops no tie, so it is not used" in undirected["notes"]


def test_automatic_cuts_come_from_the_weights_of_pairs_not_of_single_ties():
    """Every tie weighs 1, but p and q are joined three times: the pairs weigh 3, 1 and 1, so
    there is a cut at 3 that keeps only p and q."""
    nodes = [{"id": n} for n in "pqrs"]
    edges = [edge("p", "q", w=1.0)] * 3 + [edge("q", "r", w=1.0), edge("r", "s", w=1.0)]
    result = run(nodes, edges, {"kind": "connected", "a": "p", "b": "q"}, directed=False)
    by = variants_by_name(result)
    assert [v["name"] for v in result["variants"]] == ["all ties", "weight >= 3"]
    assert by["weight >= 3"]["edges_dropped"] == 2


def _split_tie(parts, total, others):
    """Pair a-b in several ties that add up to `total` except in the last digit, among `others`."""
    assert sum(parts) != total and abs(sum(parts) - total) < 1e-9
    return [edge("a", "b", w=w) for w in parts] + [edge(s, t, w=w) for s, t, w in others]


def test_a_pair_whose_ties_add_up_to_the_cut_is_kept_despite_rounding():
    # 0.7 + 0.1 + 0.1 is 0.8999999999999999.
    edges = _split_tie([0.7, 0.1, 0.1], 0.9, [("b", "c", 5.0), ("c", "d", 0.2)])
    out = run([], edges, {"kind": "connected", "a": "a", "b": "c"}, directed=False,
                 drop_weight_below=[0.9])
    row = variants_by_name(out)["weight >= 0.9"]
    assert row["holds"] is True and row["edges_dropped"] == 1


def test_ties_equal_but_for_rounding_give_no_automatic_cut():
    edges = _split_tie([0.7, 0.1, 0.1], 0.9, [("b", "c", 0.9), ("c", "d", 0.9)])
    out = run([], edges, {"kind": "connected", "a": "a", "b": "d"}, directed=False)
    assert [v["name"] for v in out["variants"]] == ["all ties"]
    assert any("every tie has weight 0.9" in n for n in out["notes"])


def test_the_automatic_cut_is_the_next_weight_not_the_lightest_one_rounded():
    edges = _split_tie([0.7, 0.1, 0.1], 0.9, [("b", "c", 0.9), ("c", "d", 4.0), ("d", "e", 4.0)])
    out = run([], edges, {"kind": "connected", "a": "a", "b": "c"}, directed=False)
    assert [v["name"] for v in out["variants"]] == ["all ties", "weight >= 4"]
    assert out["variants"][1]["edges_kept"] == 2


def test_a_median_equal_to_the_first_cut_but_for_rounding_is_not_a_second_cut():
    # Sorted: 0.1, the pair's 0.8999999999999999 three times, 0.9 five times. The median is 0.9.
    chain = [(s, t, 0.9) for s, t in ("bc", "cd", "de", "ef", "fg")]
    edges = [edge("x", "y", w=0.1), *_split_tie([0.7, 0.1, 0.1], 0.9, chain)]
    out = run([], edges, {"kind": "connected", "a": "a", "b": "e"}, directed=False)
    assert [v["name"] for v in out["variants"]] == ["all ties", "weight >= 0.9"]
    assert not any("listed once" in n for n in out["notes"])


def test_a_shared_group_does_not_depend_on_the_order_of_the_ties():
    # Louvain visits neighbours in the order they were added, which decides this one: the two
    # orders gave opposite answers.
    ties = [("1", "3", 3.0), ("1", "4", 3.0), ("2", "3", 2.0), ("3", "4", 2.0), ("4", "5", 2.0)]
    other = [("4", "1", 3.0), ("5", "4", 2.0), ("3", "4", 2.0), ("3", "2", 2.0), ("3", "1", 3.0)]
    claim = {"kind": "same_group", "a": "1", "b": "5"}
    one, two = (run([], [edge(s, t, w=w) for s, t, w in listed], claim, directed=False)
                for listed in (ties, other))
    assert one["variants"][0]["together_in"] == two["variants"][0]["together_in"]


@pytest.mark.parametrize("weights", [(2e9, 2e9 + 1, 2e9 + 2), (1e-13, 3e-13, 5e-13)])
def test_weights_that_differ_by_more_than_rounding_are_cut_apart(weights):
    low, middle, high = weights
    edges = [edge("a", "b", w=low), edge("b", "c", w=middle), edge("c", "d", w=high)]
    claim = {"kind": "connected", "a": "a", "b": "b"}
    for cuts in ({"drop_weight_below": [middle]}, {}):
        result = run([], edges, claim, directed=False, **cuts)
        assert [v["holds"] for v in result["variants"]][:2] == [True, False]


def test_a_shared_group_does_not_depend_on_the_order_a_pair_s_weights_add_up_in():
    # 0.1 + 0.2 + 0.3 is 0.6000000000000001 one way round and 0.6 the other.
    ties = [("0", "1", .6), ("0", "2", .6), ("1", "3", .1), ("1", "3", .2), ("1", "3", .3),
            ("2", "3", .6)]
    claim = {"kind": "same_group", "a": "2", "b": "3"}
    one, two = (run([], [edge(s, t, w=w) for s, t, w in listed], claim, directed=False)
                for listed in (ties, ties[::-1]))
    assert one["variants"][0]["together_in"] == two["variants"][0]["together_in"]
