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
