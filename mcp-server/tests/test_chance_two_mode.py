"""A projection against shuffled memberships: chance.shared_structure and its tool arguments.

Spec: specs/against-chance (R6)

Rewiring the ties of a projection asks the wrong question. Everyone at one event is tied to
everyone else there, so a projection is full of closed triangles before anyone has chosen anyone.
"""

import json
import random
from collections import Counter
from itertools import combinations

import networkx as nx
import pytest
from test_chance_tools import Recorder, ledger, use  # noqa: F401

import chance
import gephi_mcp


def attendance(seed, people=30, events=12, size=4):
    """Events that draw their attendees at random: no structure beyond the events themselves."""
    rng = random.Random(seed)
    return [(f"p{p}", f"e{e}") for e in range(events)
            for p in sorted(rng.sample(range(people), size))]


def people_of(memberships):
    return sorted({p for p, _ in memberships})


def compare(memberships, **kw):
    kw.setdefault("rewirings", 50)
    kw.setdefault("seed", 1)
    return chance.shared_structure(people_of(memberships), memberships, **kw)


@pytest.mark.parametrize("seed", range(6))
def test_r6_1_random_attendance_is_not_more_clustered_than_shuffled_attendance(seed):
    memberships = attendance(seed)
    projection = chance.shared_ties(people_of(memberships), memberships)
    rewired = chance.structure(projection, rewirings=50, seed=1)
    assert rewired["chance"]["clustering"]["share"] <= 0.05  # what the older test says of it
    assert compare(memberships)["chance"]["clustering"]["share"] > 0.05


def test_r6_1_pairs_that_close_their_triangles_stand_out():
    # Every trio meets as three separate pairs, so its triangle is not the work of one event.
    memberships = []
    for trio in range(12):
        for k, pair in enumerate(combinations(range(3), 2)):
            memberships += [(f"p{trio}-{m}", f"e{trio}-{k}") for m in pair]
    result = compare(memberships)
    assert result["observed"]["clustering"] == 1.0
    assert result["chance"]["clustering"]["share"] <= 0.05


def test_r6_1_the_observed_values_are_those_of_the_projection():
    memberships = attendance(3)
    expected = nx.Graph()
    expected.add_nodes_from(people_of(memberships))
    for e in {e for _, e in memberships}:
        expected.add_edges_from(combinations([p for p, x in memberships if x == e], 2))
    result = compare(memberships)
    assert result["observed"]["clustering"] == pytest.approx(nx.average_clustering(expected))
    assert result["graph"] == {"nodes": expected.number_of_nodes(),
                               "ties": expected.number_of_edges(), "directed": False}
    assert result["memberships"] == len(memberships)


@pytest.mark.parametrize("seed", range(5))
def test_r6_2_every_shuffle_keeps_both_sides_counts_and_repeats_nothing(seed):
    memberships = attendance(seed)
    drawn = list(chance.shuffled_memberships(memberships, 10, seed))
    assert len(drawn) == 10
    assert any(set(d) != set(memberships) for d in drawn)
    for d in drawn:
        assert len(set(d)) == len(d)
        for side in (0, 1):
            assert Counter(m[side] for m in d) == Counter(m[side] for m in memberships)


def test_r6_2_a_name_used_on_both_sides_stays_two_things():
    memberships = [("a", "a"), ("b", "a"), ("b", "c"), ("c", "c"), ("c", "d"), ("a", "d")]
    for d in chance.shuffled_memberships(memberships, 10, 1):
        assert Counter(e for _, e in d) == Counter(e for _, e in memberships)


def test_r6_3_the_sentence_speaks_of_shuffled_memberships():
    for memberships in (attendance(1), attendance(2, people=60, events=20, size=3)):
        said = chance.sentence(compare(memberships))
        assert "memberships shuffled" in said
        assert "rewir" not in said


def test_r6_7_a_seed_repeats_the_run_and_a_drawn_seed_is_reported():
    memberships = attendance(4)
    assert compare(memberships, seed=9) == compare(memberships, seed=9)
    drawn = compare(memberships, seed=None)
    assert compare(memberships, seed=drawn["seed"]) == drawn


def test_memberships_that_cannot_be_shuffled_are_refused():
    with pytest.raises(chance.ChanceError, match="cannot be shuffled"):
        compare([("a", "e"), ("b", "e")])
    with pytest.raises(chance.ChanceError, match="cannot be shuffled"):
        compare([("a", "e")])


def test_the_number_of_shuffles_has_the_same_range():
    with pytest.raises(chance.ChanceError, match="between 20 and 1,000"):
        compare(attendance(1), rewirings=5)


# ─── The tool ─────────────────────────────────────────────────────────────────

def two_mode(memberships, extra_nodes=(), extra_edges=()):
    names = [(p, "person") for p in people_of(memberships)]
    names += [(e, "event") for e in sorted({e for _, e in memberships})]
    return Recorder(
        node_list=[{"id": n, "label": n, "attributes": {"Kind": k}} for n, k in names]
        + list(extra_nodes),
        edge_list=[{"source": e, "target": p, "weight": 1.0, "directed": False}
                   if i % 2 else {"source": p, "target": e, "weight": 1.0, "directed": False}
                   for i, (p, e) in enumerate(memberships)] + list(extra_edges))


async def run(**kw):
    kw.setdefault("rewirings", 20)
    kw.setdefault("seed", 1)
    return json.loads(await gephi_mcp.gephi_compare_to_random(**kw))


async def test_r6_1_the_tool_compares_the_projection(monkeypatch, ledger):  # noqa: F811
    memberships = attendance(5)
    rec = use(monkeypatch, two_mode(memberships))
    result = await run(mode_column="kind", keep="person")
    assert result["success"], result
    assert result["kept_mode"] == "person"
    assert result["observed"]["clustering"] == pytest.approx(
        nx.average_clustering(chance.shared_ties(people_of(memberships), memberships)))
    assert "memberships shuffled" in result["sentence"]
    assert {c["method"] for c in rec.calls} == {"GET"}
    assert ledger.entries[-1]["mode_column"] == "kind"
    assert ledger.entries[-1]["kept_mode"] == "person"


async def test_kept_nodes_with_no_membership_count_as_unclustered(monkeypatch, ledger):  # noqa: F811
    memberships = attendance(5)
    loner = {"id": "zz", "label": "zz", "attributes": {"Kind": "person"}}
    use(monkeypatch, two_mode(memberships, extra_nodes=[loner]))
    result = await run(mode_column="Kind", keep="person")
    assert result["graph"]["nodes"] == len(people_of(memberships)) + 1


async def test_ties_outside_the_two_modes_are_reported(monkeypatch, ledger):  # noqa: F811
    memberships = attendance(5)
    blank = {"id": "x", "label": "x", "attributes": {}}
    use(monkeypatch, two_mode(memberships, extra_nodes=[blank], extra_edges=[
        {"source": "p0", "target": "p1", "weight": 1.0},
        {"source": "x", "target": "e1", "weight": 1.0}]))
    result = await run(mode_column="Kind", keep="person")
    assert result["memberships"] == len(memberships)
    assert "1 edge(s) join two nodes of the same mode" in " ".join(result["notes"])
    assert "1 edge(s) touch a node with no value" in " ".join(result["notes"])


@pytest.mark.parametrize("args", [{"mode_column": "Kind"}, {"keep": "person"}])
async def test_r6_4_one_argument_without_the_other_is_refused(monkeypatch, ledger, args):  # noqa: F811
    use(monkeypatch, two_mode(attendance(1)))
    result = await run(**args)
    assert not result["success"]
    assert "mode_column" in result["error"] and "keep" in result["error"]


async def test_r6_4_a_mode_that_is_not_there_is_refused(monkeypatch, ledger):  # noqa: F811
    use(monkeypatch, two_mode(attendance(1)))
    result = await run(mode_column="Kind", keep="place")
    assert not result["success"]
    assert "Present values" in result["error"]


async def test_r6_4_a_column_nobody_has_is_refused(monkeypatch, ledger):  # noqa: F811
    # Gephi's listing leaves out the attributes of a column it does not have.
    use(monkeypatch, Recorder(node_list=[{"id": n, "label": n} for n in "abe"],
                              edge_list=[{"source": "a", "target": "e"}]))
    result = await run(mode_column="Colour", keep="red")
    assert not result["success"]
    assert "No node carries a value" in result["error"]


async def test_r6_5_a_projection_that_could_be_too_large_is_refused(monkeypatch, ledger):  # noqa: F811
    crowd = [(f"p{i}", "e") for i in range(360)] + [(f"p{i}", "f") for i in range(5)]
    use(monkeypatch, two_mode(crowd))
    result = await run(mode_column="Kind", keep="person")
    assert not result["success"]
    assert f"{gephi_mcp.PROJECTION_MAX_TIES:,}" in result["error"]
    assert "64,630" in result["error"]


async def test_memberships_too_few_to_shuffle_are_refused_by_the_tool(monkeypatch, ledger):  # noqa: F811
    use(monkeypatch, two_mode([("a", "e"), ("b", "e")]))
    result = await run(mode_column="Kind", keep="person")
    assert not result["success"]
    assert "cannot be shuffled" in result["error"]


async def test_a_read_that_fails_is_passed_on(monkeypatch, ledger):  # noqa: F811
    use(monkeypatch, Recorder(node_total=99))
    result = await run(mode_column="Kind", keep="person")
    assert not result["success"]
    assert "99 nodes" in result["error"]


async def test_r6_6_a_projection_says_where_its_comparison_belongs(monkeypatch):
    graph = {"nodes": [{"key": "a", "attributes": {"kind": "person"}},
                       {"key": "b", "attributes": {"kind": "person"}},
                       {"key": "e", "attributes": {"kind": "event"}}],
             "edges": [{"source": "a", "target": "e"}, {"source": "b", "target": "e"}]}

    async def read(*_args, **_kw):
        return graph

    async def request(*_args, **_kw):
        return {"success": True}

    monkeypatch.setattr(gephi_mcp, "_read_graph", read)
    monkeypatch.setattr(gephi_mcp.gephi, "request", request)
    note = json.loads(await gephi_mcp.gephi_bipartite_projection("kind", "person"))["note"]
    assert "two-mode workspace" in note
    assert "gephi_compare_to_random with mode_column='kind' and keep='person'" in note
