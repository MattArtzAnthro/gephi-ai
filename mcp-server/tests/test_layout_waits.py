"""How long the layout tools wait, and what they say when the wait runs out.

A synchronous layout polls Gephi until the layout stops; the computed layouts wait for their
Noverlap pass the same way. Each wait is bounded, so a layout that never reports finished ends the
call with what is known instead of holding the conversation. Sleeping is replaced, so no test
waits.
"""

import json

import pytest
from test_enrichment import GEXF_TEMPLATE
from test_layout_tools import FakeGephi, two_stars_gexf

import gephi_mcp


class NeverFinishes(FakeGephi):
    """A Gephi whose layout status always says running."""

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == "/layout/status":
            self.calls.append((endpoint, json_data))
            self.status_polls += 1
            return {"success": True, "running": True}
        return await super().__call__(method, endpoint, params, json_data, timeout)


@pytest.fixture
def sleeps(monkeypatch):
    waited = []

    async def no_wait(seconds):
        waited.append(seconds)

    monkeypatch.setattr(gephi_mcp.asyncio, "sleep", no_wait)
    gephi_mcp.LEDGER.reset()
    return waited


# ── gephi_run_layout(sync=True) ──────────────────────────────────────────

async def test_a_sync_layout_still_running_after_five_minutes_reports_a_timeout(monkeypatch, sleeps):
    fake = NeverFinishes(two_stars_gexf())
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake)

    out = json.loads(await gephi_mcp.gephi_run_layout("ForceAtlas 2", iterations=10**6, sync=True))

    assert out["status"] == "timeout"
    assert out["message"] == "Layout still running after 5 minutes"
    assert fake.status_polls == 300 and sum(sleeps) == 300
    assert "/export/gexf" not in fake.endpoints(), "positions were judged while the layout still ran"
    assert "layout_exploded" not in out


async def test_a_layout_that_timed_out_is_still_the_one_a_later_stop_ends(monkeypatch, sleeps):
    """The run is still going in Gephi, so the receipt has to mark it stopped when it is stopped."""
    monkeypatch.setattr(gephi_mcp.gephi, "request", NeverFinishes(two_stars_gexf()))
    await gephi_mcp.gephi_run_layout("ForceAtlas 2", iterations=10**6, sync=True)

    monkeypatch.setattr(gephi_mcp.gephi, "request", FakeGephi(two_stars_gexf()))
    await gephi_mcp.gephi_stop_layout()

    layout = gephi_mcp.LEDGER.receipt()["layout"]
    assert layout["stopped_before_finishing"] is True
    assert layout["iterations_requested"] == 10**6 and "iterations" not in layout


async def test_a_finished_layout_is_reported_when_its_positions_cannot_be_read_back(monkeypatch,
                                                                                    sleeps):
    """The explosion check is a courtesy on top of the layout. An export it cannot parse must not
    turn a layout that ran into a failure."""
    answers = [{"success": True}, {"running": False},
               {"success": True, "content": "<gexf><graph><nodes><node id='a'"}]

    async def gephi(method, endpoint, params=None, json_data=None, timeout=None):
        return answers.pop(0)

    monkeypatch.setattr(gephi_mcp.gephi, "request", gephi)

    out = json.loads(await gephi_mcp.gephi_run_layout("ForceAtlas 2", iterations=10, sync=True))

    assert out["success"] is True and out["status"] == "completed"
    assert "layout_exploded" not in out
    assert answers == [], "the positions were never asked for"


async def test_the_position_check_does_run_on_an_export_it_can_read(monkeypatch, sleeps):
    answers = [{"success": True}, {"running": False},
               {"success": True, "content": GEXF_TEMPLATE.format(ax="Infinity")}]

    async def gephi(method, endpoint, params=None, json_data=None, timeout=None):
        return answers.pop(0)

    monkeypatch.setattr(gephi_mcp.gephi, "request", gephi)

    out = json.loads(await gephi_mcp.gephi_run_layout("ForceAtlas 2", iterations=10, sync=True))

    assert out["layout_exploded"]["non_finite_nodes"] == 1


# ── The Noverlap pass of the computed layouts ────────────────────────────

LAYOUTS = [
    ("gephi_similarity_layout", {"projection": "spectral"}),
    ("gephi_community_layout", {"partition_column": "Modularity Class"}),
]


@pytest.mark.parametrize("tool,arguments", LAYOUTS)
async def test_the_layout_waits_for_noverlap_before_framing_the_graph(monkeypatch, sleeps, tool,
                                                                      arguments):
    fake = FakeGephi(two_stars_gexf())  # says running once, then finished
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake)

    out = json.loads(await getattr(gephi_mcp, tool)(**arguments))

    assert out["success"] is True
    assert ("/layout/run", {"algorithm": "noverlap", "iterations": 60}) in fake.calls
    assert fake.status_polls == 2 and sleeps == [0.5]
    order = fake.endpoints()
    assert order.index("/graph/nodes/positions") < order.index("/layout/run") < order.index(
        "/view/focus")


@pytest.mark.parametrize("tool,arguments", LAYOUTS)
async def test_a_noverlap_that_never_finishes_does_not_hold_the_tool(monkeypatch, sleeps, tool,
                                                                     arguments):
    fake = NeverFinishes(two_stars_gexf())
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake)

    out = json.loads(await getattr(gephi_mcp, tool)(**arguments))

    assert out["success"] is True and out["nodes_positioned"] == 26
    assert fake.status_polls == 120, "the wait is one minute of half-second polls"
    assert fake.endpoints()[-1] == "/view/focus"


@pytest.mark.parametrize("tool,arguments", LAYOUTS)
async def test_without_the_noverlap_pass_no_layout_is_started(monkeypatch, sleeps, tool, arguments):
    fake = FakeGephi(two_stars_gexf())
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake)

    out = json.loads(await getattr(gephi_mcp, tool)(finish_noverlap=False, **arguments))

    assert out["success"] is True
    assert "/layout/run" not in fake.endpoints() and "/layout/status" not in fake.endpoints()
    assert fake.endpoints()[-1] == "/view/focus"
    assert gephi_mcp.LEDGER.receipt()["layout"]["finish_noverlap"] is False


async def test_similarity_layout_passes_on_a_failed_export_and_moves_nothing(monkeypatch, sleeps):
    fake = FakeGephi(two_stars_gexf(), export_ok=False)
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake)

    out = json.loads(await gephi_mcp.gephi_similarity_layout())

    assert out == {"success": False, "error": "No project open"}
    assert fake.endpoints() == ["/export/gexf"]
