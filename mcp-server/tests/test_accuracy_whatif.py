"""`gephi_whatif` reports a change as a change, however small."""

import networkx as nx
import pytest

import gephi_mcp
from gephi_mcp_viewer.profile import structural_profile


def profile_of(g: nx.Graph) -> dict:
    return structural_profile({"nodes": [{"key": str(n)} for n in g],
                               "edges": [{"source": str(u), "target": str(v)}
                                         for u, v in g.edges()],
                               "directed": False})


def test_one_tie_removed_from_a_large_graph_does_not_read_as_no_change_in_density():
    # 1,000 nodes: one tie is 2 / (1000 * 999) of density, about 0.000002. Rounded to four
    # decimals the delta read -0.0 beside a before and an after that differ.
    before = nx.gnm_random_graph(1000, 5000, seed=1)
    after = before.copy()
    after.remove_edge(*next(iter(after.edges())))

    row = {r["metric"]: r for r in gephi_mcp._diff_profiles(profile_of(before),
                                                           profile_of(after))}["density"]

    assert row["before"] != row["after"]
    assert row["delta"] == pytest.approx(-2 / (1000 * 999), rel=1e-3)
    assert row["delta"] != 0


def test_ordinary_deltas_keep_four_decimals_and_no_change_is_zero():
    rows = {r["metric"]: r for r in gephi_mcp._diff_profiles(
        {"density": 0.1, "clustering_coefficient": 0.25, "nodes": 10},
        {"density": 0.3, "clustering_coefficient": 0.25, "nodes": 9})}

    assert rows["density"]["delta"] == 0.2
    assert rows["clustering_coefficient"]["delta"] == 0.0
    assert rows["nodes"]["delta"] == -1
