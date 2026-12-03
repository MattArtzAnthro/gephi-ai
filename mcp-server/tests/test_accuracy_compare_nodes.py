"""`gephi_compare_nodes` names the node with the larger value, or neither.

Its `higher` is read as a verdict ("she is more central than he is"), so a value that is not a
number on the number line must give no verdict at all.
"""

import json
import math

import pytest
from test_group_c_tools import Recorder

import gephi_mcp


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    return r


def node(key, value):
    return {"success": True, "node": {"id": key, "attributes": {"eigencentrality": value}}}


async def compare(rec, a, b):
    rec.responses = [node("a", a), node("b", b)]
    return json.loads(await gephi_mcp.gephi_compare_nodes("a", "b", "eigencentrality"))


@pytest.mark.parametrize("a,b,higher,difference", [
    (0.75, 0.25, "a", 0.5), (0.25, 0.75, "b", 0.5), (3, 3.0, None, 0.0), (-2, -5, "a", 3),
])
async def test_the_higher_node_is_the_one_with_the_larger_value(rec, a, b, higher, difference):
    out = await compare(rec, a, b)

    assert (out["higher"], out["difference"]) == (higher, difference)
    assert (out["a"], out["b"]) == (a, b)


@pytest.mark.parametrize("a,b", [(math.nan, 0.5), (0.5, math.nan), (math.nan, math.nan)])
async def test_a_value_that_is_not_a_number_gives_no_verdict(rec, a, b):
    """NaN is neither above nor below anything. Every comparison with it is false, which used
    to fall through to naming the second node as the higher one."""
    out = await compare(rec, a, b)

    assert out["success"] is False
    assert "higher" not in out
    assert "not a number (NaN)" in out["error"]


async def test_an_infinite_value_still_compares(rec):
    out = await compare(rec, math.inf, 7.0)

    assert out["higher"] == "a"


@pytest.mark.parametrize("a,b", [(True, False), (True, 0.5), (0.5, False)])
async def test_a_yes_or_no_column_gives_no_verdict(rec, a, b):
    """A boolean is a yes or no, not a measure: True counted as 1 named a node "higher" than one
    marked False, and higher than a node with a real score of 0.5."""
    out = await compare(rec, a, b)

    assert out["success"] is False
    assert out["error"] == f"metric 'eigencentrality' is not numeric (got {a!r}, {b!r})."
