"""What gephi_health_check says about versions, through the tool itself.

The freshness check has three outcomes and the tool's reply has to keep them apart: behind
(`update`, with how to update), checked and current (`up_to_date`), and could not check (neither,
so nothing is said about versions). A failed health call is passed on untouched, and the release
server is not asked about a Gephi that did not answer.
"""

import json

import pytest
from test_tools import Recorder

import gephi_mcp


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    monkeypatch.delenv("GEPHI_SKIP_UPDATE_CHECK", raising=False)
    monkeypatch.setattr(gephi_mcp, "_freshness_cache", {})
    monkeypatch.setattr(gephi_mcp, "__version__", "1.0.0")
    gephi_mcp.LEDGER.reset()
    return r


def releases(monkeypatch, latest=None, fails=False):
    """Stand in for the published version file; returns the list of URLs asked for."""
    asked = []

    class _Resp:
        def json(self):
            return latest

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            if fails:
                raise RuntimeError("no network")
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            asked.append(url)
            return _Resp()

    monkeypatch.setattr(gephi_mcp.httpx, "AsyncClient", _Client)
    return asked


HEALTH = {"success": True, "service": "Gephi AI API", "version": "1.2.0", "gephi_version": "0.11.4"}


async def test_an_install_that_is_behind_is_told_what_is_behind_and_how_to_update(rec, monkeypatch):
    releases(monkeypatch, {"server": "1.1.0", "nbm": "1.3.0"})
    rec.responses = [dict(HEALTH)]

    out = json.loads(await gephi_mcp.gephi_health_check())

    assert out["update"]["available"] is True
    assert {(b["installed"], b["latest"]) for b in out["update"]["behind"]} == {
        ("1.0.0", "1.1.0"), ("1.2.0", "1.3.0")}
    assert "claude plugin update" in out["update"]["how_to_update"]
    assert "up_to_date" not in out
    assert out["version"] == "1.2.0" and out["server_version"] == "1.0.0"


async def test_a_current_install_is_told_it_is_up_to_date(rec, monkeypatch):
    releases(monkeypatch, {"server": "1.0.0", "nbm": "1.2.0"})
    rec.responses = [dict(HEALTH)]

    out = json.loads(await gephi_mcp.gephi_health_check())

    assert out["up_to_date"] is True
    assert "update" not in out


async def test_when_the_release_server_cannot_be_reached_nothing_is_said_about_versions(
        rec, monkeypatch):
    releases(monkeypatch, fails=True)
    rec.responses = [dict(HEALTH)]

    out = json.loads(await gephi_mcp.gephi_health_check())

    assert out["success"] is True
    assert "update" not in out and "up_to_date" not in out
    assert out["server_version"] == "1.0.0"


async def test_opting_out_of_the_update_check_asks_nobody(rec, monkeypatch):
    asked = releases(monkeypatch, {"server": "9.0.0", "nbm": "9.0.0"})
    monkeypatch.setenv("GEPHI_SKIP_UPDATE_CHECK", "1")
    rec.responses = [dict(HEALTH)]

    out = json.loads(await gephi_mcp.gephi_health_check())

    assert asked == []
    assert "update" not in out and "up_to_date" not in out


async def test_a_gephi_that_did_not_answer_is_passed_on_and_no_release_is_looked_up(
        rec, monkeypatch):
    asked = releases(monkeypatch, {"server": "9.0.0", "nbm": "9.0.0"})
    failure = {"success": False, "error": "Cannot connect to Gephi at http://127.0.0.1:8080."}
    rec.responses = [dict(failure)]

    out = json.loads(await gephi_mcp.gephi_health_check())

    assert out == failure
    assert asked == []


async def test_a_server_run_from_source_says_so_in_place_of_a_version(rec, monkeypatch):
    """A blank version reads as though nobody asked. Both the health reply and the receipt, which
    is pasted into a methods section, name the reason instead."""
    releases(monkeypatch, {"server": "9.0.0", "nbm": "1.2.0"})
    monkeypatch.setattr(gephi_mcp, "__version__", None)
    rec.responses = [dict(HEALTH), dict(HEALTH)]

    health = json.loads(await gephi_mcp.gephi_health_check())
    receipt = json.loads(await gephi_mcp.gephi_session_receipt())

    assert health["server_version"] == "unknown (running from source)"
    assert health["up_to_date"] is True, "a server with no version was reported as behind"
    assert receipt["versions"] == {"server": "unknown (not an installed distribution)",
                                   "plugin": "1.2.0"}
