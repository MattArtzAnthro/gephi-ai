"""Where the figure's colour key comes from, and what happens when part of it cannot be read.

The key is built from the mappings recorded in the session plus the colours read back from the
graph. A swatch is only ever a colour some node carries: a group with no colour of its own gets
no swatch, a mapping whose colours cannot be read is listed without them, and a column named
twice (recorded and passed as partition_column) is keyed once.
"""

from __future__ import annotations

import math

import pytest
from PIL import Image
from test_export_figure_tool import BLUE, FakeGephi, _gexf, _nodes, _parsed, _render, figure

import gephi_mcp


@pytest.fixture
def gephi(monkeypatch):
    fake = FakeGephi(_nodes())
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake)
    gephi_mcp.LEDGER.reset()
    return fake


async def test_a_group_whose_nodes_carry_no_colour_gets_no_swatch(gephi, tmp_path, monkeypatch):
    """Gephi leaves the colour out of the export for a node it was never asked to colour. The
    parser's stand-in grey is not a colour the map assigns to that group, so it is not keyed."""
    document = _gexf(gephi.nodes).replace('<viz:color r="230" g="159" b="0"/>', "")
    original = gephi.__call__

    async def answer(method, endpoint, params=None, json_data=None, timeout=None):
        result = await original(method, endpoint, params, json_data, timeout)
        return {**result, "content": document} if endpoint == "/export/gexf" else result

    monkeypatch.setattr(gephi_mcp.gephi, "request", answer)

    out = await figure(file=str(tmp_path / "fig"), title="t", partition_column="side")

    assert out["success"], out
    assert out["channels"][0]["groups"] == {"left": "#0072b2"}


async def test_a_recorded_colouring_whose_colours_cannot_be_read_is_keyed_without_swatches(
        gephi, tmp_path):
    gephi.gexf_ok = False
    gephi_mcp.LEDGER.record("color_by_partition", column="side")

    out = await figure(file=str(tmp_path / "fig"), title="t")

    assert out["success"], out
    assert out["channels"] == [{"channel": "node colour", "column": "side"}]


async def test_a_column_both_recorded_and_named_is_keyed_once(gephi, tmp_path):
    gephi_mcp.LEDGER.record("color_by_partition", column="side",
                            groups={"left": "#111111", "right": "#222222"})

    out = await figure(file=str(tmp_path / "fig"), title="t", partition_column="side")

    assert out["success"], out
    assert [(c["channel"], c["column"]) for c in out["channels"]] == [("node colour", "side")]
    assert out["channels"][0]["groups"] == {"left": "#0072b2", "right": "#e69f00"}, (
        "the key shows the colours the nodes carry, not the ones recorded earlier")


async def test_a_figure_is_written_when_the_map_diagnostics_fail(gephi, tmp_path, monkeypatch):
    """The diagnostics are advice about the map. Their failing must not cost the figure, and must
    not leave an empty warnings list that reads as "checked, nothing found"."""
    def broken(*args, **kwargs):
        raise RuntimeError("diagnostics broke")

    monkeypatch.setattr(gephi_mcp.gephi_mcp_viewer, "analyze_graph", broken)

    out = await figure(file=str(tmp_path / "fig"), title="t", partition_column="side",
                       notes=["Placement within a side means nothing."])

    assert out["success"], out
    assert (tmp_path / "fig.pdf").exists() and (tmp_path / "fig.png").exists()
    assert "warnings" not in out


async def test_what_the_diagnostics_find_is_passed_on_as_map_warnings(gephi, tmp_path, monkeypatch):
    monkeypatch.setattr(gephi_mcp.gephi_mcp_viewer, "analyze_graph",
                        lambda *a, **k: {"warnings": ["labels overlap"]})

    out = await figure(file=str(tmp_path / "fig"), title="t", partition_column="side")

    assert out["warnings"] == ["map: labels overlap"]


def test_a_detail_column_whose_only_values_sit_on_unplaced_nodes_has_no_detail_page(tmp_path):
    """A crop box needs a position. A column carried only by nodes without a finite one gives no
    box, and the page is dropped with the column named."""
    nodes = _nodes()
    _render(nodes, tmp_path / "map.png")
    image = Image.open(tmp_path / "map.png")
    graph = _parsed(nodes)
    graph["nodes"].append({"key": "lost", "label": "lost", "x": math.nan, "y": math.nan,
                           "size": 4.0, "color": "rgb({},{},{})".format(*BLUE),
                           "attributes": {"region": "north"}})

    page, problem = gephi_mcp._detail_page(image, graph, "region")

    assert page is None
    assert problem == "Detail page skipped: column 'region' held no values."
