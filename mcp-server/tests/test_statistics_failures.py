"""Statistics when a later step fails: the graph-type lookup, a repeated modularity run, the
read-back of a partition, the consensus columns, the partition restore, and the slow distances.

In each case a number was or was not measured, and the reply has to say which. A step that
fails after the measurement must not take the measurement with it; a step that fails before it
must not leave a result that looks measured.
"""

import asyncio
import json

import pytest
from test_community_stability_tool import (
    DETECT,
    HAD,
    HEALTH_0113,
    STABLE,
    STOPPED,
    Recorder,
    held,
    partition_writes,
    plan,
)
from test_enrichment import GEPHI_CLUSTERING, GEPHI_MODULARITY, GEXF_STAR

import gephi_mcp


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    gephi_mcp.invalidate_graph_facts()
    gephi_mcp.LEDGER.reset()
    return r


# ── The caveat layer's graph-type lookup ─────────────────────────────────

async def test_a_statistic_survives_a_graph_type_lookup_that_raises(rec, monkeypatch):
    """PageRank's caveat depends on whether the graph is directed. When that cannot be found
    out, the measurement is returned as Gephi gave it and the caveat stays quiet; and the
    lookup is tried again next time instead of being remembered as an answer."""
    lookups = []

    async def request(method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == "/graph/stats":
            lookups.append(endpoint)
            if len(lookups) == 1:
                raise RuntimeError("connection reset")
            return {"success": True, "graph_type": "undirected"}
        return {"success": True, "pagerank": "done"}

    monkeypatch.setattr(gephi_mcp.gephi, "request", request)

    first = json.loads(await gephi_mcp.gephi_compute_pagerank())
    second = json.loads(await gephi_mcp.gephi_compute_pagerank())

    assert first == {"success": True, "pagerank": "done"}
    assert "gephi-2191" in {c["id"] for c in second["caveats"]}
    assert len(lookups) == 2


# ── Modularity on a Gephi that can fail to converge ──────────────────────

async def test_a_repeat_that_fails_for_another_reason_is_passed_on_as_that_failure(rec):
    """The first run was stopped at its deadline and is repeated. The repeat failing outright is
    not non-convergence, so it is reported as it came, without a rerun count that would make it
    read as a result."""
    rec.health = HEALTH_0113
    failure = {"success": False, "error": "No project open"}
    rec.responses = [STOPPED, dict(failure)]

    out = json.loads(await gephi_mcp.gephi_compute_modularity())

    assert out == failure
    assert rec.endpoints().count("/statistics/modularity") == 2


# ── gephi_community_stability ────────────────────────────────────────────

async def test_a_partition_that_cannot_be_read_back_stops_the_analysis(rec):
    """Each run is read back from the graph. A failed read is not a partition, and going on would
    report stability over fewer runs than were asked for."""
    rec.nodes = held(HAD)
    rec.responses = plan([STABLE]) + [plan([STABLE])[0], {"success": False, "error": "Export failed"}]

    out = json.loads(await gephi_mcp.gephi_community_stability(runs=3))

    assert out["success"] is False and out["error"] == "Export failed"
    assert "mean_stability" not in out and "consensus_column" not in out
    assert rec.endpoints().count(DETECT) == 2, "runs went on after a read-back failed"
    assert dict(partition_writes(rec.calls)) == HAD, "the partition held before was not put back"
    assert "/graph/columns/add" not in rec.endpoints()


async def test_a_consensus_column_gephi_will_not_create_is_reported_not_claimed(rec):
    refusal = {"success": False, "error": "Invalid column name"}
    rec.responses = plan([STABLE] * 2) + [dict(refusal)]

    out = json.loads(await gephi_mcp.gephi_community_stability(runs=2, consensus_column="a b"))

    assert out["success"] is True, "the stability numbers were measured and still stand"
    assert out["mean_stability"] == 1.0
    assert out["consensus_column"] is None
    assert "could not be written" in out["consensus_write_failed"]
    assert out["consensus_write_detail"] == refusal
    assert "core_column" not in out and "stability_column" not in out
    assert gephi_mcp.LEDGER.receipt()["analyses"][-1]["consensus_column"] is None


async def test_consensus_values_gephi_will_not_write_are_reported_not_claimed(rec):
    refusal = {"success": False, "error": "Gephi is busy"}
    created = {"success": True}
    rec.responses = plan([STABLE] * 2) + [created, created, created, dict(refusal)]

    out = json.loads(await gephi_mcp.gephi_community_stability(runs=2))

    assert out["consensus_column"] is None
    assert out["consensus_write_detail"] == refusal
    assert out["distinct_partitions"] == 1


async def test_a_restore_that_does_not_finish_in_time_is_reported_as_not_restored(rec, monkeypatch):
    """Putting the partition back is bounded, so a Gephi that stops answering cannot hold the
    call for ever. Running out of time is a failed restore, never a silent one."""
    monkeypatch.setattr(gephi_mcp, "CLEANUP_TIMEOUT", 0.05)
    rec.nodes = held(HAD)
    rec.responses = plan([STABLE] * 2)

    async def request(method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == "/graph/nodes/attributes" and any(
                "modularity_class" in u["attributes"] for u in json_data["updates"]):
            await asyncio.sleep(30)
        return await rec(method, endpoint, params, json_data, timeout)

    monkeypatch.setattr(gephi_mcp.gephi, "request", request)

    out = json.loads(await gephi_mcp.gephi_community_stability(runs=2))

    assert "could not be put back" in out["modularity_class_restore_failed"]
    assert out["modularity_class_restore_detail"] == {
        "success": False, "error": "putting the partition back did not finish in time"}
    assert "modularity_class" not in out, "a restore that ran out of time was reported as done"
    assert out["mean_stability"] == 1.0


# ── gephi_profile_graph(include_slow=True) ───────────────────────────────

async def profile(rec, distance):
    rec.responses = [{"success": True, "content": GEXF_STAR},
                     dict(GEPHI_MODULARITY), dict(GEPHI_CLUSTERING), distance]
    return json.loads(await gephi_mcp.gephi_profile_graph(include_slow=True))


async def test_a_profile_whose_distances_failed_reports_the_rest_without_them(rec):
    out = await profile(rec, {"success": False, "error": "Gephi is busy"})

    assert "distance" not in out
    assert out["nodes"] > 0 and out["modularity"] == {"modularity": 0.55}
    assert out["clustering_coefficient"] == 0.5625


async def test_a_profile_reports_only_the_distances_gephi_returned(rec):
    out = await profile(rec, {"success": True, "diameter": 2.0})

    assert out["distance"] == {"diameter": 2.0}, "a distance Gephi did not report was filled in"


async def test_a_profile_without_the_slow_statistics_does_not_ask_for_distances(rec):
    rec.responses = [{"success": True, "content": GEXF_STAR},
                     dict(GEPHI_MODULARITY), dict(GEPHI_CLUSTERING)]

    out = json.loads(await gephi_mcp.gephi_profile_graph())

    assert "distance" not in out
    assert "/statistics/avg-path-length" not in rec.endpoints()
