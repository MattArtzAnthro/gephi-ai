"""Weighted structural-hole measures are shares of tie strength, so they need weights of zero or
more."""

import pytest

import brokerage


def build(ties: list[tuple[str, str, float]]):
    edges = [{"source": s, "target": t, "weight": w} for s, t, w in ties]
    return brokerage.build_graph(sorted({n for s, t, _ in ties for n in (s, t)}), edges, False)[0]


NEGATIVE = [("a", "b", 2.0), ("a", "c", -1.0), ("b", "c", 1.0), ("a", "d", 1.0)]


@pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf")])
def test_weighted_measures_refuse_a_weight_that_is_not_a_strength(bad):
    # Constraint is built from each contact's share of a node's tie strength. With a tie of -1
    # the shares no longer lie between 0 and 1 and the measure is not Burt's: the old code
    # returned a number for every node all the same.
    g = build([("a", "b", 2.0), ("a", "c", bad), ("b", "c", 1.0), ("a", "d", 1.0)])

    with pytest.raises(brokerage.BrokerageError, match="a to c|c to a") as refused:
        brokerage.holes(g, weighted=True)

    assert "weighted=false" in str(refused.value)


def test_the_same_graph_is_measured_unweighted():
    holes = brokerage.holes(build(NEGATIVE), weighted=False)

    assert holes["d"]["constraint"] == pytest.approx(1.0)
    assert holes["a"]["effective_size"] == pytest.approx(3 - 2 / 3)


def test_zero_weights_are_measured():
    g = build([("a", "b", 2.0), ("a", "c", 0.0), ("b", "c", 1.0)])

    assert brokerage.holes(g, weighted=True)["a"]["constraint"] is not None
