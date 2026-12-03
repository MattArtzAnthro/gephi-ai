"""Two-mode networks: people by events, authors by concepts, informants by sites.

Gephi draws a two-mode network as though every node were the same kind of thing, which
misrepresents the data at a glance. gephi/gephi#3131 asked for a bipartite layout in 2026 and
notes that the only plugin that offered one was removed from the current release;
gephi-plugins#130 asked for multimode support in 2016. Projection — collapsing a two-mode network
to a one-mode one — does not exist in Gephi at all.

Both are computed here and pushed as positions and as a new graph, so neither needs a Gephi layout
plugin. The mode is whatever column the researcher says it is, since Gephi has no concept of one.
"""

import pytest

from bipartite import bipartite_positions, project_bipartite, split_modes


def graph(nodes, edges=()):
    return {"nodes": [{"key": k, "attributes": {"kind": v}} for k, v in nodes.items()],
            "edges": [{"source": s, "target": t} for s, t in edges]}


# Two people, two events. Ann attends both; Bo attends only the second.
PEOPLE_EVENTS = graph(
    {"ann": "person", "bo": "person", "e1": "event", "e2": "event"},
    [("ann", "e1"), ("ann", "e2"), ("bo", "e2")])


# ── Telling the modes apart ──

def test_it_splits_nodes_by_the_column_it_is_told_to_use():
    left, right = split_modes(PEOPLE_EVENTS, "kind")

    assert set(left) == {"ann", "bo"}
    assert set(right) == {"e1", "e2"}


def test_a_column_with_more_than_two_values_is_refused():
    """Bipartite means two modes. Three is a different problem and must not be guessed at."""
    three = graph({"a": "person", "b": "event", "c": "place"})

    with pytest.raises(ValueError, match="two"):
        split_modes(three, "kind")


def test_a_column_nobody_has_is_refused():
    with pytest.raises(ValueError, match="nonexistent"):
        split_modes(PEOPLE_EVENTS, "nonexistent")


# ── Projection ──

def test_projecting_onto_people_links_those_who_share_an_event():
    result = project_bipartite(PEOPLE_EVENTS, "kind", keep="person")

    assert result["nodes"] == ["ann", "bo"]
    assert result["edges"] == [{"source": "ann", "target": "bo", "weight": 1}]


def test_the_projected_weight_counts_how_many_partners_two_nodes_share():
    both = graph({"ann": "person", "bo": "person", "e1": "event", "e2": "event"},
                 [("ann", "e1"), ("ann", "e2"), ("bo", "e1"), ("bo", "e2")])

    result = project_bipartite(both, "kind", keep="person")

    assert result["edges"] == [{"source": "ann", "target": "bo", "weight": 2}]


def test_projecting_onto_events_links_events_that_share_an_attendee():
    result = project_bipartite(PEOPLE_EVENTS, "kind", keep="event")

    assert result["edges"] == [{"source": "e1", "target": "e2", "weight": 1}]


def test_a_node_sharing_nothing_survives_the_projection_with_no_edges():
    """Dropping isolates would silently delete people, which is a different graph."""
    lonely = graph({"ann": "person", "zed": "person", "e1": "event", "e2": "event"},
                   [("ann", "e1"), ("zed", "e2")])

    result = project_bipartite(lonely, "kind", keep="person")

    assert result["nodes"] == ["ann", "zed"]
    assert result["edges"] == []


def test_projecting_onto_a_mode_that_is_not_there_is_refused():
    with pytest.raises(ValueError, match="student"):
        project_bipartite(PEOPLE_EVENTS, "kind", keep="student")


def test_an_edge_inside_one_mode_is_reported_because_the_graph_is_not_really_bipartite():
    """A person-to-person tie means the data is not two-mode, and projecting it would be wrong."""
    impure = graph({"ann": "person", "bo": "person", "e1": "event"},
                   [("ann", "bo"), ("ann", "e1")])

    result = project_bipartite(impure, "kind", keep="person")

    assert result["within_mode_edges"] == 1
    assert "not bipartite" in result["warning"].lower()


def test_a_clean_two_mode_graph_carries_no_such_warning():
    assert project_bipartite(PEOPLE_EVENTS, "kind", keep="person").get("warning") is None


# ── Layout ──

def test_the_two_modes_are_laid_out_in_two_separate_columns():
    positions = bipartite_positions(PEOPLE_EVENTS, "kind")
    by_id = {p["id"]: p for p in positions}

    assert by_id["ann"]["x"] == by_id["bo"]["x"]
    assert by_id["e1"]["x"] == by_id["e2"]["x"]
    assert by_id["ann"]["x"] != by_id["e1"]["x"]


def test_every_node_is_given_a_position():
    positions = bipartite_positions(PEOPLE_EVENTS, "kind")

    assert {p["id"] for p in positions} == {"ann", "bo", "e1", "e2"}


def test_nodes_in_a_column_are_spread_rather_than_stacked_on_one_point():
    positions = bipartite_positions(PEOPLE_EVENTS, "kind")
    people_y = [p["y"] for p in positions if p["id"] in ("ann", "bo")]

    assert len(set(people_y)) == 2


def test_a_single_node_in_a_mode_does_not_divide_by_zero():
    lone = graph({"ann": "person", "e1": "event"}, [("ann", "e1")])

    positions = bipartite_positions(lone, "kind")

    assert len(positions) == 2
    assert all(isinstance(p["y"], float) for p in positions)


# ── Weighting the projection ──
# A raw count favours whoever attended most. Jaccard divides by everything either node took
# part in; Newman's weighting counts a shared event as 1/(attendees - 1), so a small meeting
# ties people more closely than a large gathering.

def _weights(projected):
    return {(e["source"], e["target"]): e["weight"] for e in projected["edges"]}


def test_jaccard_weighting_divides_shared_partners_by_all_partners():
    projected = project_bipartite(PEOPLE_EVENTS, "kind", keep="person", weighting="jaccard")

    assert _weights(projected) == {("ann", "bo"): pytest.approx(0.5)}


def test_newman_weighting_counts_a_crowded_event_for_less():
    crowd = graph({"a": "p", "b": "p", "c": "p", "small": "e", "big": "e"},
                  [("a", "small"), ("b", "small"), ("a", "big"), ("b", "big"), ("c", "big")])

    weights = _weights(project_bipartite(crowd, "kind", keep="p", weighting="newman"))

    assert weights[("a", "b")] == pytest.approx(1.0 + 0.5)
    assert weights[("a", "c")] == pytest.approx(0.5)


def test_the_default_weighting_is_the_shared_count():
    assert _weights(project_bipartite(PEOPLE_EVENTS, "kind", keep="person")) == {("ann", "bo"): 1}


def test_an_unknown_weighting_is_refused():
    with pytest.raises(ValueError, match="weighting"):
        project_bipartite(PEOPLE_EVENTS, "kind", keep="person", weighting="cosine")


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("keep", ["p", "e"])
def test_every_weighting_matches_the_definition_taken_one_pair_at_a_time(seed, keep):
    """A random two-mode graph with ties written twice, a tie inside a mode, a node with no mode
    and a tie to a node the graph does not list. Every pair of kept nodes is checked against its
    partners directly: which pairs are tied, their order, and each weight. A partner is a node
    of the other mode, so the node with no mode and the unlisted one are nobody's partner."""
    import random
    from itertools import combinations
    rng = random.Random(seed)
    people, events = [f"p{i:02d}" for i in range(30)], [f"e{i:02d}" for i in range(12)]
    ties = [(rng.choice(people), rng.choice(events)) for _ in range(90)]
    ties = [(b, a) if rng.random() < 0.3 else (a, b) for a, b in ties]
    ties += [ties[0], ("p00", "p01"), ("p02", "stray"), ("nomode", "p03"), ("nomode", "e00")]
    g = graph({**dict.fromkeys(people, "p"), **dict.fromkeys(events, "e"), "nomode": None}, ties)

    mode = {n["key"]: n["attributes"]["kind"] for n in g["nodes"]}
    kept = sorted(k for k, v in mode.items() if v == keep)
    partners = {k: set() for k in kept}
    for a, b in ties:
        if None not in (mode.get(a), mode.get(b)) and mode[a] != mode[b]:
            for node, other in ((a, b), (b, a)):
                if node in partners:
                    partners[node].add(other)
    attendees = {}
    for mine in partners.values():
        for other in mine:
            attendees[other] = attendees.get(other, 0) + 1
    expected = {"shared": [], "jaccard": [], "newman": []}
    for a, b in combinations(kept, 2):
        common = partners[a] & partners[b]
        if common:
            expected["shared"].append((a, b, len(common)))
            expected["jaccard"].append((a, b, len(common) / len(partners[a] | partners[b])))
            expected["newman"].append((a, b, sum(1 / (attendees[p] - 1) for p in sorted(common))))
    assert expected["shared"]

    for weighting in ("shared", "jaccard"):
        projected = project_bipartite(g, "kind", keep=keep, weighting=weighting)
        assert [(e["source"], e["target"], e["weight"]) for e in projected["edges"]] == expected[weighting]
        assert projected["nodes"] == kept and projected["within_mode_edges"] == 1
        assert projected["edges_without_mode"] == 3
    assert all(type(e["weight"]) is int for e in project_bipartite(g, "kind", keep=keep)["edges"])
    newman = project_bipartite(g, "kind", keep=keep, weighting="newman")["edges"]
    assert [(e["source"], e["target"]) for e in newman] == [(a, b) for a, b, _ in expected["newman"]]
    # A sum of fractions, so equal to the last few bits whatever order the terms are added in.
    assert [e["weight"] for e in newman] == pytest.approx([w for _, _, w in expected["newman"]],
                                                          rel=1e-12, abs=0)
