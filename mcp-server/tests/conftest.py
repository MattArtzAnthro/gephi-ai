"""Shared test setup.

The caveat register is merged with this machine's probe verdicts (caveats.local.json, beside
the register and never committed). Tests read the shipped register alone, so a developer's local
probe run cannot make a test pass here and fail in CI, or the other way round. Tests that are
about the overlay point it at a file of their own.

Git's repository-locating variables are removed before any test runs. A git hook exports them
(the pre-commit gate runs this suite), and tests that start git in a temporary folder pass
os.environ through, so from a linked worktree they once committed fixtures into the worktree and
set core.bare=true on the real repository. test_git_env_isolation.py guards this.

The server remembers, between calls, which workspace the undo snapshot was copied from, which
layout run is still open, and the session record. Each test starts with none of them, so no test
inherits another's.

No test reaches the network. The health check asks GitHub for the latest published versions
unless GEPHI_SKIP_UPDATE_CHECK is set, so every test starts with it set, and a test about that
check unsets it and stands in for the HTTP client. Behind that, name lookups and connections to
anything but this machine are refused and counted, and a test that made one fails even when the
code under test swallowed the refusal (the version check does). test_no_network.py guards this.
A test marked @pytest.mark.network is left alone; it must gate itself on an opt-in variable.

No test sees this machine's nltk language data: CI installs none, and a test that quietly needed
it passed here and failed there.
"""

import contextlib
import os
import socket
import sys

import pytest

import stats_integrity

for _name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR",
              "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
              "GIT_CEILING_DIRECTORIES", "GIT_DISCOVERY_ACROSS_FILESYSTEM"):
    os.environ.pop(_name, None)


def _hide_nltk_data() -> list[str] | None:
    """Point nltk at an empty folder, so the suite sees the language data CI sees: none. A test
    that passed only because this machine has WordNet installed would fail in CI and pass here.
    Returns the paths nltk searched before, or None without nltk."""
    try:
        import nltk.data
    except ImportError:
        return None
    before = list(nltk.data.path)
    nltk.data.path[:] = [os.path.join(os.path.dirname(__file__), "no-nltk-data")]
    return before


NLTK_DATA_HIDDEN_FROM = _hide_nltk_data()


#: The lookup every test has replaced, kept so one test can check where it really points.
REAL_LOCAL_OVERLAY_PATH = stats_integrity.local_overlay_path


@pytest.fixture(autouse=True)
def _shipped_register_only(monkeypatch, tmp_path_factory):
    absent = tmp_path_factory.getbasetemp() / "no-local-overlay.json"
    monkeypatch.setattr(stats_integrity, "local_overlay_path", lambda: absent)
    monkeypatch.setattr(stats_integrity, "_register_cache", None)


class NetworkInTestsError(RuntimeError):
    """A test tried to look up or connect to a host other than this machine."""


def _is_this_machine(host) -> bool:
    if host is None or host == "":
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).lower()
    return host in ("localhost", "::1", "0.0.0.0", "::") or host.startswith("127.")  # noqa: S104


_PROXY_VARIABLES = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")


@contextlib.contextmanager
def no_network():
    """Refuse name lookups and connections that leave this machine, and fail on leaving the block
    if any were tried. Yields the list of attempts, which a test about the guard may clear."""
    attempts: list[str] = []
    real_getaddrinfo = socket.getaddrinfo
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def refuse(what: str):
        attempts.append(what)
        raise NetworkInTestsError(f"a test reached for the network: {what}")

    def getaddrinfo(host, *args, **kwargs):
        if not _is_this_machine(host):
            refuse(f"lookup of {host!r}")
        return real_getaddrinfo(host, *args, **kwargs)

    def _checked(address):
        # Unix sockets have a path for an address and never leave the machine.
        if isinstance(address, tuple) and address and not _is_this_machine(address[0]):
            refuse(f"connection to {address[0]!r}")

    def connect(self, address):
        _checked(address)
        return real_connect(self, address)

    def connect_ex(self, address):
        _checked(address)
        return real_connect_ex(self, address)

    # A proxy on this machine (a sandbox's, a corporate agent's) is a connection the guard allows,
    # and the proxy looks the name up, not this process, so a request through it is never seen.
    # httpx and urllib read these variables, case ignored, when they make a request.
    proxies = {name: os.environ.pop(name) for name in list(os.environ)
               if name.lower() in _PROXY_VARIABLES}

    socket.getaddrinfo = getaddrinfo
    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    try:
        yield attempts
    finally:
        socket.getaddrinfo = real_getaddrinfo
        socket.socket.connect = real_connect
        socket.socket.connect_ex = real_connect_ex
        os.environ.update(proxies)
    if attempts:
        pytest.fail("this test reached for the network: " + "; ".join(attempts), pytrace=False)


@pytest.fixture(autouse=True)
def _no_network(request, monkeypatch):
    monkeypatch.setenv("GEPHI_SKIP_UPDATE_CHECK", "1")
    if request.node.get_closest_marker("network") is not None:
        # A test that is about the network says so with @pytest.mark.network, and gates itself
        # on an opt-in variable (the real bundle build is one).
        yield []
        return
    with no_network() as attempts:
        yield attempts


@pytest.fixture(autouse=True)
def _no_memory_between_tests(monkeypatch):
    server = sys.modules.get("gephi_mcp")
    if server is not None:
        monkeypatch.setattr(server, "_undo_source", None)
        monkeypatch.setattr(server, "_open_layout", None)
        monkeypatch.setattr(server, "_stops_in_flight", 0)
        # The session record too. Ledger.reset() keeps the records of earlier graphs, by design,
        # so without this a test read sections another test (or an earlier run in the same
        # process, as under mutmut) had left behind.
        monkeypatch.setattr(server.LEDGER, "entries", [])
        monkeypatch.setattr(server.LEDGER, "earlier", [])
