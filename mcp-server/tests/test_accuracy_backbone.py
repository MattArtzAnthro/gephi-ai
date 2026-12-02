"""`gephi_extract_backbone` judges each tie against its nodes' whole strength, or refuses.

The disparity filter compares a tie's weight with the total weight on each of its two nodes. A
total taken from part of the edges, or from weights the filter is not defined for, gives a
significance that is not the tie's, and the tool then deletes ties on the strength of it.
"""

import json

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
