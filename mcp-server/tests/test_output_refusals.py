"""A file that cannot be written is reported as that, naming the path, by every tool that writes.

Two things go wrong with a destination: its folder cannot be made (something that is not a
folder sits on the way), or the file itself cannot be written (a folder already has its name).
For the files Gephi writes, the folder is checked before Gephi is asked, so Gephi does no work
whose result has nowhere to go. For the files this server writes, the failure is a result the
person can read instead of an exception.
"""

import json

import pytest
from test_export_creates_folders import GEPHI_WRITTEN, Recorder
from test_export_figure_tool import FakeGephi as FigureGephi
from test_export_figure_tool import _nodes
from test_web_map import EDGES, NODES, gexf
from test_web_map import FakeGephi as MapGephi

import gephi_mcp


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    gephi_mcp.LEDGER.reset()
    return r


@pytest.fixture
def blocked(tmp_path):
    """A path whose folder cannot be created: a file sits where the folder would go."""
    blocker = tmp_path / "taken"
    blocker.write_text("a file where the folder would go")
    return blocker / "sub"


def _refused_for_the_folder(result, target):
    assert result["success"] is False
    assert "Could not create the folder" in result["error"]
    assert str(target) in result["error"]


@pytest.mark.parametrize("tool,extra,name", GEPHI_WRITTEN)
async def test_a_folder_that_cannot_be_made_is_reported_before_gephi_is_asked(
        rec, blocked, tool, extra, name):
    target = blocked / name

    result = json.loads(await getattr(gephi_mcp, tool)(file=str(target), **extra))

    _refused_for_the_folder(result, target)
    assert rec.calls == [], "Gephi was asked to write into a folder that does not exist"


async def test_an_inline_gexf_export_needs_no_folder(rec):
    await gephi_mcp.gephi_export_gexf()

    assert rec.calls[0]["endpoint"] == "/export/gexf"
    assert "file" not in rec.calls[0]["json"]


async def test_a_legend_whose_folder_cannot_be_made_is_refused(rec, blocked):
    await gephi_mcp.gephi_color_by_partition(column="Modularity Class")
    target = blocked / "legend.svg"

    result = json.loads(await gephi_mcp.gephi_export_legend(file=str(target)))

    _refused_for_the_folder(result, target)


async def test_a_legend_that_cannot_be_written_names_the_path(rec, tmp_path):
    await gephi_mcp.gephi_color_by_partition(column="Modularity Class")
    target = tmp_path / "legend.svg"
    target.mkdir()

    result = json.loads(await gephi_mcp.gephi_export_legend(file=str(target)))

    assert result["success"] is False
    assert result["error"].startswith(f"Could not write {target}")
    assert "file" not in result


async def test_a_receipt_whose_folder_cannot_be_made_is_refused(rec, blocked):
    target = blocked / "receipt.json"

    result = json.loads(await gephi_mcp.gephi_session_receipt(file=str(target)))

    _refused_for_the_folder(result, target)


async def test_a_receipt_that_cannot_be_written_names_the_path(rec, tmp_path):
    target = tmp_path / "receipt.json"
    target.mkdir()

    result = json.loads(await gephi_mcp.gephi_session_receipt(file=str(target)))

    assert result["success"] is False
    assert result["error"].startswith(f"Could not write {target}")
    assert "file" not in result, "the receipt claimed a file it did not write"


async def test_a_receipt_asked_for_without_a_file_writes_none(rec, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    result = json.loads(await gephi_mcp.gephi_session_receipt())

    assert result["success"] is True
    assert "file" not in result
    assert list(tmp_path.iterdir()) == []


async def test_a_figure_whose_folder_cannot_be_made_is_refused_before_the_map_is_drawn(
        monkeypatch, blocked):
    fake = FigureGephi(_nodes())
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake)
    gephi_mcp.LEDGER.reset()
    target = blocked / "fig.pdf"

    result = json.loads(await gephi_mcp.gephi_export_figure(
        file=str(target), title="Two sides", partition_column="side"))

    _refused_for_the_folder(result, target)
    assert fake.calls == [], "Gephi rendered a map for a figure with nowhere to go"


async def test_a_figure_that_cannot_be_written_names_the_path(monkeypatch, tmp_path):
    fake = FigureGephi(_nodes())
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake)
    gephi_mcp.LEDGER.reset()
    (tmp_path / "fig.png").mkdir()  # the figure's first page goes to fig.png

    result = json.loads(await gephi_mcp.gephi_export_figure(
        file=str(tmp_path / "fig.pdf"), title="Two sides", partition_column="side"))

    assert result["success"] is False
    assert result["error"].startswith(f"Could not write {tmp_path / 'fig'}")
    assert "pdf" not in result and "png" not in result
    assert not (tmp_path / "fig.pdf").exists()


async def test_a_web_map_whose_folder_cannot_be_made_is_refused_and_not_on_the_receipt(
        monkeypatch, blocked):
    monkeypatch.setattr(gephi_mcp.gephi, "request", MapGephi(gexf(NODES, EDGES)))
    gephi_mcp.LEDGER.reset()
    target = blocked / "map.html"

    result = json.loads(await gephi_mcp.gephi_export_web_map(
        file=str(target), caption="Who works with whom; ForceAtlas2."))

    _refused_for_the_folder(result, target)
    assert gephi_mcp.LEDGER.receipt()["exports"] == []
