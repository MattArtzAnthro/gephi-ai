"""The unit suite never touches the network.

tests/conftest.py refuses every name lookup and connection that leaves this machine and fails
the test that tried one. These tests prove the guard can fail: a refused attempt raises, an
attempt the code under test swallowed still fails the test, and the one known offender (the
health check's version lookup, which is fail-silent by design) is caught when nothing stands in
for it. Addresses are from the ranges reserved for documentation, in case the guard ever breaks.
"""

from __future__ import annotations

import os
import socket

import conftest
import pytest
from test_tools import Recorder

import gephi_mcp


def test_a_name_lookup_off_this_machine_is_refused(_no_network):
    with pytest.raises(conftest.NetworkInTestsError, match="lookup of 'raw.githubusercontent.com'"):
        socket.getaddrinfo("raw.githubusercontent.com", 443)
    assert _no_network == ["lookup of 'raw.githubusercontent.com'"]
    _no_network.clear()  # the attempt was the point of this test


@pytest.mark.parametrize("connect", ["connect", "connect_ex"])
def test_a_connection_off_this_machine_is_refused(_no_network, connect):
    with socket.socket() as s:
        s.settimeout(0.5)
        with pytest.raises(conftest.NetworkInTestsError, match="connection to '192.0.2.1'"):
            getattr(s, connect)(("192.0.2.1", 443))
    assert _no_network == ["connection to '192.0.2.1'"]
    _no_network.clear()


def test_create_connection_by_name_is_refused(_no_network):
    with pytest.raises(conftest.NetworkInTestsError):
        socket.create_connection(("example.invalid", 80), timeout=0.5)
    _no_network.clear()


def test_a_swallowed_attempt_still_fails_the_test():
    with pytest.raises(pytest.fail.Exception, match="reached for the network: lookup of 'example.invalid'"):
        with conftest.no_network():
            try:
                socket.getaddrinfo("example.invalid", 80)
            except Exception:  # noqa: S110  (the code under test swallowing the refusal)
                pass


def test_a_block_that_stays_on_this_machine_passes():
    with conftest.no_network() as attempts:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(8)
            port = listener.getsockname()[1]
            assert socket.getaddrinfo("localhost", port)
            for connect in ("connect", "connect_ex"):
                with socket.socket() as s:
                    assert getattr(s, connect)(("127.0.0.1", port)) in (None, 0)
    assert attempts == []


def test_the_guard_puts_the_socket_functions_back():
    before = (socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex)
    with conftest.no_network():
        assert socket.getaddrinfo is not before[0]
    assert (socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex) == before


def test_every_test_starts_with_the_version_lookup_switched_off():
    assert os.environ.get("GEPHI_SKIP_UPDATE_CHECK") == "1"


def _a_proxy_on_this_machine(monkeypatch):
    # A sandbox or a corporate agent puts a proxy on 127.0.0.1. httpx sends a request through it,
    # a connection the guard allows, and the proxy looks the name up, not this process: the guard
    # has to take the proxy away or it sees nothing. Nothing listens on the port.
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        proxy = f"http://127.0.0.1:{s.getsockname()[1]}"
    for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, proxy)
    return proxy


async def test_a_health_check_that_asks_github_for_versions_fails_its_test(monkeypatch):
    # The lookup is fail-silent, so the health check itself still succeeds; the guard is what
    # makes the attempt visible. Nothing stands in for the HTTP client here, on purpose.
    _a_proxy_on_this_machine(monkeypatch)
    monkeypatch.setattr(gephi_mcp.gephi, "request", Recorder())
    monkeypatch.setattr(gephi_mcp, "_freshness_cache", {})
    monkeypatch.delenv("GEPHI_SKIP_UPDATE_CHECK", raising=False)
    with pytest.raises(pytest.fail.Exception, match="raw.githubusercontent.com"):
        with conftest.no_network():
            out = await gephi_mcp.gephi_health_check()
            assert '"success": true' in out


async def test_the_health_check_asks_nobody_when_the_lookup_is_off(monkeypatch):
    monkeypatch.setattr(gephi_mcp.gephi, "request", Recorder())
    monkeypatch.setattr(gephi_mcp, "_freshness_cache", {})

    def no_client(*a, **k):
        raise AssertionError("the version lookup built an HTTP client")

    monkeypatch.setattr(gephi_mcp.httpx, "AsyncClient", no_client)
    out = await gephi_mcp.gephi_health_check()
    assert '"success": true' in out


def test_a_request_sent_through_a_proxy_on_this_machine_is_still_refused(monkeypatch):
    import httpx
    proxy = _a_proxy_on_this_machine(monkeypatch)
    with pytest.raises(pytest.fail.Exception, match="lookup of 'raw.githubusercontent.com'"):
        with conftest.no_network():
            with pytest.raises(conftest.NetworkInTestsError):
                httpx.get("https://raw.githubusercontent.com/x", timeout=2)
    assert os.environ["HTTPS_PROXY"] == proxy  # put back on leaving the block


@pytest.mark.network
def test_a_test_marked_network_may_reach_for_it(_no_network):
    # The guard is off: socket's own lookup is in place, and nothing is being counted.
    assert "no_network" not in socket.getaddrinfo.__qualname__
    assert _no_network == []


def test_an_unmarked_test_still_has_the_guard():
    assert "no_network" in socket.getaddrinfo.__qualname__
