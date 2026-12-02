"""Asking Gephi which system it runs on, for the WSL path rewrite.

The answer is asked for once and kept, since it cannot change while Gephi runs. A failed ask is
not kept: the path goes through as given this time, and the next call asks again, so one missed
health call at startup does not leave every later export written where the server never looks.
"""

from __future__ import annotations

import httpx

import gephi_mcp


def _gephi(monkeypatch, health_answers):
    """Serve /health from `health_answers` in turn (an exception is raised); record the rest."""
    sent, asked = [], []

    async def fake_request(self, method, url, params=None, json=None, headers=None):
        if url.endswith("/health"):
            asked.append(url)
            answer = health_answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(200, json=answer, request=httpx.Request(method, url))
        sent.append(json)
        return httpx.Response(200, json={"success": True}, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx.AsyncClient, "request", fake_request)
    return sent, asked


async def test_gephi_is_asked_for_its_system_once(monkeypatch):
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    sent, asked = _gephi(monkeypatch, [{"success": True, "os": "Windows 11"}])
    client = gephi_mcp.GephiClient("http://127.0.0.1:1")

    await client.request("POST", "/export/gexf", json_data={"file": "/tmp/a.gexf"})
    await client.request("POST", "/export/png", json_data={"file": "/mnt/c/maps/b.png"})

    assert sent == [{"file": "\\\\wsl$\\Ubuntu\\tmp\\a.gexf"}, {"file": "C:\\maps\\b.png"}]
    assert len(asked) == 1


async def test_a_failed_ask_leaves_the_path_alone_and_is_asked_again_next_time(monkeypatch):
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    sent, asked = _gephi(monkeypatch, [httpx.ConnectError("refused"),
                                       {"success": True, "os": "Windows 11"}])
    client = gephi_mcp.GephiClient("http://127.0.0.1:1")

    first = await client.request("POST", "/export/gexf", json_data={"file": "/tmp/a.gexf"})
    await client.request("POST", "/export/gexf", json_data={"file": "/tmp/b.gexf"})

    assert first == {"success": True}, "a failed system check failed the export itself"
    assert sent == [{"file": "/tmp/a.gexf"}, {"file": "\\\\wsl$\\Ubuntu\\tmp\\b.gexf"}]
    assert len(asked) == 2


async def test_a_gephi_that_does_not_name_its_system_is_not_treated_as_windows(monkeypatch):
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    sent, asked = _gephi(monkeypatch, [{"success": True}])  # plugins before the os field
    client = gephi_mcp.GephiClient("http://127.0.0.1:1")

    await client.request("POST", "/export/gexf", json_data={"file": "/tmp/a.gexf"})
    await client.request("POST", "/export/gexf", json_data={"file": "/tmp/b.gexf"})

    assert sent == [{"file": "/tmp/a.gexf"}, {"file": "/tmp/b.gexf"}]
    assert len(asked) == 1
