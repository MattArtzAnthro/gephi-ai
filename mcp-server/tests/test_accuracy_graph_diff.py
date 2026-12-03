"""`gephi_compare_workspaces` only calls a node unchanged when it has two numbers that are equal."""

import pytest

import graph_diff


def graph(values: dict) -> dict:
    return {"nodes": [{"key": key, "attributes": {"Score": value}}
                      for key, value in values.items()],
            "edges": []}


@pytest.mark.parametrize("before,after", [("NaN", "NaN"), ("NaN", "3.0"), ("3.0", "NaN"),
                                          (float("nan"), 2.0)])
def test_a_node_with_no_computed_value_is_not_reported_unchanged(before, after):
    # Gephi writes NaN where it could not compute a statistic for a node. NaN is neither above
    # nor below a number, so "a" used to be listed as unchanged, a reading of no movement for a
    # node that has no value to move.
    change = graph_diff.diff_graphs(graph({"a": before, "b": "1.0"}),
                                    graph({"a": after, "b": "1.0"}), compare="Score")["changed"]

    assert change["unchanged"] == ["b"]
    assert change["comparable"] == 1
    assert change["grew"] == [] and change["shrank"] == []


def test_equal_numbers_are_unchanged_and_infinite_ones_still_compare():
    change = graph_diff.diff_graphs(graph({"a": "2", "b": "inf", "c": "inf"}),
                                    graph({"a": "2.0", "b": "5", "c": "inf"}),
                                    compare="Score")["changed"]

    assert change["unchanged"] == ["a", "c"]
    assert [row["node"] for row in change["shrank"]] == ["b"]
    assert change["comparable"] == 3
