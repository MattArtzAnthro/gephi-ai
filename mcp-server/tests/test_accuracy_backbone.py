"""`gephi_extract_backbone` judges each tie against its nodes' whole strength, or refuses.

The disparity filter compares a tie's weight with the total weight on each of its two nodes. A
total taken from part of the edges, or from weights the filter is not defined for, gives a
significance that is not the tie's, and the tool then deletes ties on the strength of it.
"""

import json
import random

import pytest

import gephi_mcp
import text_network


class Recorder:
    def __init__(self):
        self.calls = []
        self.responses = []

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        self.calls.append({"method": method, "endpoint": endpoint, "json": json_data})
        return self.responses.pop(0) if self.responses else {"success": True}


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    return r


def tie(source: str, target: str, weight: float) -> dict:
    return {"source": source, "target": target, "weight": weight}


def writes(rec) -> list[str]:
    return [c["endpoint"] for c in rec.calls if c["method"] != "GET"]


async def test_a_graph_read_in_part_is_not_pruned(rec):
    # Five edges in the graph, three read: the strength of every node is short of its real one.
    edges = [tie("a", "b", 10.0), tie("a", "c", 10.0), tie("a", "d", 0.001)]
    rec.responses = [{"success": True, "total": 5, "count": 3, "edges": edges}]

    out = json.loads(await gephi_mcp.gephi_extract_backbone(alpha=0.5, max_edges=3))

    assert out["success"] is False
    assert "5 edges" in out["error"] and "max_edges" in out["error"]
    assert writes(rec) == [], "ties were removed on a significance computed from part of the graph"


async def test_a_graph_read_whole_is_pruned(rec):
    edges = [tie("a", "b", 10.0), tie("a", "c", 10.0), tie("a", "d", 0.001),
             tie("b", "c", 10.0), tie("b", "d", 10.0), tie("c", "d", 10.0)]
    rec.responses = [{"success": True, "total": 6, "count": 6, "edges": edges}]

    out = json.loads(await gephi_mcp.gephi_extract_backbone(alpha=0.5))

    assert out["success"] is True and out["stats"]["edges_removed"] == 1


@pytest.mark.parametrize("weight", [-1.0, float("nan"), float("inf")])
async def test_a_weight_the_filter_is_not_defined_for_is_refused(rec, weight):
    # With a tie of -1 the old code gave a share of weight above 1 or below 0 and a
    # "significance" outside 0 to 1, and pruned on it.
    edges = [tie("a", "b", 3.0), tie("a", "c", weight), tie("b", "c", 1.0)]
    rec.responses = [{"success": True, "total": 3, "count": 3, "edges": edges}]

    out = json.loads(await gephi_mcp.gephi_extract_backbone(alpha=0.05))

    assert out["success"] is False
    assert "weight" in out["error"] and "a" in out["error"] and "c" in out["error"]
    assert writes(rec) == []


def test_a_node_whose_ties_all_weigh_nothing_has_no_significant_tie():
    # b's two ties weigh 0, so its strength is 0 and no share of it can be taken. The ties are
    # judged from a and c, where a zero-weight tie among heavy ones is not significant.
    edges = [tie("a", "b", 0.0), tie("c", "b", 0.0), tie("a", "c", 5.0), tie("a", "d", 5.0),
             tie("c", "d", 5.0)]

    try:
        kept = text_network.extract_backbone(edges, alpha=0.3)["edges"]
    except ZeroDivisionError:
        pytest.fail("a node of zero strength stopped the filter with a division by zero")

    assert tie("a", "b", 0.0) not in kept and tie("c", "b", 0.0) not in kept


# ── Several ties between one pair of nodes ──────────────────────────────────
#
# The filter asks how a node's weight is split over the nodes it is tied to. Two ties to one
# contact (a two-way tie, or ties of two types) are one contact with their weights added.

class TypedGephi:
    """The plugin's edge removal: named by its two ends, the first tie found goes. An undirected
    tie is found from either end, an untyped one before a typed one, as `findEdge` looks them up."""

    def __init__(self, edges, bulk=True):
        self.edges = [dict(e) for e in edges]
        self.bulk = bulk

    def _remove(self, pair):
        found = [e for e in self.edges if (e["source"], e["target"]) == (pair["source"], pair["target"])
                 or (not e.get("directed", False)
                     and (e["target"], e["source"]) == (pair["source"], pair["target"]))]
        if not found:
            return False
        self.edges.remove(min(found, key=lambda e: e.get("type", "")))
        return True

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == "/graph/edges":
            return {"success": True, "total": len(self.edges), "edges": [dict(e) for e in self.edges]}
        if endpoint == "/graph/edges/remove":
            if not self.bulk:
                return {"success": False, "error": "Unknown endpoint: POST /graph/edges/remove"}
            removed = sum(self._remove(p) for p in json_data["edges"])
            return {"success": True, "removed": removed,
                    "not_found": len(json_data["edges"]) - removed}
        if endpoint == "/graph/edge/remove":
            return ({"success": True} if self._remove(json_data)
                    else {"success": False, "error": "Edge not found"})
        return {"success": True}


def arc(source, target, weight, type_=None, directed=True):
    e = {"source": source, "target": target, "weight": weight, "directed": directed}
    return {**e, "type": type_} if type_ else e


def hub(weight=100.0):
    """A hub whose other ties are heavy, so a light tie to it is not significant to the hub."""
    return [arc("hub", x, weight) for x in "pqrs"]


@pytest.mark.parametrize("bulk", [True, False])
async def test_the_graph_left_in_gephi_is_the_backbone_when_a_pair_has_two_types(monkeypatch, bulk):
    # a-b carries 10 as "kin" and 0.1 as "work"; the ring around it is even.
    edges = [arc("a", "b", 10.0, "kin"), arc("a", "b", 0.1, "work"),
             *[arc(s, t, 1.0) for s, t in ("ac", "ad", "bc", "bd", "cd")]]
    app = TypedGephi(edges, bulk)
    monkeypatch.setattr(gephi_mcp.gephi, "request", app)

    out = json.loads(await gephi_mcp.gephi_extract_backbone(alpha=0.05))

    expected = text_network.extract_backbone(edges, alpha=0.05)["edges"]
    assert app.edges == expected
    assert out["edges_remaining"] == len(expected) == out["stats"]["edges_kept"]


@pytest.mark.parametrize("bulk", [True, False])
async def test_every_tie_of_a_dropped_pair_goes_when_one_is_directed_and_one_is_not(monkeypatch,
                                                                                   bulk):
    # Asked to remove a to b, Gephi may take the undirected "alike" tie, which b to a then misses.
    ring = [arc(s, t, 100.0, directed=False) for s, t in ("ac", "ad", "bc", "bd", "cd")]
    edges = [arc("a", "b", 0.1, "kin"), arc("b", "a", 0.1, "alike", directed=False), *ring]
    app = TypedGephi(edges, bulk)
    monkeypatch.setattr(gephi_mcp.gephi, "request", app)

    out = json.loads(await gephi_mcp.gephi_extract_backbone(alpha=0.5))

    assert not [e for e in app.edges if {e["source"], e["target"]} == {"a", "b"}]
    assert out["edges_removed_from_graph"] == len(edges) - len(app.edges)
    assert out["edges_remaining"] == len(app.edges) == out["stats"]["edges_kept"]


def test_a_node_with_one_contact_keeps_it_when_the_tie_is_two_way():
    edges = [*hub(), arc("leaf", "hub", 1.0), arc("hub", "leaf", 1.0)]

    kept = text_network.extract_backbone(edges, alpha=0.05)["edges"]

    assert arc("leaf", "hub", 1.0) in kept and arc("hub", "leaf", 1.0) in kept


def test_a_pair_is_judged_on_its_combined_weight_over_the_number_of_contacts():
    # a has 3 contacts and strength 20, b taking 16 of it in two ties: (1 - 0.8)^2 = 0.04. Read
    # as four ties of 8, 8, 2 and 2 it would be (1 - 0.4)^3 = 0.216. c-d keeps c and d busy.
    edges = [arc("a", "b", 8.0), arc("b", "a", 8.0), arc("a", "c", 2.0), arc("a", "d", 2.0),
             arc("b", "c", 2.0), arc("b", "d", 2.0), arc("c", "d", 2.0)]

    assert text_network.extract_backbone(edges, alpha=0.041)["edges"] == edges[:2]
    assert text_network.extract_backbone(edges, alpha=0.039)["edges"] == []


def test_two_way_ties_and_the_undirected_graph_they_add_up_to_have_one_backbone():
    rng = random.Random(4)
    for _ in range(200):
        pairs = [(s, t) for i, s in enumerate("abcdefg") for t in "abcdefg"[i + 1:]
                 if rng.random() < 0.6]
        undirected, both_ways = [], []
        for s, t in pairs:
            out_w, back_w = rng.choice([0.0, 1.0, 2.0, 32.0]), rng.choice([0.0, 1.0, 8.0])
            undirected.append(tie(s, t, out_w + back_w))
            both_ways += [arc(s, t, out_w), arc(t, s, back_w)]
        rng.shuffle(both_ways)

        one = text_network.extract_backbone(undirected, alpha=0.1)["edges"]
        two = text_network.extract_backbone(both_ways, alpha=0.1)["edges"]

        assert len(two) == 2 * len(one)
        assert {frozenset((e["source"], e["target"])) for e in two} == {
            frozenset((e["source"], e["target"])) for e in one}


def test_a_self_loop_is_one_contact_with_its_weight_counted_once():
    # x: 6 of its 10 to itself, 4 to y; (1 - 0.6)^1 = 0.4 for the loop, 0.6 for x-y. Counted at
    # both of its ends the loop would be (1 - 6/16)^2 = 0.391.
    edges = [tie("x", "x", 6.0), tie("x", "y", 4.0), tie("y", "z", 100.0), tie("y", "w", 100.0)]

    kept = text_network.extract_backbone(edges, alpha=0.4)["edges"]

    assert tie("x", "x", 6.0) in kept and tie("x", "y", 4.0) not in kept
    assert tie("x", "x", 6.0) not in text_network.extract_backbone(edges, alpha=0.395)["edges"]
