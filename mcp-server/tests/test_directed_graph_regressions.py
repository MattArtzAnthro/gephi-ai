"""Three failures found by running the tools against a real directed network.

All three passed every existing test and every one of them misreported rather than crashed
loudly, which is the reason each gets an invariant here. A directed, tree-like graph is the
shape that exposed them: replies, retweets, mentions and citation harvests all have it, and it
is precisely the shape the graph profile steers a caller toward the community layout for.

The layout walks ties in both directions, so a star whose arms all point at the hub is reached
in full and never exercised the repair. What the hub cannot reach is a member with no tie to
the rest of its community: one tied only to another community, one in a separate piece, one
with no ties at all. The fixture has each, and checks that it does before the layout runs.
"""

import json
import math

import pytest
from test_community_stability_tool import STABLE, Recorder, plan

import gephi_mcp
from gephi_mcp_viewer.community_layout import compute_community_positions

#: Members of community A that no walk from A's hub through A reaches.
UNREACHABLE = {"stray", "pair0", "pair1", "alone"}


def _directed_star_with_unreachable_member():
    """A community whose hub cannot reach every member.

    The hub is talked AT: every arm points inward. Beside the star, community A holds a member
    whose only tie leaves the community, a pair tied only to each other, and a member with no
    ties, so the layout's safety net has to place those four itself.
    """
    nodes = [{"key": "hub", "x": 0.0, "y": 0.0, "size": 10,
              "attributes": {"circle": "A"}}]
    edges = []
    for i in range(6):
        nodes.append({"key": f"n{i}", "x": float(i), "y": 0.0, "size": 5,
                      "attributes": {"circle": "A"}})
        edges.append({"source": f"n{i}", "target": "hub", "weight": 1.0})
    # A second community so the partition has more than one group.
    for i in range(6):
        nodes.append({"key": f"m{i}", "x": float(i), "y": 10.0, "size": 5,
                      "attributes": {"circle": "B"}})
        edges.append({"source": f"m{i}", "target": "m0", "weight": 1.0})
    for key in sorted(UNREACHABLE):
        nodes.append({"key": key, "x": 3.0, "y": 5.0, "size": 5, "attributes": {"circle": "A"}})
    edges.append({"source": "stray", "target": "m0", "weight": 1.0})
    edges.append({"source": "pair0", "target": "pair1", "weight": 1.0})
    return {"nodes": nodes, "edges": edges, "directed": True}


def _reached_from_hub(graph, community="A"):
    """Members a walk from the hub reaches inside its community, ties followed both ways."""
    members = {n["key"] for n in graph["nodes"] if n["attributes"]["circle"] == community}
    seen, queue = {"hub"}, ["hub"]
    while queue:
        u = queue.pop()
        for e in graph["edges"]:
            for a, b in ((e["source"], e["target"]), (e["target"], e["source"])):
                if a == u and b in members and b not in seen:
                    seen.add(b)
                    queue.append(b)
    return seen, members


def test_the_fixture_has_members_the_hub_cannot_reach():
    """Without this the tests below can pass without the repair ever running, which is what
    they did while the fixture was a star alone."""
    seen, members = _reached_from_hub(_directed_star_with_unreachable_member())
    assert members - seen == UNREACHABLE
    assert seen == {"hub"} | {f"n{i}" for i in range(6)}


def test_community_layout_places_members_the_hub_cannot_reach():
    """It used to raise KeyError on any member the breadth-first walk missed.

    The safety net added such members to `depth` and `parent` but not to `order`, and every
    structure below is built by iterating `order`, so `leaves` never learned about them while
    three later sites indexed it directly.
    """
    graph = _directed_star_with_unreachable_member()

    positions, info = compute_community_positions(graph, partition="circle", min_disc=2)

    assert info["unassigned_nodes"] == 0
    assert len(positions) == len(graph["nodes"]), "every node must get a position"
    placed = {p["id"] for p in positions}
    for node in graph["nodes"]:
        assert node["key"] in placed
    assert len(placed) == len(positions), "no node is placed twice"


def test_unreachable_members_are_drawn_in_their_own_community_apart_from_each_other():
    """Placed is not enough: a member the walk missed belongs on its community's disc, at a spot
    of its own, not stacked on the hub or flung to the other community."""
    graph = _directed_star_with_unreachable_member()

    positions, info = compute_community_positions(graph, partition="circle", min_disc=2)

    at = {p["id"]: (p["x"], p["y"]) for p in positions}
    assert info == {"communities": 2, "discs": 2, "rim_communities": 0, "unassigned_nodes": 0}
    members_a = [n["key"] for n in graph["nodes"] if n["attributes"]["circle"] == "A"]
    assert len({at[k] for k in members_a}) == len(members_a), "two members share a spot"
    for key in UNREACHABLE:
        to_own, to_other = math.dist(at[key], at["hub"]), math.dist(at[key], at["m0"])
        assert to_own > 0, f"{key} is stacked on the hub"
        assert to_own < to_other, f"{key} sits nearer the other community's hub"


def test_community_layout_gives_every_member_a_finite_position():
    """A NaN coordinate renders as an invisible node and silently distorts any extent math."""
    graph = _directed_star_with_unreachable_member()

    positions, _ = compute_community_positions(graph, partition="circle", min_disc=2)

    assert {p["id"] for p in positions} >= UNREACHABLE
    for entry in positions:
        key, x, y = entry["id"], entry["x"], entry["y"]
        assert x == x and y == y, f"{key} has a NaN coordinate"
        assert abs(x) != float("inf") and abs(y) != float("inf"), f"{key} ran to infinity"


@pytest.mark.parametrize("failing", ["add", "write"])
async def test_a_failed_consensus_write_is_not_reported_as_a_column(failing, monkeypatch):
    """The two write responses used to be discarded.

    When the column could not be added, or the attribute write failed, the caller was still
    told `consensus_column` held the partition. Observed live: the write path was down and the
    tool reported success while the column was absent from every node.

    This runs the tool. It used to restate the tool's branch in the test body and assert on
    that copy, so it passed whatever the tool did.
    """
    rec = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    gephi_mcp.invalidate_graph_facts()
    refusal = {"success": False, "error": "the write path is down"}
    created = {"success": True}
    if failing == "add":
        rec.responses = plan([STABLE] * 2) + [dict(refusal)]
    else:
        rec.responses = plan([STABLE] * 2) + [created, created, created, dict(refusal)]

    out = json.loads(await gephi_mcp.gephi_community_stability(runs=2))

    assert out["success"] is True and out["mean_stability"] == 1.0, "the measurement stands"
    assert out["consensus_column"] is None
    assert "consensus_communities" not in out
    assert "core_column" not in out and "stability_column" not in out
    assert "could not be written" in out["consensus_write_failed"]
    assert out["consensus_write_detail"] == refusal
    assert gephi_mcp.LEDGER.receipt()["analyses"][-1]["consensus_column"] is None


async def test_a_consensus_write_that_succeeds_is_reported_as_the_column(monkeypatch):
    """The other side of the same branch, so the test above cannot pass on a tool that never
    reports a column at all."""
    rec = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    gephi_mcp.invalidate_graph_facts()
    rec.responses = plan([STABLE] * 2)

    out = json.loads(await gephi_mcp.gephi_community_stability(runs=2))

    assert out["consensus_column"] == "consensus_community"
    assert out["consensus_communities"] == len(out["consensus_groups"]) >= 1
    assert "consensus_write_failed" not in out and "consensus_write_detail" not in out
