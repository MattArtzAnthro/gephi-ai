"""The numbers `gephi_visual_qa` reports, against plain definitions."""

import statistics

import pytest

import gephi_mcp_viewer


def sized(sizes: list[float]) -> dict:
    return {"nodes": [{"key": str(i), "size": s, "color": "#336699", "x": float(i), "y": 0.0,
                       "attributes": {}} for i, s in enumerate(sizes)],
            "edges": []}


def test_the_median_node_size_of_an_even_number_of_nodes_is_the_mean_of_the_middle_two():
    # Sizes 10, 10, 30, 30: the median is 20. Taking the upper of the two middle values
    # reported 30, the largest size on the map, as the typical one.
    report = gephi_mcp_viewer.analyze_graph(sized([10.0, 30.0, 10.0, 30.0]))
    assert report["sizes"]["median"] == 20.0


@pytest.mark.parametrize("count", range(1, 12))
def test_the_median_node_size_is_the_statistics_median(count):
    sizes = [float(10 + (7 * i) % 23) for i in range(count)]
    measured = gephi_mcp_viewer.analyze_graph(sized(sizes))["sizes"]["median"]
    assert measured == statistics.median(sizes)


# ── Whether a grouping matches the topology ──────────────────────────────────

def grouped(groups: list[str], ties: list[tuple[int, int]]) -> dict:
    return {"nodes": [{"key": str(i), "size": 10.0, "color": "#336699", "x": float(i), "y": 0.0,
                       "attributes": {"team": g}} for i, g in enumerate(groups)],
            "edges": [{"source": str(a), "target": str(b)} for a, b in ties]}


@pytest.mark.parametrize("ties", [[(0, 1), (1, 2), (2, 3)], [(0, 1)], [(i, j) for i in range(4)
                                                                     for j in range(i)]])
def test_a_column_with_one_group_cannot_be_judged_against_the_topology(ties):
    """With every node in one group every tie is inside it, and chance says the same: a
    within-group share of 100% against a baseline of 100%. That was reported as a "strong"
    match, for a column that tells no two nodes apart."""
    report = gephi_mcp_viewer.analyze_graph(grouped(["all"] * 4, ties), partition_column="team")

    part = report["partition"]
    assert (part["groups"], part["within_fraction"], part["random_baseline"]) == (1, 1.0, 1.0)
    assert part["ratio_vs_random"] == 1.0
    assert part["verdict"] == "undetermined"
    assert [w for w in report["warnings"] if "'team'" in w] == [
        "every node with a value in 'team' has the same one, so there are no groups to judge "
        "against the topology"]


def test_two_groups_that_keep_to_themselves_are_still_a_strong_match():
    ties = [(0, 1), (1, 2), (0, 2), (3, 4), (4, 5), (3, 5), (2, 3)]
    report = gephi_mcp_viewer.analyze_graph(grouped(["a"] * 3 + ["b"] * 3, ties),
                                            partition_column="team")

    part = report["partition"]
    # Six ties of seven inside a group, where two equal groups give one in two by chance.
    assert (part["within_fraction"], part["random_baseline"]) == (round(6 / 7, 3), 0.5)
    assert part["verdict"] == "strong"


def test_a_grouping_chance_alone_explains_is_not_a_strong_match():
    """Nine nodes in one group and one in another: chance alone puts 82% of ties inside a
    group. Eight ties in ten inside is fewer than chance, yet clearing the fixed 60% bar
    called the column a "strong" match to the topology."""
    ties = [(i, i + 1) for i in range(8)] + [(9, 0), (9, 1)]
    report = gephi_mcp_viewer.analyze_graph(grouped(["big"] * 9 + ["small"], ties),
                                            partition_column="team")

    part = report["partition"]
    assert (part["within_fraction"], part["random_baseline"], part["ratio_vs_random"]) == (
        0.8, 0.82, 0.98)
    assert part["verdict"] == "none"
