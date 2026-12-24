"""
Gephi MCP Server - Model Context Protocol server for controlling Gephi Desktop

This MCP server enables LLMs to interact with a running Gephi Desktop instance
through the Gephi MCP Plugin's HTTP API.

Each tool exposes typed parameters, so MCP clients receive a precise JSON schema
per tool (field names, types, and which are optional) rather than an opaque blob.

Claude Code Skill:
    This server is paired with a Claude Code skill that provides workflows,
    best practices, and visualization guidelines for using these tools.
    See: plugins/claude-code/skills/gephi/SKILL.md

Developed by Matt Artz (https://www.mattartz.me)
"""

import asyncio
import contextlib
import contextvars
import csv
import functools
import importlib.metadata
import json
import logging
import math
import os
import re
import ssl
import sys
import tempfile
import time
import weakref
from pathlib import Path
from typing import Annotated, Any, Literal

import anyio
import httpx
from mcp.server import CacheHint, MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

import brokerage
import chance
import gephi_mcp_viewer
import text_network
import web_map
from bipartite import (
    bipartite_positions,
    column_value,
    memberships,
    project_bipartite,
    set_aside_notes,
    split_modes,
)
from community_stability import consensus
from edge_sensitivity import SensitivityError
from edge_sensitivity import run as edge_sensitivity_run
from graph_diff import diff_graphs
from legend import legend_document
from partition_match import compare_partitions
from session_ledger import Ledger
from stats_integrity import (
    GraphFacts,
    caveats_for,
    mutates_graph,
    needs_graph_facts,
    replaces_graph,
)
from wsl_paths import windows_path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("gephi_mcp")

# Both are overridable via environment so the server can target a non-default
# Gephi host/port or a slower machine without code changes.
GEPHI_API_URL = os.environ.get("GEPHI_API_URL", "http://127.0.0.1:8080")
REQUEST_TIMEOUT = float(os.environ.get("GEPHI_REQUEST_TIMEOUT", "60.0"))
# Some statistics are O(n*m) (betweenness, average path length) or run an
# unbounded plugin algorithm (run_statistic). On large graphs these legitimately
# run well past the default timeout — the computation is fine, the client just
# needs to wait longer. These tools pass SLOW_REQUEST_TIMEOUT explicitly.
SLOW_REQUEST_TIMEOUT = float(os.environ.get("GEPHI_SLOW_TIMEOUT", "600.0"))
# Upper bound on removing a workspace copy and switching back after a call is cancelled or
# fails. The cleanup is a few quick workspace calls, so one ordinary request timeout covers it.
CLEANUP_TIMEOUT = REQUEST_TIMEOUT
# A workspace duplicate that timed out on the client side can still finish in Gephi later. The
# workspace list is then checked every DUPLICATE_POLL_INTERVAL seconds, for up to DUPLICATE_GRACE
# seconds, so a copy that appears late is removed instead of left behind.
DUPLICATE_GRACE = float(os.environ.get("GEPHI_DUPLICATE_GRACE", "30"))
DUPLICATE_POLL_INTERVAL = 1.0
# Each modularity run is sent with this deadline, after which the plugin stops it, so a run that
# outlasts it cannot hold the graph lock indefinitely. Plugins before 1.3.2 ignore the deadline.
MODULARITY_DEADLINE = float(os.environ.get("GEPHI_MODULARITY_DEADLINE", "45"))
# Before Gephi 0.11.4, modularity occasionally never converged (gephi#1630), so on those versions
# a stopped run is repeated, up to MODULARITY_ATTEMPTS runs in all. From 0.11.4 a stop means the
# deadline was too short for the graph, and repeating it would only wait it out again.
MODULARITY_ATTEMPTS = 2
MODULARITY_FIXED_IN = "0.11.4"
# Repeated runs on one graph (gephi_community_stability) tighten the deadline to 20 times the
# slowest run that finished, but never below this.
MODULARITY_MIN_DEADLINE = 5.0

# ── Undo snapshots ─────────────────────────────────────────────────────────
# A rolling one-level undo: before each destructive tool runs, the current
# workspace is duplicated into a "[undo] ..." workspace (then we switch straight
# back), so gephi_undo can restore the pre-operation graph. One snapshot exists
# at a time — taking a new one deletes the old — so memory stays bounded at
# roughly 2x the working graph.
AUTO_SNAPSHOT = os.environ.get("GEPHI_AUTO_SNAPSHOT", "1") != "0"
# Above this node count the automatic snapshot is skipped (duplicating a huge
# graph before every destructive call costs real time and memory). Manual
# gephi_snapshot ignores the cap — calling it is the explicit choice to pay.
SNAPSHOT_MAX_NODES = int(os.environ.get("GEPHI_SNAPSHOT_MAX_NODES", "200000"))
UNDO_PREFIX = "[undo] "
#: (snapshot workspace id, id of the workspace it was copied from) for the snapshot this server
#: took, or None. gephi_undo removes the source, which need not be the workspace on screen.
_undo_source: tuple[Any, Any] | None = None

# ── Version freshness (checked in health_check, once per plugin version) ──
try:
    # version() can RETURN None rather than raise when a site-packages directory holds
    # more than one dist-info for this package (an orphaned one from an earlier install
    # is enough). Treating a falsy return as "unknown" keeps a null out of the session
    # receipt, which is meant to be pasted into a methods section.
    # The distribution is "gephi-ai"; it was "gephi-mcp" before the rename. The import
    # module stays gephi_mcp, so do not "correct" this back to match the module name.
    __version__ = importlib.metadata.version("gephi-ai") or None
except Exception:  # running from source, not an installed dist
    __version__ = None  # source run: no version to compare, server-freshness check skips
# One canonical version file on main; a raw file is not GitHub-API-rate-limited.
LATEST_URL = ("https://raw.githubusercontent.com/MattArtzAnthro/gephi-ai/"
              "main/latest.json")
_freshness_cache: dict[str, Any] = {}  # checked once per plugin and Gephi version


def _semver(v: str) -> tuple[int, ...]:
    """The first three numbers in a version, a missing part read as 0 ("1" is 1.0.0); empty
    when the version holds no number it can read."""
    try:
        parts = [int(x) for x in re.findall(r"\d+", str(v))[:3]]
    except ValueError:  # more digits than Python will read as an int: cannot tell
        return ()
    return tuple(parts + [0] * (3 - len(parts))) if parts else ()


def _is_behind(installed: str | None, latest: str | None) -> bool:
    if not installed or not latest:
        return False
    have, want = _semver(installed), _semver(latest)
    # A version with no number in it cannot be compared, so it is not "behind": we cannot tell.
    return bool(have) and bool(want) and have < want


async def _check_freshness(health: dict[str, Any]) -> dict[str, Any] | None:
    """Compare the running server + Gephi plugin against the latest published
    versions. Fail-silent, 2s timeout, cached per plugin and Gephi version, opt-out via
    GEPHI_SKIP_UPDATE_CHECK. Returns an 'update' dict when something is behind."""
    if os.environ.get("GEPHI_SKIP_UPDATE_CHECK"):
        return None
    # Keyed by the Gephi plugin and Gephi versions, so a plugin updated mid-session is checked
    # again instead of reported as still behind.
    key = (health.get("version"), health.get("gephi_version"))
    if _freshness_cache.get("key") == key and "result" in _freshness_cache:
        return _freshness_cache["result"]
    result = None
    try:
        async with httpx.AsyncClient(timeout=2.0, verify=_tls_context()) as client:
            latest = (await client.get(LATEST_URL)).json()
        behind = []
        if _is_behind(__version__, latest.get("server")):
            behind.append({"component": "gephi-ai plugin + server",
                           "installed": __version__, "latest": latest["server"]})
        nbm = health.get("version")  # Gephi plugin version from /health
        # The Gephi the newest plugin needs. Gephi refuses to install a plugin built for a
        # newer Gephi, so an older Gephi has to be updated first.
        needs = latest.get("nbm_needs_gephi")
        gephi_version = health.get("gephi_version")  # plugins before 1.5.0 do not send it
        first = ""
        if _is_behind(nbm, latest.get("nbm")):
            entry = {"component": "Gephi Desktop plugin (.nbm)",
                     "installed": nbm, "latest": latest["nbm"]}
            if needs:
                entry["needs_gephi"] = needs
                if gephi_version and _is_behind(gephi_version, needs):
                    first = (f"Update Gephi to {needs} or newer first (this is Gephi "
                             f"{gephi_version}; download it from gephi.org), then the "
                             "plugin: Gephi will not install it on an older version. ")
                elif not gephi_version:
                    first = (f"The newest Gephi plugin needs Gephi {needs} or newer: check "
                             "Help > About in Gephi and update Gephi from gephi.org first "
                             "if it is older. ")
            behind.append(entry)
        if behind:
            result = {
                "available": True,
                "behind": behind,
                "how_to_update": first + (
                    "Claude Code: run `claude plugin update "
                    "gephi-network-analysis@gephi-ai`, then restart. "
                    "Claude Desktop: download the newest .mcpb from the Releases "
                    "page. Gephi plugin: in Gephi, open Tools > Plugins > Updates (or "
                    "Available Plugins), install Gephi AI, then restart Gephi; if Gephi does "
                    "not list the new version yet, install the newest .nbm from Releases via "
                    "Tools > Plugins > Downloaded."),
            }
        else:
            result = {"available": False}  # checked and current (distinct from None)
    except Exception:
        result = None  # check couldn't run (offline/error) — status unknown, stay silent
    _freshness_cache["key"] = key
    _freshness_cache["result"] = result
    return result

# tools/list and resources/list are static for the life of a release: 106 schemas
# (~77k chars) that a host can cache instead of re-fetching per session.
def _package_version() -> str:
    try:
        # See the note on __version__: this can return None instead of raising.
        return importlib.metadata.version("gephi-ai") or "0.0.0"
    except importlib.metadata.PackageNotFoundError:  # running from a bare checkout
        return "0.0.0"


# Parameters with a fixed set of values, as the plugin accepts them. As Literal types they reach
# the schema as an enum, so an agent sees the choices instead of guessing a spelling.
_Table = Literal["node", "edge"]
_ColumnType = Literal["string", "integer", "double", "float", "boolean", "long"]
_FilterAction = Literal["select", "visible", "new_workspace", "column"]
# /filter/combine accepts fewer actions than /filter/apply: it answers "visible" with
# "Unknown action: visible".
_CombineFilterAction = Literal["select", "new_workspace", "column"]
_ImportMode = Literal["new_workspace", "append"]

#: What any MCP host learns on connecting, for hosts without the plugin's skill (Codex, Gemini, a
#: bare uvx setup). The skill and its references carry the full practice.
_INSTRUCTIONS = """\
Gephi AI controls a running Gephi Desktop. Working rules:
1. Call gephi_health_check first. If it fails, ask the person to open Gephi with the Gephi AI
   plugin installed, and stop. Its renderer.state "stalled" and graph_lock_stats explain a frozen
   Gephi; one check is not proof of a hang.
2. Read before restyling: gephi_profile_graph, then ask what the nodes and ties are.
3. Compute before claiming: modularity_class, Degree and centrality columns exist only after
   their statistic has run.
4. Groups are not findings until tested: run gephi_community_stability before naming communities.
5. Never call a network scale-free or say it follows a power law; describe its hubs instead.
6. Back a claim with gephi_claim_record, which re-reads the cited values from the live graph.
7. Every exported map ships with a caption: the data, the layout and its settings, what size and
   colour encode, and what the map does not show.
8. Tools that clear, bulk-remove, merge, extract, or prune the graph (for example
   gephi_clear_graph, gephi_bulk_remove_nodes, gephi_merge_nodes, gephi_remove_isolates,
   gephi_filter_by_degree) take an undo snapshot; gephi_undo restores it. These do not:
   gephi_remove_node, gephi_remove_edge, and gephi_apply_filter or gephi_apply_filters with
   action="column", which writes a column. Call gephi_snapshot first if you may need to undo
   one of them. Say what a filter will remove before running it.
9. gephi_generate_graph makes model graphs for teaching and comparison, never data about the
   person's network.
"""

mcp = MCPServer(
    "gephi_mcp",
    instructions=_INSTRUCTIONS,
    version=_package_version(),
    cache_hints={
        "tools/list": CacheHint(ttl_ms=3_600_000, scope="public"),
        "resources/list": CacheHint(ttl_ms=3_600_000, scope="public"),
    },
)

# ==================== Tool annotations ====================
# Hints for hosts (confirmation prompts, read-only fast paths). Classified by
# effect on the Gephi workspace, not on the filesystem: exports write files but
# never change the graph, so they are neither read-only nor destructive.
#   read-only:   reads state, writes nothing to the graph
#   destructive: removes nodes/edges/workspaces or replaces the current graph
#                (each auto-snapshots first, so gephi_undo reverses it)
#   everything else: adds or restyles without removing (columns, colors, layout)
_READ_ONLY = {
    "gephi_health_check", "gephi_get_project_info", "gephi_list_workspaces",
    "gephi_query_nodes", "gephi_get_node", "gephi_query_edges",
    "gephi_get_graph_stats", "gephi_get_graph_type", "gephi_get_columns",
    "gephi_get_layout_status", "gephi_get_available_layouts",
    "gephi_get_layout_properties", "gephi_profile_graph", "gephi_list_statistics",
    "gephi_list_filters", "gephi_get_timeline", "gephi_column_value_frequencies",
    "gephi_detect_duplicates", "gephi_get_preview_settings", "gephi_get_perspective",
    "gephi_get_selection", "gephi_view_graph", "gephi_whatif", "gephi_compare_nodes",
    "gephi_compare_partitions", "gephi_edge_sensitivity", "gephi_group_mixing",
    "gephi_compare_to_random",
}
_DESTRUCTIVE = {
    "gephi_create_project", "gephi_open_project", "gephi_delete_workspace",
    "gephi_undo", "gephi_remove_node", "gephi_bulk_remove_nodes",
    "gephi_remove_edge", "gephi_filter_by_degree", "gephi_filter_by_edge_weight",
    "gephi_remove_isolates", "gephi_extract_ego_network",
    "gephi_extract_giant_component", "gephi_extract_backbone",
    "gephi_merge_nodes", "gephi_clear_graph", "gephi_reset_appearance",
    "gephi_reset_filters", "gephi_apply_filter", "gephi_apply_filters", "gephi_edit_column",
    "gephi_set_time_from_columns",
}
# Reaches beyond Gephi: the health check fetches latest.json from GitHub.
_OPEN_WORLD = {"gephi_health_check"}


def _annotations_for(name: str) -> ToolAnnotations:
    read_only = name in _READ_ONLY
    return ToolAnnotations(
        read_only_hint=read_only,
        destructive_hint=name in _DESTRUCTIVE,
        idempotent_hint=read_only,
        open_world_hint=name in _OPEN_WORLD,
    )


# Hosts send tool calls in parallel, and every call drives the same Gephi. The undo snapshot and
# gephi_whatif switch to a copy of the workspace while they work, so a change sent in between
# would land on a copy that is then deleted. Tools that change the graph therefore run one at a
# time under one tool lock. So do gephi_whatif and gephi_profile_graph, which are annotated
# read-only because the person's graph ends as it was, but which switch workspaces or write
# statistics columns. Read-only tools never take the tool lock, so a long layout never holds
# them up. So do gephi_session_receipt and gephi_claim_record, which only read from Gephi but are
# not annotated read-only because they can write a local file. Exports and gephi_visual_qa stay on
# the lock although they change nothing, because an image exported while a snapshot is on its
# copy could show the copy. Only the tools that switch workspaces (a what-if and
# gephi_compare_workspaces) hold reads back: they close a read gate for their whole call, so a
# read never sees another workspace. A tool function called from inside another one runs
# straight through, since its caller already holds the lock. gephi_stop_layout and
# gephi_stop_statistic take neither the lock nor the gate: they have to reach Gephi while the
# layout or statistic they stop holds the lock. asyncio primitives
# belong to the event loop they are first used in, so each running loop gets its own lock and
# gate.
_RUNS_ALONE_ANYWAY = {"gephi_whatif", "gephi_profile_graph"}
_READS_DESPITE_ANNOTATION = {"gephi_session_receipt", "gephi_claim_record"}
_NEVER_WAITS = {"gephi_stop_layout", "gephi_stop_statistic"}
_HOLDS_BACK_READS = {"gephi_whatif", "gephi_compare_workspaces"}
_TOOL_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary())
_READ_GATES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _ReadGate]" = (
    weakref.WeakKeyDictionary())
_HOLDS_TOOL_LOCK: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "gephi_holds_tool_lock", default=False)


def _runs_alone(name: str) -> bool:
    if name in _READS_DESPITE_ANNOTATION:
        return False
    return name not in _READ_ONLY or name in _RUNS_ALONE_ANYWAY


class _ReadGate:
    """Reads pass together while the gate is open; a what-if closes it and waits for the reads
    already inside. Leaving never awaits, so a cancelled read cannot stay counted."""

    def __init__(self) -> None:
        self.readers = 0
        self.open = asyncio.Event()
        self.open.set()
        self.idle = asyncio.Event()
        self.idle.set()

    async def read(self, fn, *args: Any, **kwargs: Any) -> Any:
        while not self.open.is_set():
            await self.open.wait()
        self.readers += 1
        self.idle.clear()
        try:
            return await fn(*args, **kwargs)
        finally:
            self.readers -= 1
            if self.readers == 0:
                self.idle.set()

    async def hold(self, fn, *args: Any, **kwargs: Any) -> Any:
        self.open.clear()
        try:
            while self.readers:
                await self.idle.wait()
            return await fn(*args, **kwargs)
        finally:
            self.open.set()


def _tool_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _TOOL_LOCKS.get(loop)
    if lock is None:
        lock = _TOOL_LOCKS[loop] = asyncio.Lock()
    return lock


def _read_gate() -> _ReadGate:
    loop = asyncio.get_running_loop()
    gate = _READ_GATES.get(loop)
    if gate is None:
        gate = _READ_GATES[loop] = _ReadGate()
    return gate


class _OffOriginalError(Exception):
    """A failed undo snapshot left Gephi on a workspace other than the person's own, or could
    not confirm which one is on screen, so the change that asked for the snapshot must not run."""


def _one_at_a_time(fn, holds_back_reads: bool = False):
    """Run the tool while holding the tool lock, and with the read gate closed when it is a
    what-if. functools.wraps keeps the signature and docstring, which the SDK reads to build the
    tool's listing."""
    @functools.wraps(fn)
    async def run_alone(*args: Any, **kwargs: Any) -> Any:
        if _HOLDS_TOOL_LOCK.get():
            return await fn(*args, **kwargs)
        async with _tool_lock():
            token = _HOLDS_TOOL_LOCK.set(True)
            try:
                if holds_back_reads:
                    return await _read_gate().hold(fn, *args, **kwargs)
                return await fn(*args, **kwargs)
            except _OffOriginalError as off:
                return fmt({"success": False, "error": str(off)})
            finally:
                _HOLDS_TOOL_LOCK.reset(token)
    return run_alone


def _through_read_gate(fn):
    """Run a read-only tool through the read gate. Called from inside a tool that holds the
    tool lock, it runs straight through, since that caller may be the what-if holding the gate."""
    @functools.wraps(fn)
    async def read(*args: Any, **kwargs: Any) -> Any:
        if _HOLDS_TOOL_LOCK.get():
            return await fn(*args, **kwargs)
        return await _read_gate().read(fn, *args, **kwargs)
    return read


def _tool(name: str, **kwargs: Any):
    """mcp.tool() with the annotation table applied, the tool lock for every tool that must run
    alone, and the read gate for the rest. Every tool registers through this so a new tool
    cannot ship unclassified."""
    register = mcp.tool(name=name, annotations=_annotations_for(name), **kwargs)

    def decorator(fn):
        if name in _NEVER_WAITS:
            return register(fn)
        if _runs_alone(name):
            return register(_one_at_a_time(fn, holds_back_reads=name in _HOLDS_BACK_READS))
        return register(_through_read_gate(fn))
    return decorator


# ==================== HTTP Client ====================

#: Set while this task makes workspace calls that are bookkeeping rather than a change of the
#: graph the person sees: the undo snapshot's duplicate and rename, and gephi_whatif's scratch
#: copy. GephiClient.request skips the methods-record reset while it is set. A context variable
#: belongs to one asyncio task, so a genuine graph replacement running in another tool call at
#: the same time still resets the record.
_WORKSPACE_BOOKKEEPING: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "gephi_workspace_bookkeeping", default=False)


@contextlib.contextmanager
def _workspace_bookkeeping():
    """Mark the calls made inside this block, in this task only, as workspace bookkeeping."""
    token = _WORKSPACE_BOOKKEEPING.set(True)
    try:
        yield
    finally:
        _WORKSPACE_BOOKKEEPING.reset(token)


TIMEOUT_ERROR = "Request timed out. The operation may still be running in Gephi."


def _timed_out(response: dict[str, Any]) -> bool:
    """True when GephiClient.request gave up waiting, so the call may still finish in Gephi."""
    return response.get("success") is False and response.get("error") == TIMEOUT_ERROR


async def _needs_plugin(minimum: tuple[int, ...], feature: str) -> dict[str, Any] | None:
    """A refusal when the Gephi plugin is older than `minimum`, else None.

    An older plugin ignores options it does not know: a dry run would delete for real with no
    undo snapshot, and a sort or cap would quietly not happen. A version that cannot be read is
    let through, since every plugin that lacks these options reports its version.
    """
    health = await gephi.request("GET", "/health")
    version = health.get("version") if isinstance(health, dict) else None
    try:
        found = tuple(int(part) for part in str(version).split(".")[:3])
    except ValueError:
        return None
    if found >= minimum:
        return None
    needed = ".".join(map(str, minimum))
    return {"success": False,
            "error": f"{feature} needs Gephi AI plugin {needed} or later; this Gephi has {version}. "
                     "Update the plugin (see gephi_health_check), or leave the option out."}


JSON_UTF8 = {"Content-Type": "application/json; charset=utf-8"}


#: How a methods record names the call that ended it, by endpoint prefix.
_GRAPH_CHANGES = (
    ("/import/", "a file was imported"),
    ("/workspace/switch", "another workspace was opened"),
    ("/workspace/new", "a new workspace was created"),
    ("/workspace/duplicate", "a workspace was duplicated"),
    ("/workspace/delete", "a workspace was deleted"),
    ("/project/", "a project was opened or created"),
    ("/graph/clear", "the graph was cleared"),
    ("/graph/generate", "a graph was generated"),
    ("/time/slice", "a time slice was taken"),
)


#: Why a record ends when a snapshot or what-if cannot confirm it returned to the original.
_OFF_ORIGINAL = "the original workspace could not be confirmed as the one on screen"


def _graph_change(endpoint: str) -> str:
    return next((text for prefix, text in _GRAPH_CHANGES if endpoint.startswith(prefix)), endpoint)


@functools.cache
def _tls_context() -> ssl.SSLContext:
    """The TLS settings every HTTP client here uses, built once.

    httpx builds them anew for each client, which reads the certificate bundle from disk and
    takes longer than a local request to Gephi does. A client is made per request, so that
    cost was paid on every tool call."""
    return httpx.create_ssl_context()


class GephiClient:
    def __init__(self, base_url: str = GEPHI_API_URL):
        self.base_url = base_url.rstrip("/")
        self.timeout = REQUEST_TIMEOUT
        self._gephi_os: str | None = None  # asked once, only when a path may need translating

    async def _gephi_on_windows(self) -> bool:
        if self._gephi_os is None:
            try:
                async with httpx.AsyncClient(timeout=5.0, verify=_tls_context()) as client:
                    health = (await client.request("GET", f"{self.base_url}/health")).json()
                self._gephi_os = str(health.get("os") or "")
            except Exception:
                return False  # not cached: ask again on the next path
        return self._gephi_os.startswith("Windows")

    async def _for_gephi(self, json_data: dict[str, Any] | None) -> dict[str, Any] | None:
        """Rewrite a "file" path for a Windows Gephi when this server runs under WSL."""
        distro = os.environ.get("WSL_DISTRO_NAME")
        path = (json_data or {}).get("file")
        if not distro or not isinstance(path, str) or not path.startswith("/"):
            return json_data
        if not await self._gephi_on_windows():
            return json_data
        return {**(json_data or {}), "file": windows_path(path, distro)}

    async def request(self, method: str, endpoint: str,
                      params: dict[str, Any] | None = None,
                      json_data: dict[str, Any] | None = None,
                      timeout: float | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{endpoint}"
        # Cached graph facts describe a particular graph. Any call that could change which graph
        # we are looking at, or its shape, retires them before it runs. The methods record starts
        # anew (keeping the old one as an earlier section) only for a real change of graph, not
        # for this task's workspace bookkeeping. It happens before the call, so a call that is
        # cancelled or times out after Gephi acted still leaves no stale record.
        if mutates_graph(method, endpoint):
            invalidate_graph_facts()
            if replaces_graph(method, endpoint) and not _WORKSPACE_BOOKKEEPING.get():
                LEDGER.start_new_graph(_graph_change(endpoint))
        try:
            json_data = await self._for_gephi(json_data)
            async with httpx.AsyncClient(timeout=timeout or self.timeout,
                                         verify=_tls_context()) as client:
                # Name the charset: Gephi's HTTP server decodes a body as US-ASCII when none is
                # given, which corrupted every non-ASCII id and label on older plugin builds.
                headers = JSON_UTF8 if json_data is not None else None
                response = await client.request(method=method, url=url, params=params,
                                                json=json_data, headers=headers)
                response.raise_for_status()
                return response.json()
        except asyncio.CancelledError:
            # The call was stopped from the chat. A statistic would keep computing in Gephi
            # with nobody waiting for it, so it is stopped there too.
            if runs_statistic(method, endpoint):
                task = asyncio.get_running_loop().create_task(self.stop_statistics())
                _BACKGROUND.add(task)
                task.add_done_callback(_BACKGROUND.discard)
            raise
        except httpx.ConnectError:
            return {"success": False, "error": f"Cannot connect to Gephi at {self.base_url}. Ensure Gephi is running with the MCP plugin installed."}
        except httpx.TimeoutException:
            return {"success": False, "error": TIMEOUT_ERROR}
        except httpx.HTTPStatusError as e:
            try:
                body = e.response.json()
            except Exception:
                body = None
            if isinstance(body, dict) and "success" in body:
                return body
            # Every plugin reply carries "success"; anything else is another program on the port.
            return {"success": False, "error": (
                f"HTTP {e.response.status_code}: {e.response.text[:200]}. Something other than "
                f"the Gephi plugin answered at {self.base_url}; if Gephi's API is on another "
                "port, set GEPHI_API_URL to it, for example http://127.0.0.1:8081.")}
        except Exception as e:
            return {"success": False, "error": f"Request failed: {str(e)}"}

    async def stop_statistics(self) -> dict[str, Any]:
        return await self.request("POST", "/statistics/stop", timeout=10)


def runs_statistic(method: str, endpoint: str) -> bool:
    """True for a request that starts a statistic in Gephi."""
    return (method == "POST" and endpoint.startswith("/statistics/")
            and endpoint not in ("/statistics/stop", "/statistics/available"))


#: Stop requests sent after a cancelled call, kept referenced until they finish.
_BACKGROUND: set[asyncio.Task[Any]] = set()

gephi = GephiClient()


# ==================== Helpers ====================

def fmt(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2)


def _make_output_folder(file: str) -> str | None:
    """Create the folder an output file goes into; return an error message, or None.

    Only for absolute paths: a relative one resolves against Gephi's working directory, not
    this server's, so creating it here could put the folder somewhere else entirely.
    """
    path = Path(file)
    if not path.is_absolute():
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return f"Could not create the folder for {file}: {exc}"
    return None


def _body(**kwargs: Any) -> dict[str, Any]:
    """Build a request body, dropping any keys whose value is None so the Gephi
    plugin's own defaults apply for omitted optional parameters."""
    return {k: v for k, v in kwargs.items() if v is not None}


# ── Undo snapshot machinery ────────────────────────────────────────────────
# The workspace API is index-based and indices shift whenever a workspace is
# added or deleted, so every step below re-resolves workspaces from a fresh
# /workspace/list (matching by the stable workspace id, or by the "[undo] "
# name prefix for the snapshot itself). Also: /workspace/duplicate switches the
# current workspace TO the copy, which is why a snapshot ends by switching back.

async def _workspaces() -> list[dict[str, Any]] | None:
    r = await gephi.request("GET", "/workspace/list")
    if isinstance(r, dict) and r.get("success") and isinstance(r.get("workspaces"), list):
        return r["workspaces"]
    return None


def _is_snapshot(w: dict[str, Any]) -> bool:
    return str(w.get("name", "")).startswith(UNDO_PREFIX)


def _index_of(wss: list[dict[str, Any]], workspace_id: Any) -> int | None:
    return next((i for i, w in enumerate(wss) if w.get("id") == workspace_id), None)


def _original_name(snapshot_name: str) -> str:
    """Recover the workspace's pre-snapshot name from '[undo] <name> (before <op>)'."""
    base = snapshot_name
    if base.startswith(UNDO_PREFIX):
        base = base[len(UNDO_PREFIX):]
    if " (before " in base and base.endswith(")"):
        base = base.rsplit(" (before ", 1)[0]
    return base


async def _snapshot_current_unguarded(op: str, enforce_cap: bool = False) -> dict[str, Any]:
    """Duplicate the current workspace into the rolling '[undo] ...' snapshot.

    Returns {"ok": True, "snapshot": name} or {"ok": False, "reason": ...}.
    Replaces any existing snapshot (deleted before duplicating, so peak memory
    stays bounded). enforce_cap applies SNAPSHOT_MAX_NODES (auto-snapshots
    only; manual snapshots pay whatever the graph costs).
    """
    global _undo_source
    wss = await _workspaces()
    if wss is None:
        return {"ok": False, "reason": "workspace list unavailable"}
    cur = next((w for w in wss if w.get("current")), None)
    if cur is None:
        return {"ok": False, "reason": "no current workspace"}
    if _is_snapshot(cur):
        return {"ok": False, "reason": "the current workspace is itself an undo "
                "snapshot; switch to a working workspace before snapshotting"}
    if enforce_cap and cur.get("node_count", 0) > SNAPSHOT_MAX_NODES:
        return {"ok": False, "reason": f"graph exceeds GEPHI_SNAPSHOT_MAX_NODES "
                f"({SNAPSHOT_MAX_NODES}); use gephi_snapshot to snapshot explicitly"}

    old_i = next((i for i, w in enumerate(wss) if _is_snapshot(w)), None)
    if old_i is not None:  # rolling: one snapshot at a time
        _undo_source = None
        await gephi.request("DELETE", "/workspace/delete", params={"index": str(old_i)})
        wss = await _workspaces()  # indices shifted
        if wss is None:
            return {"ok": False, "reason": "workspace list unavailable"}

    cur_i = _index_of(wss, cur.get("id"))
    if cur_i is None:
        return {"ok": False, "reason": "current workspace disappeared mid-snapshot"}
    before_ids = {w.get("id") for w in wss}
    dup: dict[str, Any] = {}
    try:
        dup = await gephi.request("POST", "/workspace/duplicate", json_data={"index": cur_i})
        if not dup.get("success", False):
            # A duplicate that failed on the client side, such as a timeout, can still have
            # completed in Gephi, so look for a copy to remove.
            return await _abandon_snapshot_copy(dup.get("error", "duplicate failed"),
                                                before_ids, cur, dup)
        return await _name_snapshot_copy(op, cur, before_ids, dup)
    except BaseException:
        # Cancelled, or failed unexpectedly, while a copy may exist. Remove it before the
        # exception goes on, so the person is not left on a copy.
        failure = sys.exc_info()[1]
        found = await _discard_new_copy(before_ids, cur, dup.get("workspace_id"),
                                        late=_timed_out(dup))
        if not found["on_original"]:
            LEDGER.start_new_graph(_OFF_ORIGINAL)
            if isinstance(failure, Exception):
                # A cancellation goes on as it is. Any other failure that leaves another
                # workspace on screen must reach the tool as a refusal, not as "no undo".
                raise _OffOriginalError(
                    f"The undo snapshot failed ({failure!r}) and Gephi could not be confirmed "
                    "back on your workspace, so nothing further was run. Check which workspace "
                    "is on screen with gephi_list_workspaces and switch to yours.") from failure
        raise


async def _name_snapshot_copy(op: str, cur: dict[str, Any], before_ids: set[Any],
                              dup: dict[str, Any]) -> dict[str, Any]:
    """Name the copy a successful duplicate made as the undo snapshot and switch back to the
    original. A copy exists from here on, so every failure removes it before reporting."""
    wss = await _workspaces()
    if wss is None:
        # _abandon_snapshot_copy lists the workspaces again, which is the one retry.
        return await _abandon_snapshot_copy("workspace list unavailable after duplicate",
                                            before_ids, cur, dup)
    reported = dup.get("workspace_id")
    if reported is not None:
        # The plugin's /workspace/duplicate reports the copy's id and opens the copy, so the
        # copy is the workspace with that id, it must be new, and it must now be current. If
        # not, some other workspace changed, and nothing else may be renamed in its place.
        copy_i = None
        if reported not in before_ids:
            copy_i = next((i for i, w in enumerate(wss)
                           if w.get("id") == reported and w.get("current")), None)
    else:
        # No id reported: take the workspace the duplicate switched to.
        copy_i = next((i for i, w in enumerate(wss)
                       if w.get("current") and w.get("id") != cur.get("id")), None)
    if copy_i is None:
        return await _abandon_snapshot_copy("duplicate did not switch to the copy",
                                            before_ids, cur, dup)
    snap_name = f"{UNDO_PREFIX}{cur['name']} (before {op})"
    rn = await gephi.request("POST", "/workspace/rename",
                             json_data={"index": copy_i, "name": snap_name})
    if not rn.get("success", False):
        # A copy without the "[undo] " name is not an undo point gephi_undo can find, so this
        # is a failed snapshot. Switch back and remove the unnamed copy rather than leave it.
        return await _abandon_snapshot_copy(
            f"could not name the undo copy ({rn.get('error', 'rename failed')})",
            before_ids, cur, dup)
    orig_i = _index_of(wss, cur.get("id"))
    sw = await gephi.request("POST", "/workspace/switch", json_data={"index": orig_i})
    if not sw.get("success", False):
        # The person would be left on the copy, so the snapshot is abandoned, not kept.
        return await _abandon_snapshot_copy("could not switch back to the original workspace",
                                            before_ids, cur, dup)
    global _undo_source
    _undo_source = (wss[copy_i].get("id"), cur.get("id"))
    return {"ok": True, "snapshot": snap_name}


def _new_copy_id(before_ids: set[Any], after: list[dict[str, Any]], orig_id: Any,
                 reported: Any) -> Any:
    """The id of the copy a duplicate made, or None when it cannot be told for certain.

    The plugin reports the copy's id, and when it does, only that workspace is the copy, and
    only if it was not there before the duplicate. The one workspace that was not there before
    is used only when no id was reported. Never returns the original's id or any workspace
    that existed before the duplicate."""
    if reported is not None:
        ids_after = {w.get("id") for w in after}
        valid = reported != orig_id and reported not in before_ids and reported in ids_after
        return reported if valid else None
    new = _new_ids(before_ids, after)
    if len(new) == 1 and new[0] != orig_id:
        return new[0]
    return None


def _new_ids(before_ids: set[Any], after: list[dict[str, Any]]) -> list[Any]:
    return [w.get("id") for w in after
            if w.get("id") is not None and w.get("id") not in before_ids]


async def _shielded(fn, *args):
    """Run a cleanup to the end even while the calling task is being cancelled, bounded by
    CLEANUP_TIMEOUT. Returns its result, or None when the bound ran out.

    The MCP SDK cancels a tool call through an anyio cancel scope, and that cancellation is
    level-triggered: every later await in the call is cancelled too. An anyio shielded scope
    lets the cleanup's own awaits run in this task, so its result can still decide what
    happens next. asyncio.shield would keep the cleanup running but give this task no way to
    wait for its result, because the wait itself would be cancelled."""
    result = None
    with anyio.CancelScope(shield=True):
        with anyio.move_on_after(CLEANUP_TIMEOUT):
            result = await fn(*args)
    return result


# Gephi names a duplicated workspace from its "Workspace.duplicated.name" message, which is
# "Copy of {0}" in English and translated in these locales (ProjectAPI Bundle*.properties).
_COPY_NAME_FORMS = ("Copy of {}", "Copiar de {}", "Copy de {}", "{} m\u00e1solata", "Copia di {}",
                    "{}\uc758 \ubcf5\uc0ac\ubcf8", "\u041a\u043e\u043f\u0456\u044f {}")


def _copy_name(orig: dict[str, Any]) -> str:
    return _COPY_NAME_FORMS[0].format(orig.get("name"))


_NOT_THE_COPY = "; a new workspace appeared that does not look like the copy; it was left, and "


def _looks_like_copy(w: dict[str, Any], orig: dict[str, Any]) -> bool:
    """True when a workspace carries the name Gephi gives a copy of `orig`, and the same node
    count when both counts are known."""
    if w.get("name") not in {form.format(orig.get("name")) for form in _COPY_NAME_FORMS}:
        return False
    counts = (w.get("node_count"), orig.get("node_count"))
    return None in counts or counts[0] == counts[1]


def _with_note(text: Any, note: str) -> str:
    """Join a message and a note that starts with "; ", without leaving ".;" between them."""
    text = str(text)
    return text.rstrip(".") + note if note else text


async def _discard_new_copy(before_ids: set[Any], orig: dict[str, Any],
                            reported: Any, late: bool = False) -> dict[str, Any]:
    """Remove the copy a duplicate made and return to the original workspace.

    The copy is deleted only by its own id, and only when that id is not the original's. When
    the copy cannot be told apart, nothing is deleted and the note says so. `late` is for a
    duplicate that timed out: with no reported id, the one new workspace is removed only when it
    also looks like the copy, since a person may have made it by hand meanwhile. Returns
    {"on_original": bool, "note": str}, where on_original is True only when the person is
    confirmed back on the original workspace."""
    may_remain = (f'a copy named like "{_copy_name(orig)}" may remain in Gephi\'s tab '
                  "bar; close it by hand")
    found = await _shielded(_discard_new_copy_unshielded, before_ids, orig, reported,
                            may_remain, late)
    if found is None:
        return {"on_original": False,
                "note": "; the cleanup did not finish in time, so " + may_remain}
    return found


async def _discard_new_copy_unshielded(before_ids: set[Any], orig: dict[str, Any],
                                       reported: Any, may_remain: str,
                                       late: bool = False) -> dict[str, Any]:
    orig_id = orig.get("id")
    wss = await _workspaces()
    if wss is None:
        return {"on_original": False,
                "note": "; the workspace list was unavailable, so " + may_remain}
    new = _new_ids(before_ids, wss)
    if late and reported is None and len(new) == 1:
        candidate = next(w for w in wss if w.get("id") == new[0])
        if not _looks_like_copy(candidate, orig):
            return {"on_original": _is_current(wss, orig_id),
                    "note": _NOT_THE_COPY + may_remain}
    copy_id = _new_copy_id(before_ids, wss, orig_id, reported)
    if copy_id is None:
        on_original = orig_id is not None and any(
            w.get("current") and w.get("id") == orig_id for w in wss)
        note = ""
        if new:
            note = (f"; {_count(len(new), 'new workspace')} appeared and none could be told "
                    "to be the copy, so none was removed; close any copy by hand")
        return {"on_original": on_original, "note": note}
    cleanup = await _cleanup_scratch(copy_id, orig_id)
    on_original = orig_id is not None and cleanup["returned_to_workspace_id"] == orig_id
    removed = cleanup["scratch_deleted"]
    unconfirmed = "which workspace is now current could not be confirmed"
    if cleanup["scratch_deleted"]:
        note = "" if on_original else "; the copy was removed, but " + unconfirmed
    else:
        note = "; a copy of the workspace was left in Gephi's tab bar"
        note += "; close it by hand" if on_original else ", and " + unconfirmed
    others = [i for i in new if i != copy_id]
    if others:
        note += (f"; {_count(len(others), 'other new workspace')} appeared and "
                 f"{'was' if len(others) == 1 else 'were'} left; close any copy by hand")
    return {"on_original": on_original, "note": note, "removed": removed}


async def _discard_late_copy(before_ids: set[Any], orig: dict[str, Any]) -> dict[str, Any]:
    """After a duplicate timed out, wait for the copy it may still make, then remove it.

    The workspace list is checked at once and then every DUPLICATE_POLL_INTERVAL seconds for up
    to DUPLICATE_GRACE seconds. As soon as a new workspace appears, _discard_new_copy removes it
    by id, but only when it is the one new workspace and it looks like the copy (name and node
    count), because a person may have made a workspace by hand meanwhile. A cancellation stops
    the polling and goes on to the caller, whose cleanup runs once. Returns what
    _discard_new_copy returns."""
    orig_id = orig.get("id")
    may_appear = (f'a copy named like "{_copy_name(orig)}" may still appear in Gephi\'s tab bar; '
                  "close it by hand")
    deadline = anyio.current_time() + DUPLICATE_GRACE
    while True:
        wss = await _workspaces()
        new = _new_ids(before_ids, wss) if wss is not None else []
        if wss is not None and len(new) == 1:
            candidate = next(w for w in wss if w.get("id") == new[0])
            if not _looks_like_copy(candidate, orig):
                return {"on_original": _is_current(wss, orig_id),
                        "note": _NOT_THE_COPY + may_appear}
        if new:
            found = await _discard_new_copy(before_ids, orig, new[0] if len(new) == 1 else None,
                                            late=True)
            if found.get("removed"):
                found = {**found, "note": "; the duplicate finished in Gephi after the timeout, "
                                          "and its copy was removed" + found["note"]}
            return found
        remaining = deadline - anyio.current_time()
        if remaining <= 0:
            break
        await anyio.sleep(min(DUPLICATE_POLL_INTERVAL, remaining))
    seen = ("no copy appeared" if wss is not None
            else "the workspace list could not be read")
    return {"on_original": wss is not None and _is_current(wss, orig_id),
            "note": f"; {seen} within {DUPLICATE_GRACE:g} s, but the duplicate may still finish "
                    "in Gephi, so " + may_appear}


def _is_current(wss: list[dict[str, Any]], workspace_id: Any) -> bool:
    return workspace_id is not None and any(
        w.get("current") and w.get("id") == workspace_id for w in wss)


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


async def _abandon_snapshot_copy(reason: str, before_ids: set[Any], cur: dict[str, Any],
                                 dup: dict[str, Any]) -> dict[str, Any]:
    """Report a failed snapshot after removing any copy and returning to the original. If the
    return cannot be confirmed, the methods record no longer describes the graph on screen."""
    if _timed_out(dup):
        found = await _discard_late_copy(before_ids, cur)
    else:
        found = await _discard_new_copy(before_ids, cur, dup.get("workspace_id"))
    if not found["on_original"]:
        LEDGER.start_new_graph(_OFF_ORIGINAL)
    return {"ok": False, "reason": _with_note(reason, found["note"]),
            "on_original": found["on_original"]}


async def _snapshot_current(op: str, enforce_cap: bool = False) -> dict[str, Any]:
    """Take the rolling undo snapshot without losing the methods record. The snapshot's
    workspace calls look like a graph change to GephiClient.request, but the graph the person
    is looking at is unchanged, so they run as bookkeeping and never reset the record."""
    with _workspace_bookkeeping():
        return await _snapshot_current_unguarded(op, enforce_cap)


async def _auto_snapshot(op: str) -> bool:
    """Best-effort rolling snapshot before a destructive op.

    A failed snapshot does not block the operation: its result reports
    undo_available: false. The one exception is a failure that left another workspace on
    screen, or could not confirm which is: that raises _OffOriginalError, which the tool wrapper
    turns into a refusal, because the change would land on a workspace nobody chose.
    """
    if not AUTO_SNAPSHOT:
        return False
    try:
        result = await _snapshot_current(op, enforce_cap=True)
    except _OffOriginalError as off:
        raise _OffOriginalError(f"{off} {op} was not run.") from off
    except Exception:
        logger.warning("the undo snapshot before %s failed; the result reports no undo", op,
                       exc_info=True)
        return False
    if result.get("on_original") is False:
        # The snapshot's copy may be the workspace on screen now. The change would land on
        # whatever is showing, with no undo, so it does not run.
        raise _OffOriginalError(
            f"The undo snapshot failed ({result.get('reason', 'unknown reason')}) and Gephi "
            f"could not be confirmed back on your workspace, so {op} was not run. Check which "
            "workspace is on screen with gephi_list_workspaces, switch to yours, and run it "
            "again.")
    return bool(result.get("ok"))


async def _snapshot_then(op: str, endpoint: str, body: dict[str, Any]) -> dict[str, Any]:
    """Run a change that Gephi may refuse, taking the undo snapshot only once Gephi has said
    it will go ahead. There is one rolling undo point, so a snapshot taken for a refused call
    would replace the one that undoes the previous change with a copy of the unchanged graph."""
    check = await gephi.request("POST", endpoint, json_data={**body, "check_only": True})
    if not check.get("success"):
        return check
    undo = await _auto_snapshot(op)
    return _with_undo(await gephi.request("POST", endpoint, json_data=body), undo)


def _with_undo(result: Any, undo_ok: bool) -> Any:
    if isinstance(result, dict):
        result["undo_available"] = undo_ok
    return result


# ==================== MCP Tools ====================

# ─── Health ───────────────────────────────────────────────────

@_tool(name="gephi_health_check")
async def gephi_health_check() -> str:
    """Check if Gephi Desktop is running and the MCP plugin is accessible.

    The response's graph_lock field is a wedge detector: "ok" is healthy; a
    persistent "busy" means Gephi's graph lock is unavailable and the app needs a
    full restart (known macOS renderer issue). graph_lock_stats gives the live
    lock counters: a nonzero "readers" while Gephi is idle means a leaked read
    hold (writes will fail until restart); "queued" > 0 for long means a writer
    is starving. From plugin 1.6.0, renderer.state reads Gephi's drawing:
    "ok"; "stalled" (frames still drawn but no graph update for 2 seconds, usually
    something holding the graph lock: the screen shows a frozen picture; read it
    with graph_lock_stats before calling it a hang); "not_drawing" (no frames, as
    in the Data Laboratory or a minimized window: not a fault by itself);
    "not_started" (the graph view has not been opened yet, so screenshots wait);
    "unknown" (the renderer could not be read).

    Also reports `server_version` (the MCP server) alongside `version` (the Gephi
    plugin), plus a freshness signal checked once per installed plugin: `update` when the
    install is behind the latest release (tell the user once, plainly, with the
    how_to_update step; when the newest Gephi plugin needs a newer Gephi, that step says to
    update Gephi first), or `up_to_date: true` when it is current. Neither appears
    if the check can't reach the network (then say nothing about versions).
    """
    health = await gephi.request("GET", "/health")
    if isinstance(health, dict) and health.get("success"):
        # Surface the MCP server version alongside the Gephi plugin version (the
        # response's "version" field) so what's installed is always visible, not
        # inferred from silence.
        health["server_version"] = __version__ or "unknown (running from source)"
        fresh = await _check_freshness(health)
        if fresh and fresh.get("available"):
            health["update"] = fresh          # something is behind
        elif fresh is not None:
            health["up_to_date"] = True       # checked and current
        # fresh is None -> couldn't check (offline/opt-out); say nothing
    return fmt(health)


# ─── Project ─────────────────────────────────────────────────

@_tool(name="gephi_create_project")
async def gephi_create_project(name: str = "New Project") -> str:
    """Create a new, empty Gephi project with one workspace.

    WARNING: this replaces the current project, DISCARDING any unsaved changes in it without
    prompting. If the current graph has work the person might want, gephi_save_project it (or
    confirm with them) first. To keep the current graph and start another beside it, use
    gephi_new_workspace.
    """
    global _undo_source
    _undo_source = None  # workspace ids belong to the project that is being replaced
    return fmt(await gephi.request("POST", "/project/new", json_data={"name": name}))

@_tool(name="gephi_open_project")
async def gephi_open_project(file: str) -> str:
    """Open an existing Gephi project file (.gephi). `file` is an absolute path.

    WARNING: this closes the current project first, DISCARDING any unsaved changes
    in it without prompting (unlike Gephi's own File > Open). If the current graph
    has unsaved work the person might want, `gephi_save_project` it (or confirm with
    them) BEFORE opening another file.

    It then loads and returns node_count/edge_count so you can confirm the graph came
    back (a 0 count means the file was empty). For a reversible experiment (a
    what-if, a teaching demo), prefer an in-memory undo
    over a save/reopen round-trip: `gephi_duplicate_workspace` a copy and run the
    destructive step on the copy, so "undo" is just switching back — instant, no disk.
    If you must snapshot to disk, `gephi_export_gexf` + `gephi_import_file` also
    round-trips reliably."""
    global _undo_source
    _undo_source = None  # workspace ids belong to the project that is being replaced
    return fmt(await gephi.request("POST", "/project/open", json_data={"file": file}))

@_tool(name="gephi_save_project")
async def gephi_save_project(file: str) -> str:
    """Save the current project, every workspace with its graph, layout and styling, to a .gephi
    file. `file` is the absolute destination path; a missing folder is created. Offer it
    early in long sessions, since opening or creating a project discards unsaved work.
    """
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    return fmt(await gephi.request("POST", "/project/save", json_data={"file": file}))

@_tool(name="gephi_get_project_info")
async def gephi_get_project_info() -> str:
    """Get the current project's state: whether one is open, the workspace on screen, and its node
    and edge counts and graph type. Use it to orient at the start of a session, after
    gephi_health_check.
    """
    return fmt(await gephi.request("GET", "/project/info"))


# ─── Workspace ────────────────────────────────────────────────

@_tool(name="gephi_new_workspace")
async def gephi_new_workspace() -> str:
    """Create a new, empty workspace in the current project and switch to it, keeping the other
    workspaces and their graphs. To start over entirely, gephi_create_project replaces the
    whole project instead.
    """
    return fmt(await gephi.request("POST", "/workspace/new"))

@_tool(name="gephi_list_workspaces")
async def gephi_list_workspaces() -> str:
    """List the workspaces in the current project with their names, node and edge counts, and
    which one is on screen. Each entry's `index` (zero-based position) is what the switch,
    delete, rename, duplicate and compare tools take; `id` is Gephi's own number, not an index
    (plugin 1.6.0+ returns `index`).
    """
    return fmt(await gephi.request("GET", "/workspace/list"))

async def _current_workspace_index() -> int | None:
    """Zero-based index of the workspace on screen, read from Gephi's own list, or None when the
    list cannot be read. A caller that gets None must assume the graph on screen may change."""
    listed = await gephi.request("GET", "/workspace/list")
    if not (isinstance(listed, dict) and listed.get("success")):
        return None
    return next((i for i, w in enumerate(listed.get("workspaces", []))
                 if isinstance(w, dict) and w.get("current")), None)


@_tool(name="gephi_switch_workspace")
async def gephi_switch_workspace(index: int) -> str:
    """Switch the view to the workspace at a zero-based index (see gephi_list_workspaces). Every
    later tool acts on that workspace's graph.
    """
    on_screen = await _current_workspace_index()
    if on_screen == index:
        # Already the workspace on screen: nothing changes, so the methods record stays.
        with _workspace_bookkeeping():
            return fmt(await gephi.request("POST", "/workspace/switch", json_data={"index": index}))
    return fmt(await gephi.request("POST", "/workspace/switch", json_data={"index": index}))

@_tool(name="gephi_delete_workspace")
async def gephi_delete_workspace(index: int) -> str:
    """Delete the workspace at a zero-based index (see gephi_list_workspaces) and its graph. It
    cannot be undone; gephi_undo does not restore a deleted workspace. Say which graph it holds
    before deleting one the person did not create in this session.
    """
    on_screen = await _current_workspace_index()
    if on_screen is not None and on_screen != index:
        # The graph on screen stays as it is, so the methods record stays too.
        with _workspace_bookkeeping():
            return fmt(await gephi.request("DELETE", "/workspace/delete",
                                           params={"index": str(index)}))
    return fmt(await gephi.request("DELETE", "/workspace/delete", params={"index": str(index)}))

@_tool(name="gephi_duplicate_workspace")
async def gephi_duplicate_workspace(index: int) -> str:
    """Duplicate the workspace at a zero-based index, copying its graph, statistics and appearance.
    An instant in-memory copy to try something risky on and switch back from; gephi_snapshot
    and gephi_undo do this automatically for one level of undo.
    """
    return fmt(await gephi.request("POST", "/workspace/duplicate", json_data={"index": index}))

@_tool(name="gephi_rename_workspace")
async def gephi_rename_workspace(index: int, name: str) -> str:
    """Rename the workspace at a zero-based index (see gephi_list_workspaces), for example after a
    filter or time slice made a new one. A workspace the person named is kept when an import
    or generated graph would otherwise tidy an empty one away.
    """
    return fmt(await gephi.request("POST", "/workspace/rename", json_data={"index": index, "name": name}))


# ─── Undo ─────────────────────────────────────────────────────

@_tool(name="gephi_snapshot")
async def gephi_snapshot(label: str = "") -> str:
    """Save an undo point: copy the current workspace so gephi_undo can restore it.

    The copy appears as a "[undo] ..." workspace in Gephi's tab bar and replaces
    any previous snapshot — one undo point exists at a time, so this is a
    one-level undo (no redo). Destructive tools (clear_graph, merge_nodes, the
    filter/extract family) already take this snapshot automatically before they
    run; call this explicitly before a risky sequence of SMALL edits (per-node
    removals, attribute rewrites) that aren't auto-snapshotted, or to move the
    undo point forward after work you want to keep.

    label: optional note recorded in the snapshot's name, e.g.
    label="manual cleanup" -> "[undo] MyGraph (before manual cleanup)".
    """
    result = await _snapshot_current(label or "snapshot", enforce_cap=False)
    if result.get("ok"):
        return fmt({"success": True, "snapshot": result["snapshot"],
                    "message": "Undo point saved. gephi_undo restores the graph to this state."})
    return fmt({"success": False, "error": result.get("reason", "snapshot failed")})


@_tool(name="gephi_undo")
async def gephi_undo() -> str:
    """Restore the graph to the last undo snapshot, discarding changes since.

    Switches to the "[undo] ..." snapshot workspace, deletes the modified
    workspace (the one the snapshot was copied from, whichever workspace is on screen; any
    other workspace is kept, and the result's `note` names it), and renames the snapshot
    back to its original name — so the graph
    (nodes, edges, attributes, positions, appearance) is exactly as it was when
    the snapshot was taken. One level only: after undoing there is no snapshot
    left until the next destructive tool (or gephi_snapshot) creates one, and
    there is no redo — to compare before/after instead of reverting, use
    gephi_whatif or duplicate the workspace yourself before editing.

    Errors with "nothing to undo" if no snapshot exists (none taken yet, already
    undone, or the graph was above GEPHI_SNAPSHOT_MAX_NODES when the destructive
    tool ran — its result would have said undo_available: false).
    """
    wss = await _workspaces()
    if wss is None:
        return fmt({"success": False, "error": "workspace list unavailable"})
    snap = next((w for w in wss if _is_snapshot(w)), None)
    if snap is None:
        return fmt({"success": False, "error":
                    "Nothing to undo: no undo snapshot exists. Snapshots are taken "
                    "automatically before destructive tools, or explicitly with "
                    "gephi_snapshot."})
    global _undo_source
    restored = _original_name(str(snap.get("name", "")))
    cur = next((w for w in wss if w.get("current")), None)
    # The workspace to remove is the one the snapshot was copied from. This server remembers
    # it for the snapshot it took. For a snapshot it has no memory of (taken before a restart),
    # the workspace on screen is removed only when it carries the name the snapshot was taken
    # under; a workspace of another name is some other graph and is kept.
    known = _undo_source is not None and _undo_source[0] == snap.get("id")
    if known:
        changed_id = _undo_source[1] if _undo_source else None
    elif cur is not None and cur.get("name") == restored:
        changed_id = cur.get("id")
    else:
        changed_id = None
    note = None
    if cur is not None and cur.get("id") not in (changed_id, snap.get("id")):
        note = (f'The workspace that was on screen, "{cur.get("name")}", is not the one the '
                "snapshot was taken from, so it was kept.")
        if not known:
            note += (f' If a changed workspace named "{restored}" is still open, it was not '
                     "removed; delete it by hand once you have checked it.")

    if cur is not None and cur.get("id") == snap.get("id"):
        # Already sitting on the snapshot (e.g. the person switched to it by hand): give it
        # back its working name, then remove the changed workspace when this server knows
        # which one it is.
        snap_i = _index_of(wss, snap.get("id"))
        rn = await gephi.request("POST", "/workspace/rename",
                                 json_data={"index": snap_i, "name": restored})
        if not rn.get("success", False):
            return fmt(rn)
        _undo_source = None
        if known and changed_id is not None:
            fresh = await _workspaces()
            damaged_i = _index_of(fresh, changed_id) if fresh is not None else None
            if damaged_i is not None:
                await gephi.request("DELETE", "/workspace/delete",
                                    params={"index": str(damaged_i)})
        else:
            note = (f'If a changed workspace named "{restored}" is still open, it was not '
                    "removed; delete it by hand once you have checked it.")
        return fmt(_body(success=True, restored=restored, node_count=snap.get("node_count"),
                         edge_count=snap.get("edge_count"), note=note))

    snap_i = _index_of(wss, snap.get("id"))
    sw = await gephi.request("POST", "/workspace/switch", json_data={"index": snap_i})
    if not sw.get("success", False):
        return fmt(sw)
    if changed_id is not None:
        fresh = await _workspaces()  # indices may differ from the first list
        if fresh is not None:
            damaged_i = _index_of(fresh, changed_id)
            if damaged_i is not None:
                await gephi.request("DELETE", "/workspace/delete",
                                    params={"index": str(damaged_i)})
    fresh = await _workspaces()
    if fresh is None:
        return fmt({"success": False, "error": "workspace list unavailable after undo"})
    snap_i = _index_of(fresh, snap.get("id"))
    if snap_i is None:
        return fmt({"success": False, "error": "snapshot workspace lost during undo"})
    rn = await gephi.request("POST", "/workspace/rename",
                             json_data={"index": snap_i, "name": restored})
    if not rn.get("success", False):
        return fmt(rn)
    entry = fresh[snap_i]
    _undo_source = None
    return fmt(_body(success=True, restored=restored, node_count=entry.get("node_count"),
                     edge_count=entry.get("edge_count"), note=note))


# ─── Nodes ────────────────────────────────────────────────────

@_tool(name="gephi_add_node")
async def gephi_add_node(id: str, label: str | None = None,
                         attributes: dict[str, Any] | None = None) -> str:
    """Add a single node. Placed at a random position; run a layout to reposition.

    attributes: optional {column: value} map; columns are created automatically.
    """
    return fmt(await gephi.request("POST", "/graph/node/add",
                                   json_data=_body(id=id, label=label, attributes=attributes)))

@_tool(name="gephi_add_nodes")
async def gephi_add_nodes(nodes: list[dict[str, Any]]) -> str:
    """Add multiple nodes in one batch (efficient for large graphs).

    Each node: {id: str, label?: str, attributes?: {column: value}}.
    Duplicate IDs are skipped; per-node attributes are applied.
    """
    return fmt(await gephi.request("POST", "/graph/nodes/add", json_data={"nodes": nodes}))

@_tool(name="gephi_remove_node")
async def gephi_remove_node(id: str) -> str:
    """Remove a node and all its connected edges. Destructive.

    Single-node removals are NOT auto-snapshotted (a snapshot per node would
    thrash on bulk cleanups) — call gephi_snapshot first if this might need
    undoing, or use gephi_bulk_remove_nodes, which is.
    """
    return fmt(await gephi.request("DELETE", f"/graph/node/{id}"))

@_tool(name="gephi_bulk_remove_nodes")
async def gephi_bulk_remove_nodes(ids: list[str]) -> str:
    """Remove multiple nodes (and their edges) by ID. Destructive; an undo
    snapshot is taken automatically first (gephi_undo reverses it)."""
    undo = await _auto_snapshot("bulk_remove_nodes")
    return fmt(_with_undo(await gephi.request("POST", "/graph/nodes/remove",
                                              json_data={"ids": ids}), undo))

@_tool(name="gephi_query_nodes")
async def gephi_query_nodes(limit: int = 100, offset: int = 0, column: str | None = None,
                            value: str | None = None, contains: str | None = None,
                            min: float | None = None, max: float | None = None,
                            sort_by: str | None = None, descending: bool = True,
                            columns: list[str] | None = None) -> str:
    """List nodes with their attributes, positions, sizes, colors, and computed
    metrics, paginated. Use it to read values (a centrality column, a community
    id, a label) for many nodes at once; gephi_get_node reads one.

    To find nodes by value, name a `column` (its id or its title, e.g. "label",
    "modularity_class", "Country") and one or more of: `value` (the whole value;
    text ignores case, numbers compare by value), `contains` (part of the text),
    `min` / `max` (a numeric range, inclusive). Only matching nodes are listed,
    and `matches` counts all of them, not just this page. Example: every node in
    community 3 is column="modularity_class", value="3".

    To rank, pass `sort_by` (a column id or title, or "degree"): nodes are ordered
    largest first (descending=False for smallest first) before paging, so limit=10
    is the top ten of the whole graph. Nodes without a value come last. Pass
    `columns` to return only those attributes (plus id, label and degree), which
    keeps long listings small: sort_by="pageranks", columns=["pageranks"], limit=10."""
    if sort_by is not None or columns:
        refused = await _needs_plugin((1, 4, 0), "Sorting or choosing columns")
        if refused:
            return fmt(refused)
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    for key, val in (("column", column), ("value", value), ("contains", contains),
                     ("min", min), ("max", max), ("sort_by", sort_by)):
        if val is not None:
            params[key] = val
    if sort_by is not None:
        params["descending"] = "true" if descending else "false"
    if columns:
        params["columns"] = ",".join(columns)
    return fmt(await gephi.request("GET", "/graph/nodes", params=params))

@_tool(name="gephi_get_node")
async def gephi_get_node(id: str) -> str:
    """Get full details for a single node: id, label, x/y, size, color, and attributes."""
    return fmt(await gephi.request("GET", f"/graph/node/get/{id}"))

@_tool(name="gephi_set_node_label")
async def gephi_set_node_label(id: str, label: str) -> str:
    """Set or change the label of one node, by id: the text shown in the view and exports when
    labels are on. To name whole groups on a map, gephi_label_clusters places one label per
    cluster.
    """
    return fmt(await gephi.request("POST", "/graph/node/label", json_data={"id": id, "label": label}))

@_tool(name="gephi_set_node_position")
async def gephi_set_node_position(id: str, x: float, y: float) -> str:
    """Move one node to an X/Y position, by id. For many nodes, gephi_batch_set_positions is one
    call; a layout algorithm (gephi_run_layout) is usually the better way to place a graph.
    """
    return fmt(await gephi.request("POST", "/graph/node/position", json_data={"id": id, "x": x, "y": y}))

@_tool(name="gephi_batch_set_positions")
async def gephi_batch_set_positions(positions: list[dict[str, Any]]) -> str:
    """Set positions of multiple nodes at once. Each entry: {id: str, x: float, y: float}."""
    return fmt(await gephi.request("POST", "/graph/nodes/positions", json_data={"positions": positions}))


# ─── Edges ────────────────────────────────────────────────────

@_tool(name="gephi_add_edge")
async def gephi_add_edge(source: str, target: str, weight: float = 1.0, directed: bool = True,
                         edge_type: str | None = None) -> str:
    """Add an edge between two existing nodes.

    edge_type: an optional relationship-type label. Normally a pair of nodes can
    hold only one edge; giving a type lets the same pair carry several parallel
    edges of different types (e.g. a "cites" edge and a "coauthor" edge between
    the same two authors) — a multiplex/multilayer graph. A second edge of the
    SAME type between the same pair is still rejected as a duplicate. Omit it for
    ordinary single-edge behavior.
    """
    return fmt(await gephi.request("POST", "/graph/edge/add",
                                   json_data=_body(source=source, target=target,
                                                   weight=weight, directed=directed,
                                                   edge_type=edge_type)))

@_tool(name="gephi_add_edges")
async def gephi_add_edges(edges: list[dict[str, Any]]) -> str:
    """Add multiple edges in one batch.

    Each edge: {source: str, target: str, weight?: float, directed?: bool,
    label?: str, edge_type?: str, attributes?: {column: value}}. Edges
    referencing missing nodes, or duplicates, are skipped. `edge_type` gives the
    pair a named relationship type so several parallel typed edges can coexist
    between the same two nodes (multiplex graph); a duplicate is only skipped
    within the same type.
    """
    return fmt(await gephi.request("POST", "/graph/edges/add", json_data={"edges": edges}))

@_tool(name="gephi_remove_edge")
async def gephi_remove_edge(source: str, target: str) -> str:
    """Remove the edge between two nodes (by id). Not covered by the automatic undo snapshot: take
    gephi_snapshot first if the person may want it back. To hide edges rather than delete
    them, use a filter such as gephi_filter_by_edge_weight.
    """
    return fmt(await gephi.request("POST", "/graph/edge/remove",
                                   json_data={"source": source, "target": target}))

@_tool(name="gephi_set_edge_weight")
async def gephi_set_edge_weight(source: str, target: str, weight: float) -> str:
    """Set the weight of one edge, by its source and target ids. Weights feed weighted statistics,
    the edge-weight filter and thickness by weight; say what the weight means (strength,
    distance, count) when reporting them.
    """
    return fmt(await gephi.request("POST", "/graph/edge/weight",
                                   json_data={"source": source, "target": target, "weight": weight}))

@_tool(name="gephi_set_edge_label")
async def gephi_set_edge_label(source: str, target: str, label: str) -> str:
    """Set or change the label of one edge, by its source and target ids. Labels show in the view
    and exports when edge labels are on in the preview settings.
    """
    return fmt(await gephi.request("POST", "/graph/edge/label",
                                   json_data={"source": source, "target": target, "label": label}))

@_tool(name="gephi_query_edges")
async def gephi_query_edges(limit: int = 100, offset: int = 0) -> str:
    """List edges with source, target, weight, direction, and attributes,
    paginated. Use it to read relationship values for many edges at once."""
    return fmt(await gephi.request("GET", "/graph/edges", params={"limit": limit, "offset": offset}))


# ─── Graph Stats & Type ──────────────────────────────────────

@_tool(name="gephi_get_graph_stats")
async def gephi_get_graph_stats() -> str:
    """Get the graph's basic numbers: node count, edge count, density, average degree and whether
    it is directed. Cheap. On a directed graph density counts ordered pairs, edges / (n(n-1)), and
    average degree is edges per node, as Gephi's own statistics do (plugin 1.6.0+). For the full
    first reading (degree spread, components, clustering, weights) use gephi_profile_graph.
    """
    return fmt(await gephi.request("GET", "/graph/stats"))

@_tool(name="gephi_get_graph_type")
async def gephi_get_graph_type() -> str:
    """Get whether the graph is directed, undirected or mixed. It decides how degree, PageRank,
    HITS and paths are read (in and out ties, and whether direction is followed).
    """
    return fmt(await gephi.request("GET", "/graph/type"))


# ─── Attributes / Columns ────────────────────────────────────

@_tool(name="gephi_get_columns")
async def gephi_get_columns(target: _Table = "node") -> str:
    """List the columns (attributes) of the node or edge table, with their types: what data the
    graph carries and which statistics have already run. Read it before colouring, sizing or
    filtering by a column, since computed columns exist only after their statistic.
    """
    return fmt(await gephi.request("GET", "/graph/columns", params={"target": target}))

@_tool(name="gephi_add_column")
async def gephi_add_column(name: str, type: _ColumnType, target: _Table = "node") -> str:
    """Add a column to the node or edge table.

    type: "string" | "integer" | "double" | "float" | "boolean" | "long".
    target: "node" | "edge".
    """
    return fmt(await gephi.request("POST", "/graph/columns/add",
                                   json_data={"name": name, "type": type, "target": target}))

@_tool(name="gephi_set_node_attributes")
async def gephi_set_node_attributes(id: str, attributes: dict[str, Any]) -> str:
    """Set custom attributes (columns) on one node, by id. Columns are created when needed. For
    many nodes, gephi_batch_set_node_attributes is one call instead of many.
    """
    return fmt(await gephi.request("POST", "/graph/node/attributes",
                                   json_data={"id": id, "attributes": attributes}))

@_tool(name="gephi_batch_set_node_attributes")
async def gephi_batch_set_node_attributes(updates: list[dict[str, Any]]) -> str:
    """Set attributes on multiple nodes. Each update: {id: str, attributes: {column: value}}."""
    return fmt(await gephi.request("POST", "/graph/nodes/attributes", json_data={"updates": updates}))

@_tool(name="gephi_set_edge_attributes")
async def gephi_set_edge_attributes(source: str, target: str, attributes: dict[str, Any]) -> str:
    """Set custom attributes (columns) on one edge, by its source and target ids. Columns are
    created when needed. For many edges, gephi_add_edges with attributes is one call instead
    of many.
    """
    return fmt(await gephi.request("POST", "/graph/edge/attributes",
                                   json_data={"source": source, "target": target, "attributes": attributes}))


# ─── Appearance: Individual Styling ──────────────────────────

def _fmt_styled(resp: dict[str, Any], operation: str, **detail: Any) -> str:
    """Format a styling result, noting it in the ledger when Gephi accepted it.

    Only a call the application actually applied belongs in the record: a refused one changed
    nothing, and a legend describing it would name an encoding the map does not carry.
    """
    if isinstance(resp, dict) and resp.get("success"):
        LEDGER.record(operation, **detail)
    return fmt(resp)



@_tool(name="gephi_set_node_color")
async def gephi_set_node_color(id: str, r: int, g: int, b: int, a: int = 255) -> str:
    """Set the colour of one node (r, g, b, a from 0 to 255), for example to point one out. For
    colouring by a column use gephi_color_by_partition or gephi_color_by_ranking; for several
    nodes, gephi_batch_set_node_colors.
    """
    return fmt(await gephi.request("POST", "/appearance/node/color",
                                   json_data={"id": id, "r": r, "g": g, "b": b, "a": a}))

@_tool(name="gephi_set_node_size")
async def gephi_set_node_size(id: str, size: float) -> str:
    """Set the size of one node, by id, for example to point one out. To size nodes by a measure
    such as degree or PageRank, use gephi_size_by_ranking, which sizes every node
    consistently and can make a legend.
    """
    return fmt(await gephi.request("POST", "/appearance/node/size", json_data={"id": id, "size": size}))

@_tool(name="gephi_set_edge_color")
async def gephi_set_edge_color(source: str, target: str, r: int, g: int, b: int, a: int = 255) -> str:
    """Set the colour of one edge (r, g, b, a from 0 to 255). For colouring by a column use
    gephi_color_edges_by_partition, which colours every edge consistently and can make a
    legend.
    """
    return fmt(await gephi.request("POST", "/appearance/edge/color",
                                   json_data={"source": source, "target": target,
                                              "r": r, "g": g, "b": b, "a": a}))

@_tool(name="gephi_batch_set_node_colors")
async def gephi_batch_set_node_colors(nodes: list[dict[str, Any]]) -> str:
    """Set colors of multiple nodes. Each entry: {id: str, r: int, g: int, b: int, a?: int}."""
    return fmt(await gephi.request("POST", "/appearance/nodes/color", json_data={"nodes": nodes}))

@_tool(name="gephi_reset_appearance")
async def gephi_reset_appearance(r: int = 153, g: int = 153, b: int = 153,
                                 size: float | None = None) -> str:
    """Reset every node to one colour (grey by default). Sizes are kept unless `size` is given,
    so resetting colour does not undo a size ranking; pass size (e.g. 10) to reset sizes too.
    Keeping sizes needs a Gephi AI plugin newer than 1.5.2; older ones set every size to 10."""
    body: dict[str, Any] = {"r": r, "g": g, "b": b}
    if size is not None:
        body["size"] = size
    resp = await gephi.request("POST", "/appearance/reset", json_data=body)
    if isinstance(resp, dict) and resp.get("success"):
        LEDGER.forget_channel("node colour")
        # A plugin that keeps sizes says so; an older one set every size to 10 regardless.
        if size is not None or "sizes kept" not in str(resp.get("message", "")):
            LEDGER.forget_channel("node size")
    return fmt(resp)


# ─── Appearance: Color/Size by Attribute ─────────────────────

@_tool(name="gephi_color_by_partition")
async def gephi_color_by_partition(column: str, colors: dict[str, list[int]] | None = None) -> str:
    """Color nodes by a categorical attribute (e.g. modularity_class, type).

    colors: leave unset on light backgrounds. The plugin then gives the largest group the
    first of eight colours validated for readability on white, the next largest the second,
    and so on, in an order that keeps the five largest groups apart wherever they touch, even
    for colour-blind readers; further groups get their own generated colours, and past five
    groups a palette_note says to label the groups as well.
    Pass colors ({value: [r, g, b]}) only for a dark background, using the dark-surface
    palette in the skill, or to match colours the person already uses.

    column may be the column's id or the title shown in Gephi. With Gephi AI plugin 1.4.0+,
    Gephi's Appearance panel is set to the same partition and colors, so the user sees what
    was applied and can reapply it there; appearance_panel says whether it was, and
    appearance_panel_note says why not.
    """
    return _fmt_styled(await gephi.request("POST", "/appearance/partition/color",
                                           json_data=_body(column=column, colors=colors)),
                       "color_by_partition", column=column)

@_tool(name="gephi_color_edges_by_partition")
async def gephi_color_edges_by_partition(column: str,
                                         colors: dict[str, list[int]] | None = None) -> str:
    """Color edges by a categorical EDGE attribute (relationship type, period, tier).

    The edge counterpart to gephi_color_by_partition. Use it when edges carry a
    type worth seeing — co-authorship vs. citation, time period, weight tier — so
    the relationship kind reads at a glance. colors is an optional {value:
    [r, g, b]} map; otherwise a distinct palette is assigned. Note the different
    default edge-styling advice: on a dense graph, per-source edge coloring
    usually reads as noise (see the text-network guidance), but coloring by a
    small set of relationship TYPES is exactly when edge color earns its keep.
    gephi_export_legend keys it, reading each group's colour back from the edges.

    Gephi's exports blend each edge's colour from its two nodes unless the preview setting
    edge.color is "original", so this sets it when the colouring succeeds; preview_note says
    when it did.
    """
    resp = await gephi.request("POST", "/appearance/edge/partition-color",
                               json_data=_body(column=column, colors=colors))
    if isinstance(resp, dict) and resp.get("success"):
        LEDGER.record("color_edges_by_partition", column=column)
        if not await _edges_drawn_in_own_colour():
            done = await gephi.request("POST", "/preview/settings",
                                       json_data={"edge.color": "original"})
            resp["preview_note"] = (
                "Set the export's edge.color from \"mixed\" (or unknown) to \"original\", so PNG, "
                "PDF and SVG exports draw each edge in the colour given here rather than a blend "
                "of its nodes' colours." if isinstance(done, dict) and done.get("success") else
                "Exports still blend edge colours from their nodes: setting edge.color to "
                "\"original\" failed. Set it with gephi_set_preview_settings before exporting.")
    return fmt(resp)


#: Why an edge colour key is left out: the export would not draw the colours it names.
_EDGE_BLEND_NOTE = (
    "Left out of the legend: the edge colours by {columns}, because the export's edge.color is "
    "not \"original\" (Gephi's default, \"mixed\", blends each edge from its two nodes), so the "
    "map does not show those colours. Set {{\"edge.color\": \"original\"}} with "
    "gephi_set_preview_settings, export the map again, then the legend.")


async def _edges_drawn_in_own_colour() -> bool:
    """Whether Gephi's export draws each edge in its own colour (edge.color "original").
    Anything else, or a setting that cannot be read, counts as no."""
    resp = await gephi.request("GET", "/preview/settings")
    settings = resp.get("settings") if isinstance(resp, dict) and resp.get("success") else None
    return isinstance(settings, dict) and settings.get("edge.color") == "original"


async def _drop_blended_edge_colour(items: list[dict]) -> tuple[list[dict], str | None]:
    """The legend items without an edge colour key the export would not draw, and why."""
    edge = [i for i in items if i["channel"] == "edge colour"]
    if not edge or await _edges_drawn_in_own_colour():
        return items, None
    columns = ", ".join(str(i.get("column")) for i in edge)
    return [i for i in items if i["channel"] != "edge colour"], \
        _EDGE_BLEND_NOTE.format(columns=columns)

@_tool(name="gephi_color_by_ranking")
async def gephi_color_by_ranking(column: str,
                                 r_min: int = 255, g_min: int = 255, b_min: int = 200,
                                 r_max: int = 255, g_max: int = 0, b_max: int = 0) -> str:
    """Color nodes by a numeric attribute using a gradient from (r/g/b)_min to (r/g/b)_max.

    Works with degree, betweenness, pagerank, etc. The legend keys it as a bar from the low
    colour to the high one. column may be the id or the title shown in Gephi. With plugin 1.4.0+, Gephi's Appearance panel is set to the same ranking and
    colors (appearance_panel says whether it was).
    """
    return _fmt_styled(await gephi.request("POST", "/appearance/ranking/color",
                                           json_data={"column": column, "r_min": r_min,
                                                      "g_min": g_min, "b_min": b_min,
                                                      "r_max": r_max, "g_max": g_max,
                                                      "b_max": b_max}),
                       "color_by_ranking", column=column,
                       palette=[_hex(r_min, g_min, b_min), _hex(r_max, g_max, b_max)])


def _hex(r: int, g: int, b: int) -> str:
    """#rrggbb for a colour given as 0-255 channels, each held to that range."""
    return "#" + "".join(f"{max(0, min(255, int(v))):02x}" for v in (r, g, b))

@_tool(name="gephi_size_by_ranking")
async def gephi_size_by_ranking(column: str, min_size: float = 10, max_size: float = 100,
                                cap: float | None = None) -> str:
    """Size nodes by a numeric attribute, mapping values between min_size and max_size.

    Always do this before exporting or viewing — unsized nodes render as invisible
    specks. The default range, 10 to 100, gives the about one-to-ten ratio suited to a
    whole map on screen; widen it for a large print.

    cap: a value at and above which every node gets max_size, so a few outliers (a
    mailing list with ten times anyone's contacts) do not shrink every other node. The
    reply says how many nodes sit at the cap; say so in the caption, and the legend
    records it. Gephi's Appearance panel has no cap, so it is left unchanged.
    column may be the id or the title shown in Gephi. With plugin 1.4.0+, Gephi's
    Appearance panel is set to the same ranking and size range (appearance_panel says
    whether it was).
    """
    if cap is not None:
        refused = await _needs_plugin((1, 4, 0), "A size cap")
        if refused:
            return fmt(refused)
    resp = await gephi.request("POST", "/appearance/ranking/size",
                               json_data=_body(column=column, min_size=min_size,
                                               max_size=max_size, cap=cap))
    ranked = resp if isinstance(resp, dict) else {}
    return _fmt_styled(resp, "size_by_ranking", column=column,
                       min_size=min_size, max_size=max_size, cap=cap,
                       min_value=ranked.get("min_value"), max_value=ranked.get("max_value"))


# ─── Reading the graph ───────────────────────────────────────

_TIME_SET_TYPES = frozenset({"TimestampSet", "IntervalSet"})


async def _empty_export_failure() -> dict:
    """The failure to report when Gephi's GEXF export produced nothing.

    Gephi's GEXF exporter throws on an attribute column that holds a set of times, logs the
    error, and writes nothing, while the plugin still answers success. A CSV edge list with a
    date column imports as exactly such a column. An export that worked always has content,
    since even an empty graph gets a document, so empty output is never a result to parse.
    This names the columns responsible so the caller can say what to change.
    """
    blocking: list[dict[str, str]] = []
    for table in ("node", "edge"):
        listing = await gephi.request("GET", "/graph/columns", params={"target": table})
        columns = listing.get("columns") if isinstance(listing, dict) else None
        for col in columns or []:
            if col.get("type") in _TIME_SET_TYPES and not col.get("property"):
                blocking.append({"table": table, "column": str(col.get("id")),
                                 "type": str(col.get("type"))})
    if blocking:
        named = ", ".join(f"'{c['column']}' ({c['table']} table, {c['type']})" for c in blocking)
        error = (
            f"Gephi exported an empty GEXF document, so the graph could not be read. Gephi's "
            f"GEXF exporter cannot write an attribute column that holds a set of times, and "
            f"this graph has one: {named}. Convert it to text with gephi_edit_column "
            f"(action='convert', type='string') or delete it (action='delete'), then run "
            f"this again. Gephi's own time column is separate and stays as it is."
        )
    else:
        error = (
            "Gephi exported an empty GEXF document, so the graph could not be read. Gephi "
            "logs the cause in its messages.log (Help > Show Log in Gephi)."
        )
    return {"success": False, "error": error, "blocking_columns": blocking}


async def _name_time_columns(profile: dict) -> None:
    """Add to the profile's time signal the columns that hold the times.

    Gephi gives every table its own time column, filled or not, so that one is named only for
    a table whose rows carry times. Columns that cannot be listed leave the signal as it is.
    """
    signal = next((s for s in profile.get("type_signals", []) if s["type"] == "time"), None)
    if signal is None:
        return
    named: list[dict[str, str]] = []
    for table in ("node", "edge"):
        listing = await gephi.request("GET", "/graph/columns", params={"target": table})
        if not (isinstance(listing, dict) and listing.get("success")):
            return
        carries_times = signal["evidence"].get(f"{table}s_with_times", 0) > 0
        for col in listing.get("columns") or []:
            kind = str(col.get("type"))
            if ("Timestamp" in kind or "Interval" in kind) and (
                    carries_times or not col.get("property")):
                named.append({"table": table, "column": str(col.get("id")), "type": kind})
    signal["evidence"]["columns"] = named


async def _export_gexf_to_file(path: str) -> dict:
    """Export the graph to a GEXF file, treating an empty file as the failure it is."""
    result = await gephi.request("POST", "/export/gexf", json_data={"file": path})
    if isinstance(result, dict) and result.get("success"):
        try:
            if os.path.getsize(path) == 0:
                return await _empty_export_failure()
        except OSError:
            pass  # the file cannot be checked from here; leave Gephi's answer as given
    return result


async def _export_gexf_inline() -> dict:
    """Export the graph inline as GEXF, with the filter state made explicit.

    This path exports the VISIBLE graph. When a filter is active in Gephi it
    returns a subgraph, while ``/graph/stats`` reports the full graph, and until
    the plugin declared the difference every tool built on this call could reason
    over a subset while believing it had the whole network.

    The plugin now returns ``view``, ``filter_active``, and both node and edge
    counts. This is the single place that reads them, so every caller reports the
    discrepancy the same way and none can quietly drift out of step.
    """
    exported = await gephi.request(
        "POST", "/export/gexf", json_data={"inline": True}
    )
    if not isinstance(exported, dict):
        return exported
    # A reply with no "content" at all is an older plugin without inline export, which callers
    # already handle; the failure is content that is present and blank.
    if (exported.get("success") and "content" in exported
            and not str(exported["content"] or "").strip()):
        return await _empty_export_failure()
    if exported.get("filter_active") and exported.get("view") == "visible":
        full_n = exported.get("full_node_count")
        vis_n = exported.get("visible_node_count")
        if isinstance(full_n, int) and isinstance(vis_n, int) and full_n != vis_n:
            exported["filter_warning"] = (
                f"A filter is active in Gephi. This result was computed from the "
                f"{vis_n} visible nodes, not the {full_n} nodes in the full graph. "
                f"Reset the filter first if you meant to analyse the whole network."
            )
    return exported


def _carry_filter_warning(source: Any, result: Any) -> Any:
    """Propagate a filter warning from an inline export onto a tool's own result."""
    if isinstance(source, dict) and isinstance(result, dict):
        warning = source.get("filter_warning")
        if warning:
            result.setdefault("filter_warning", warning)
    return result


# ─── Layout ──────────────────────────────────────────────────

async def _check_layout_positions() -> dict | None:
    """Detect a numerically exploded layout: non-finite or absurd coordinates.

    ForceAtlas 2 can blow up silently (observed live: coordinates at 1e37 and
    Infinity on a weighted graph with a strong hub) while still reporting
    success. Returns an explosion report dict, or None when positions are sane
    or the check itself can't run (never blocks the layout result).
    """
    exported = await _export_gexf_inline()
    if not exported.get("success") or "content" not in exported:
        return None
    try:
        graph = gephi_mcp_viewer.parse_gexf(exported["content"], max_nodes=10**9)
    except Exception:
        return None
    bad = [n["key"] for n in graph["nodes"]
           if not (math.isfinite(n["x"]) and math.isfinite(n["y"])
                   and abs(n["x"]) < 1e12 and abs(n["y"]) < 1e12)]
    if not bad:
        return None
    return {
        "non_finite_nodes": len(bad),
        "sample": bad[:5],
        "fix": ("the layout exploded numerically — do NOT export or trust these "
                "positions; reset with Random Layout (1 iteration), then rerun "
                "(on weighted graphs, log-transform weights or lower "
                "edgeWeightInfluence first)"),
    }


#: What the plugin says when Gephi's UI thread stays busy past its 15 s wait.
_UI_THREAD_BUSY = "UI thread is unresponsive"
_UI_THREAD_GUIDANCE = (
    "The layout may still start once Gephi's UI thread frees, even though this call failed. "
    "Call gephi_get_layout_status before retrying, and do not retry while it reports running.")


@_tool(name="gephi_run_layout")
async def gephi_run_layout(algorithm: str, iterations: int = 1000,
                           properties: dict[str, Any] | None = None, sync: bool = False) -> str:
    """Run a layout algorithm to position nodes.

    For community readability with "ForceAtlas 2", lay out in two passes (after Mathieu
    Jacomy's ForceAtlas 2 tutorials; LinLog for cluster separation per Venturini, Jacomy,
    and Jensen 2021):
    1. Tune with LinLog off: {"linLogMode": false, "scalingRatio": 10,
       "strongGravityMode": true, "gravity": 0.01}, with barnesHutOptimization on above
       ~1k nodes. Raise scalingRatio for more room. If a round containing circle shows,
       lower gravity (0.001 or far below); strong gravity makes a network look denser.
       For a quick look, this pass alone is enough.
    2. For a final map, switch linLogMode on, divide scalingRatio by about 20, lower
       gravity further, and run for thousands of iterations; large networks keep
       improving for a long time. LinLog separates clusters best but converges slowly.
    Leave distributedAttraction (Dissuade Hubs) off. It acts only on directed networks,
    pushes nodes that send many links but receive few to the edge, and costs cluster
    separation; use it only as a deliberate exploration view and say so in the caption.
    With plugin 1.4.0+, the layout runs through Gephi's Layout panel, which shows the
    algorithm, the settings used and whether it is running.
    After the run, call gephi_visual_qa with partition_column: partition.separation
    (lower = clearer groups) lets you compare settings. Change one parameter per rerun.
    A setting whose name matches no property is not applied: the result then carries
    unapplied_params and a warning (Gephi AI plugin 1.3.3+). Fix the name and rerun. The
    result's `applied` reads back the value each matched setting holds, under its property key
    (plugin 1.6.0+): cite it to confirm what the run used. gephi_get_layout_properties shows
    defaults, not what a run used.

    properties: optional {name: value} tuning map (gravity, scalingRatio, linLogMode,
    barnesHutOptimization, ...). sync=True waits until the layout finishes before
    returning; otherwise it returns immediately with status "running" (poll
    gephi_get_layout_status for completion).

    If the error says Gephi's UI thread is unresponsive, the queued layout may still start once
    the thread frees: the result's `guidance` says to call gephi_get_layout_status before any
    retry and not to retry while it reports running.

    Sync runs end with a finite-positions check: if the layout exploded
    numerically (non-finite or absurd coordinates — FA2 can do this silently,
    especially on weighted graphs with a strong hub), the result carries a
    layout_exploded block with the affected nodes and the fix. When present,
    do NOT export or style — follow the fix first.
    """
    result = await gephi.request("POST", "/layout/run",
                                 json_data=_body(algorithm=algorithm, iterations=iterations,
                                                 properties=properties))
    global _open_layout
    if isinstance(result, dict) and result.get("success"):
        LEDGER.record("run_layout", algorithm=algorithm, iterations=iterations,
                      **({"properties": properties} if properties else {}))
        last = LEDGER.entries[-1] if LEDGER.entries else None
        _open_layout = last if last and last.get("operation") == "run_layout" else None
    elif isinstance(result, dict) and _UI_THREAD_BUSY in str(result.get("error", "")):
        result["guidance"] = _UI_THREAD_GUIDANCE
    if not sync or not result.get("success"):
        return fmt(result)
    # /layout/status says only whether a layout is running, not why it ended, so a stop sent
    # through gephi_stop_layout while this call waits is counted and checked afterwards.
    stops_before = _layout_stops
    mine = _open_layout
    # Poll until layout stops
    for _ in range(300):  # max ~5 minutes at 1s intervals
        await asyncio.sleep(1)
        status = await _layout_status()
        if not status.get("running", True):
            while _stops_in_flight:
                await asyncio.sleep(0.05)
            stopped = _layout_stops != stops_before
            _open_layout = None
            if stopped:
                result["status"] = "stopped"
                result["message"] = (f"Layout stopped on request before it finished; fewer than "
                                     f"the {iterations} requested iterations ran")
                LEDGER.mark_layout_stopped(mine)
            else:
                result["status"] = "completed"
                result["message"] = "Layout finished after polling"
            exploded = await _check_layout_positions()
            if exploded:
                result["layout_exploded"] = exploded
                result["message"] = ("Layout " + ("stopped on request" if stopped else "finished")
                                     + " but positions exploded numerically, see layout_exploded")
            return fmt(result)
    result["status"] = "timeout"
    result["message"] = "Layout still running after 5 minutes"
    return fmt(result)

_SIMILARITY_NOTES = {
    "spectral": ("proximity = structurally close (spectral embedding); nearby nodes are often "
                 "directly connected. This is not a role map."),
    "role": ("proximity = similar structural role (degree, neighbours' degree, clustering, two-hop "
             "reach); nodes with similar roles may also be directly connected, especially hubs."),
}


@_tool(name="gephi_similarity_layout")
async def gephi_similarity_layout(projection: Literal["auto", "spectral", "pca", "umap", "tsne"] = "auto", dimensions: int = 8,
                                  finish_noverlap: bool = True, basis: Literal["spectral", "role"] = "spectral") -> str:
    """Position nodes by a spectral embedding of the graph instead of springs — a
    layout no Gephi plugin offers.

    Nodes are placed by the low-frequency eigenvectors of the normalized graph
    Laplacian, so nodes that are closely linked, directly or through shared
    neighbours, end up near each other. It is a second view of structural
    closeness, deterministic and free of force-layout tuning; it is NOT a role
    map: nodes close on it are often directly connected, much as on a force
    layout. Complements (does not replace) ForceAtlas 2: run both and compare.
    A graph in several pieces is laid out one piece at a time and the pieces
    packed in rows, largest first, with pieces under five nodes gathered into one
    block; distances between pieces mean nothing. On sparse, tree-like networks
    a few loosely attached chains can stretch across the map and squeeze
    everything else into a corner; say so, and read the result alongside
    ForceAtlas 2 (or with projection="umap" when installed).

    The base projections are reproducible: the same graph gets the same
    positions on every run, in whatever order Gephi hands over its nodes and
    edges. A piece with repeated eigenvalues (a ring, a star, a grid) has no
    single spectral drawing; which one it gets follows the node ids, so it is
    stable for a graph but can turn when nodes are renamed. About 10,000 nodes
    and 50,000 edges take under a second, 50,000 and 250,000 a few seconds,
    whatever the shape: hanging trees and chains, which slow an eigen-solver
    down, are eliminated exactly before the rest is solved. The solver has a
    fixed allowance of work. If a piece exhausts it, that piece is placed by an
    approximate embedding instead and the result carries an embedding_note
    naming the piece; pass the note on, and read that piece's fine detail
    with care.

    IMPORTANT when presenting the default result: do not tell the person that
    nearby nodes "play the same role". Say that proximity means structurally
    close, which often means connected. Nodes this layout and ForceAtlas 2 place
    differently are worth a look. For cluster captions on this layout prefer the
    interactive graph view (centroid captions); hub-anchored labels
    (gephi_label_clusters) assume force-layout geometry.

    basis="role" (opt-in) answers "who plays similar roles" instead: nodes are
    placed by twelve role features (degree, neighbours' degree, clustering,
    triangles, two-hop reach, and the neighbour average of each), so a hub can sit
    next to another hub it shares no neighbours with. Similar-role nodes can also
    be directly connected (in networks where hubs link to hubs, often), so present
    it as "similar role", never as "unconnected". It ignores edge weights (it counts
    ties). The spectral basis uses them: a heavier tie draws its ends closer, a tie
    of weight 0 draws nothing, and a negative weight is refused. Where a larger
    weight means farther apart, this layout reads it backwards.

    basis: "spectral" (default) or "role". projection: "auto" (best available),
    "umap", "tsne", or the base projection ("spectral" or "pca"; either name gives
    the basis's own, which always works). dimensions: spectral embedding depth (default 8).
    finish_noverlap: run a Noverlap pass afterward so nodes stay readable.
    Needs numpy+scipy; "umap"/"tsne" use umap-learn/scikit-learn when installed.
    """

    from gephi_mcp_viewer import parse_gexf
    from gephi_mcp_viewer.similarity import compute_similarity_positions

    exported = await _export_gexf_inline()
    if not exported.get("success"):
        return fmt(exported)
    try:
        graph = parse_gexf(exported["content"], max_nodes=10**9)
        embedding_notes: list[str] = []
        positions, method = compute_similarity_positions(
            graph, dims=dimensions, projection=projection, basis=basis, notes=embedding_notes)
    except ImportError as e:
        return fmt({"success": False, "error": f"projection '{projection}' needs an optional package ({e.name}); use projection='spectral' which always works, or install the package"})
    except ValueError as e:
        return fmt({"success": False, "error": str(e)})
    pushed = await gephi.request("POST", "/graph/nodes/positions", json_data={"positions": positions})
    if not pushed.get("success"):
        return fmt(pushed)
    if finish_noverlap:
        await gephi.request("POST", "/layout/run", json_data={"algorithm": "noverlap", "iterations": 60})
        for _ in range(120):
            status = await _layout_status()
            if not status.get("running"):
                break
            await asyncio.sleep(0.5)
    await gephi.request("POST", "/view/focus", json_data={"mode": "graph"})
    # The receipt reports the last layout recorded; without this it named whatever ran before.
    LEDGER.record("run_layout", algorithm="gephi_similarity_layout", basis=basis,
                  projection=projection, projection_used=method, dimensions=dimensions,
                  finish_noverlap=finish_noverlap)
    result = {"success": True, "layout": "similarity", "basis": basis, "projection_used": method,
              "nodes_positioned": len(positions),
              "reading_note": _SIMILARITY_NOTES[basis]}
    if embedding_notes:
        result["embedding_note"] = " ".join(embedding_notes)
    if projection == "auto" and method in ("spectral", "pca"):
        result["projection_note"] = (
            f"'auto' used {method} because umap-learn and scikit-learn are not installed where the "
            "server runs. To enable UMAP and t-SNE, add them to that environment, e.g. "
            "`uvx --with umap-learn --with scikit-learn gephi-ai`.")
    return fmt(_carry_filter_warning(exported, result))

@_tool(name="gephi_community_layout")
async def gephi_community_layout(partition_column: str = "Modularity Class",
                                 min_community_size: int = 6,
                                 finish_noverlap: bool = True) -> str:
    """Lay the graph out as one radial fan per community, packed as discs —
    the layout for networks where force layouts stay mixed however long they
    run (measure it with gephi_visual_qa rather than assume it).

    Use on tree-like networks (replies, retweets, mentions, citations from a
    seed — anything the profile flags as leaf-majority or tree-like): their
    communities are usually stars fanning out from hubs, interleaved star-arms
    have few ties pulling them together, so ForceAtlas 2 often leaves real
    communities visually interpenetrating; compare the two by partition
    separation in gephi_visual_qa. This layout takes the DETECTED partition and
    draws each community as its own disc: hub at center, members ringed by
    graph distance from the hub, branch angles sized by subtree.

    IMPORTANT when presenting the result — the reading rules change: grouping
    and within-disc distances come from the data; disc placement relative to
    other discs is arranged for legibility and means NOTHING. Say so plainly
    (a caption like "disc placement arranged for legibility; grouping comes
    from the data" is the honest minimum).

    The result includes separation_before/after: mean intra-community pair
    distance over mean random pair distance (1.0 = fully mixed, near 0 = tight
    discs). Quote it when explaining why the layout was switched.

    partition_column: node attribute holding the community (default the
    modularity result; run gephi_run_modularity first if absent).
    min_community_size: smaller communities scatter on the outer rim instead
    of getting a disc.
    """
    from gephi_mcp_viewer import parse_gexf
    from gephi_mcp_viewer.community_layout import compute_community_positions, separation_score

    exported = await _export_gexf_inline()
    if not exported.get("success"):
        return fmt(exported)
    graph = parse_gexf(exported["content"], max_nodes=10**9)
    before = separation_score(
        graph, {n["key"]: (n["x"], n["y"]) for n in graph["nodes"]},
        partition_column)
    try:
        positions, info = compute_community_positions(
            graph, partition=partition_column, min_disc=min_community_size)
    except ValueError as e:
        return fmt({"success": False, "error": str(e)})
    pushed = await gephi.request("POST", "/graph/nodes/positions",
                                 json_data={"positions": positions})
    if not pushed.get("success"):
        return fmt(pushed)
    if finish_noverlap:
        await gephi.request("POST", "/layout/run",
                            json_data={"algorithm": "noverlap", "iterations": 60})
        for _ in range(120):
            status = await _layout_status()
            if not status.get("running"):
                break
            await asyncio.sleep(0.5)
    await gephi.request("POST", "/view/focus", json_data={"mode": "graph"})
    after = separation_score(graph, positions, partition_column)
    LEDGER.record("run_layout", algorithm="gephi_community_layout",
                  partition_column=partition_column, min_community_size=min_community_size,
                  finish_noverlap=finish_noverlap)
    return fmt(_carry_filter_warning(exported, {"success": True, "layout": "community-discs", **info,
                "nodes_positioned": len(positions),
                "separation_before": before, "separation_after": after,
                "reading_note": ("grouping and within-disc distances come from "
                                 "the data; disc placement is arranged for "
                                 "legibility and means nothing")}))

@_tool(name="gephi_stop_layout")
async def gephi_stop_layout() -> str:
    """Stop the layout that is running, keeping the positions it reached. Use it when a layout has
    settled or is taking too long; a stopped run reports fewer iterations than were asked.
    """
    global _layout_stops, _stops_in_flight, _open_layout
    _stops_in_flight += 1
    try:
        result = await gephi.request("POST", "/layout/stop")
        if result.get("success") and result.get("message") != "No layout running":
            _layout_stops += 1
            # A layout started without sync has no call waiting to mark it. Only the run this
            # server started and has not seen finish is marked: a computed layout recorded
            # since ran in full, and a layout started by hand in Gephi is not in the record.
            if _open_layout is not None:
                LEDGER.mark_layout_stopped(_open_layout)
                _open_layout = None
    finally:
        _stops_in_flight -= 1
    return fmt(result)


#: How many times gephi_stop_layout has stopped a running layout. A sync gephi_run_layout
#: compares it before and after its wait to tell a stopped layout from a finished one.
_layout_stops = 0
#: Stop requests sent and not yet answered. Gephi stops the layout before its answer arrives, so
#: a sync gephi_run_layout that sees no layout running waits for these before it decides.
_stops_in_flight = 0
#: The record's entry for the gephi_run_layout this server started and has not seen finish,
#: or None. gephi_stop_layout marks this entry, and no other, as stopped.
_open_layout: dict[str, Any] | None = None

@_tool(name="gephi_get_layout_status")
async def gephi_get_layout_status() -> str:
    """Check whether a layout is still running, and which. Use it after starting a layout without
    waiting for it (sync false) before reading positions or exporting a map. `last_run` gives the
    last layout started, its iterations and the settings it applied (plugin 1.6.0+).
    """
    return fmt(await _layout_status())


async def _layout_status() -> dict[str, Any]:
    """Gephi's layout status. Every read goes through here: one that sees no layout running
    closes the open run, so a stop sent later is not taken for that run's stop."""
    global _open_layout
    status = await gephi.request("GET", "/layout/status")
    if (isinstance(status, dict) and status.get("success") and status.get("running") is False
            and not _stops_in_flight):
        _open_layout = None
    return status

@_tool(name="gephi_get_available_layouts")
async def gephi_get_available_layouts() -> str:
    """List the layout algorithms installed in this Gephi, by the names gephi_run_layout accepts,
    including any added by other plugins. The layout guide in the skill says which to use for
    which question.
    """
    return fmt(await gephi.request("GET", "/layout/available"))

@_tool(name="gephi_get_layout_properties")
async def gephi_get_layout_properties(algorithm: str) -> str:
    """Get a layout algorithm's tunable properties (gravity, scaling, speed, ...) with their names
    and default values, to pass to gephi_run_layout as properties. Read it before changing a
    property; the names differ between algorithms. The values are always the defaults, never what
    a run or a staged setting used: to confirm those, read `applied` in the gephi_run_layout
    result or `last_run` in gephi_get_layout_status.
    """
    return fmt(await gephi.request("GET", "/layout/properties", params={"algorithm": algorithm}))

@_tool(name="gephi_set_layout_properties")
async def gephi_set_layout_properties(algorithm: str, properties: dict[str, Any],
                                      iterations: int = 1000) -> str:
    """Stage property values (gravity, scaling, speed, ...) for a layout WITHOUT running it: the
    next gephi_run_layout of the same algorithm applies them. `staged` echoes the values read back.
    Prefer gephi_run_layout with properties, which sets and runs in one call.
    """
    return fmt(await gephi.request("POST", "/layout/properties",
                                   json_data={"algorithm": algorithm, "properties": properties,
                                              "iterations": iterations}))


# ─── Statistics integrity ────────────────────────────────────
# Gephi's own statistics carry long-open defects the interface never surfaces (a resolution
# parameter applied as the reciprocal of the convention it cites, a closeness measure normalised
# whatever the checkbox said). gephi-ai reports those numbers into research claims, so every
# statistic leaves through fmt_stat, which attaches what is known about the number it carries.

_graph_facts: GraphFacts | None = None

#: What this session applied to the current graph. A legend and a methods note both need it, and
#: neither can be recovered from the graph afterwards: Gephi keeps the pixels, not the decision
#: that produced them. Reset whenever the graph changes, since it describes one graph.
LEDGER = Ledger()


def invalidate_graph_facts() -> None:
    """Forget cached facts about the graph. Called whenever the graph may have changed."""
    global _graph_facts
    _graph_facts = None


def note_weights_vary(weights_vary: bool) -> None:
    """Record whether this graph's edge weights vary, learned from work already done.

    Establishing this needs the full GEXF export, which is far too expensive to run on every
    statistic, so the statistics path leaves it unknown and the weight caveats stay silent. Any
    code that has already parsed the graph can hand the answer over here instead.
    """
    global _graph_facts
    current = _graph_facts or GraphFacts()
    _graph_facts = GraphFacts(directed=current.directed, weights_vary=weights_vary)


async def _fetch_graph_facts() -> GraphFacts:
    """Establish the cheap facts a conditional caveat needs. Never raises.

    Only `directed` is cheap enough to fetch on the statistics path; `weights_vary` needs the
    full GEXF export and is left unknown here, which keeps the weight caveats quiet rather than
    guessing. An unknown fact never satisfies a predicate.
    """
    global _graph_facts
    if _graph_facts is not None and _graph_facts.directed is not None:
        return _graph_facts
    known_weights = _graph_facts.weights_vary if _graph_facts else None
    directed = None
    try:
        stats = await gephi.request("GET", "/graph/stats")
        if isinstance(stats, dict) and stats.get("success"):
            gtype = str(stats.get("graph_type", "")).strip().lower()
            if gtype in ("directed", "undirected"):
                directed = gtype == "directed"
    except Exception:
        directed = None
    _graph_facts = GraphFacts(directed=directed, weights_vary=known_weights)
    return _graph_facts


async def fmt_stat(metric: str, resp: dict[str, Any], record: bool = True,
                   **params: Any) -> str:
    """Format a statistic result, attaching any known defect that applies to it.

    Adds a `caveats` key only when the list is non-empty, so a call with nothing to warn about is
    byte-identical to what it returned before. Failure anywhere in this layer returns the
    statistic unchanged: a bug here must never fail a measurement that otherwise succeeded.

    record: add the run to the receipt's statistics. False when the run's columns did not stay
    on the graph (a stability run that put the person's partition back), because the receipt
    describes what the columns hold.
    """
    try:
        if not (isinstance(resp, dict) and resp.get("success", True)):
            return fmt(resp)
        if record:
            LEDGER.record("statistic", metric=metric, params=dict(params))
        facts = await _fetch_graph_facts() if needs_graph_facts(metric) else GraphFacts()
        found = caveats_for(metric, params=params, facts=facts)
        if found:
            resp = {**resp, "caveats": [
                {"id": c["id"], "severity": c["severity"], "says": c["says"],
                 "issues": c["issues"], "verification": c["verification"]["status"]}
                for c in found]}
    except Exception:
        logger.warning("could not attach caveats to the %s result", metric, exc_info=True)
    return fmt(resp)


# ─── Statistics ──────────────────────────────────────────────

async def _modularity_can_loop() -> bool:
    """Whether the connected Gephi predates the gephi#1630 fix. A plugin before 1.5.0 does not
    report Gephi's version; it also runs only on Gephi before 0.11.4, so that counts as yes."""
    health = await gephi.request("GET", "/health")
    version = health.get("gephi_version") if isinstance(health, dict) else None
    return not version or not _semver(version) or _is_behind(version, MODULARITY_FIXED_IN)


async def _run_modularity(resolution: float | None = None,
                          deadline: float = MODULARITY_DEADLINE,
                          randomize: bool = False) -> dict[str, Any]:
    """Run Gephi's modularity with a deadline.

    A stopped run writes nothing, so the partition column still holds the previous run; a caller
    must never read it back. On Gephi before 0.11.4 a stopped run is repeated, and the result
    carries `reruns_after_nonconvergence`; from 0.11.4 the stop is reported.

    randomize: switch on Gephi's Randomize, so each run visits the nodes in a new order. Only the
    generic statistics route can set it; the modularity route runs with Gephi's default (off).
    """
    endpoint = "/statistics/modularity"
    body: dict[str, Any] = {"timeout_ms": int(deadline * 1000)}
    if resolution is not None:
        body["resolution"] = resolution
    if randomize:
        endpoint = "/statistics/run"
        body = {"name": "Modularity",
                "params": {"resolution": 1.0 if resolution is None else resolution,
                           "useWeight": False, "random": True,
                           "timeout_ms": int(deadline * 1000)}}
    mod = await gephi.request("POST", endpoint, json_data=body,
                              timeout=deadline + REQUEST_TIMEOUT)
    if not (isinstance(mod, dict) and mod.get("stopped")):
        return mod
    if not await _modularity_can_loop():
        mod = dict(mod)
        mod["error"] = (f"Gephi's modularity did not finish within {deadline:.0f} s and was "
                        "stopped; its column was not updated. Very large graphs can need a "
                        "longer deadline (GEPHI_MODULARITY_DEADLINE, in seconds).")
        return mod
    stopped = 1
    for _ in range(MODULARITY_ATTEMPTS - 1):
        mod = await gephi.request("POST", endpoint, json_data=body,
                                  timeout=deadline + REQUEST_TIMEOUT)
        if not (isinstance(mod, dict) and mod.get("stopped")):
            if isinstance(mod, dict) and mod.get("success"):
                mod["reruns_after_nonconvergence"] = stopped
            return mod
        stopped += 1
    mod = dict(mod)
    mod["error"] = (f"Gephi's modularity did not finish in {MODULARITY_ATTEMPTS} attempts of "
                    f"{deadline:.0f} s each and was stopped each time. On Gephi before "
                    f"{MODULARITY_FIXED_IN} this is usually Gephi failing to converge (gephi#1630), "
                    f"which Gephi {MODULARITY_FIXED_IN} fixes: suggest updating Gephi. Otherwise try "
                    "again, or a slightly different resolution; very large graphs can need a "
                    "longer deadline (GEPHI_MODULARITY_DEADLINE).")
    return mod


@_tool(name="gephi_compute_modularity")
async def gephi_compute_modularity(resolution: float = 1.0) -> str:
    """Run modularity (Louvain) community detection. Stores 'modularity_class' on nodes.

    Higher resolution yields fewer, larger communities.
    """
    return await fmt_stat("modularity", await _run_modularity(resolution), resolution=resolution)

#: Gephi titles the community column "Modularity Class" and gives it the id "modularity_class".
#: Which of the two a GEXF parser surfaces varies, so the read-back matches on a normalised form
#: rather than one exact spelling. Getting this wrong is silent: the lookup finds nothing, every
#: partition comes back empty, and a graph that was never measured reports as perfectly stable.
_PARTITION_KEYS = {"modularityclass", "modularity"}


def _partition_value(attributes: dict[str, Any]) -> Any:
    """The community id on a node, however this Gephi build spelled the column."""
    for key, value in (attributes or {}).items():
        if str(key).replace("_", "").replace(" ", "").lower() in _PARTITION_KEYS:
            return value
    return None


def _partition_of(nodes: list[dict[str, Any]], id_key: str) -> dict[str, Any]:
    """{node id: community id} for the nodes that carry one."""
    return {n[id_key]: value for n in nodes
            if (value := _partition_value(n.get("attributes", {}))) is not None}


#: The node column Gephi's modularity writes its partition to, on every run.
PARTITION_COLUMN = "modularity_class"


async def _current_partition() -> dict[str, Any]:
    """The partition modularity_class holds now, read before a tool's own runs overwrite it.

    Returns {"success": True, "partition": {node: community}}, empty when the graph has none, or
    the failed response.
    """
    found = await gephi.request("GET", "/graph/nodes",
                                params={"columns": PARTITION_COLUMN, "limit": 10**9})
    if not found.get("success", True):
        return found
    return {"success": True, "partition": _partition_of(found.get("nodes") or [], "id")}


async def _restore_partition(had: dict[str, Any]) -> dict[str, Any] | None:
    """Write the partition a tool found back to modularity_class after its own runs.

    Returns None when it went back on every node, or when there was none to put back; otherwise
    the response that says why it did not.
    """
    if not had:
        return None
    written = await gephi.request("POST", "/graph/nodes/attributes", json_data={"updates": [
        {"id": node, "attributes": {PARTITION_COLUMN: value}} for node, value in had.items()]})
    if written.get("success", True) and not written.get("not_found"):
        return None
    return written


async def _restore_partition_to_the_end(had: dict[str, Any]) -> dict[str, Any] | None:
    """`_restore_partition`, run to the end even while the call is being cancelled.

    Returns what `_restore_partition` returns (None when the partition went back), or a failure
    when the restore could not finish within the cleanup bound."""
    async def restore() -> tuple[dict[str, Any] | None]:
        return (await _restore_partition(had),)

    done = await _shielded(restore)
    if done is None:
        return {"success": False, "error": "putting the partition back did not finish in time"}
    return done[0]


def _note_partition(result: dict[str, Any], had: dict[str, Any],
                    failed: dict[str, Any] | None) -> dict[str, Any]:
    """Say on a result what became of the partition modularity_class held before the call."""
    if failed is not None:
        result["modularity_class_restore_failed"] = (
            "The partition you had in modularity_class could not be put back, so the column now "
            "holds this call's last modularity run, not yours. Recompute or reload your "
            "partition before colouring by it or citing it.")
        result["modularity_class_restore_detail"] = failed
    elif had:
        result["modularity_class"] = (
            "restored: it holds the partition you had before this call. Gephi's Statistics "
            "panel still shows the score of this call's last modularity run.")
    return result


#: Per-node stability is written to this node column by gephi_community_stability.
STABILITY_COLUMN = "community_stability"
#: Above this many nodes, gephi_community_stability returns summaries instead of per-node lists.
LIST_NODES_UP_TO = 50


async def _stability_runs(runs: int, resolution: float
                         ) -> tuple[list[dict[str, Any]], int, bool] | dict[str, Any]:
    """Run detection `runs` times, each randomized, and read each partition back.

    Returns (partitions, reruns after non-convergence, whether every run was randomized), or the
    failed response that stopped it.
    """
    from gephi_mcp_viewer import parse_gexf

    partitions: list[dict[str, Any]] = []
    reruns = 0
    randomized = True
    deadline, slowest = MODULARITY_DEADLINE, 0.0
    for _ in range(runs):
        started = time.monotonic()
        mod = await _run_modularity(resolution, deadline, randomize=True)
        if not (isinstance(mod, dict) and mod.get("success")):
            return mod
        if "random" in (mod.get("unapplied_params") or []):
            randomized = False
        reruns += mod.get("reruns_after_nonconvergence", 0)
        if not mod.get("reruns_after_nonconvergence"):
            slowest = max(slowest, time.monotonic() - started)
            deadline = min(MODULARITY_DEADLINE, max(MODULARITY_MIN_DEADLINE, 20 * slowest))
        exported = await _export_gexf_inline()
        if not (isinstance(exported, dict) and exported.get("success")):
            return exported
        graph = parse_gexf(exported["content"], max_nodes=10**9)
        partition = _partition_of(graph["nodes"], "key")
        if not partition:
            return {"success": False,
                    "error": ("Ran community detection but could not read any partition back "
                              "from the graph. Gephi titles the column 'Modularity Class'; if "
                              "this build names it something else, the read-back needs "
                              "updating. Reporting nothing rather than an empty result, "
                              "because an empty result looks exactly like a stable one.")}
        partitions.append(partition)
    return partitions, reruns, randomized


@_tool(name="gephi_community_stability")
async def gephi_community_stability(runs: int = 20, resolution: float = 1.0,
                                    consensus_column: str = "consensus_community",
                                    core_column: str = "stable_core") -> str:
    """Run community detection repeatedly and report which groups actually hold up.

    Gephi reports one partition as though it were the answer. It is one draw: the same graph run
    again can give different communities, and the result shifts with the order the tables were
    imported and even after a layout has run. So a partition on its own cannot support a claim
    that a group exists. This runs detection `runs` times and measures how often each pair of
    nodes lands together.

    Returns the number of genuinely distinct partitions seen (relabellings do not count as
    different), a stability score per node, the least stable nodes by name, stable cores, and a
    consensus partition. A node's stability is the chance that a node grouped with it in one run
    is grouped with it in another: 1.0 means its community-mates never change, 0.5 means half of
    them do. `mean_stability` is the same chance pooled over every pair.

    Stable cores are the groups held together in at least 90% of runs; `stable_cores` gives their
    count, the share of nodes in one, and the largest sizes. Small stable cores appear even in a
    randomly wired network, so their number or coverage is not evidence of community structure:
    judge by `mean_stability` and by how large the biggest cores are, and name only large cores
    whose members make sense together.
    The consensus keeps pairs that agreed more often than not. On large sparse graphs those pairs
    can chain into one group of nodes that are rarely together; `consensus_warning` says when,
    and then the communities are loose.

    Both are written to their own columns (`consensus_community`, and `stable_core` with -1 for
    nodes in no core) rather than overwriting `modularity_class`, so the run you already had
    survives (gephi#2590). Each run rewrites `modularity_class`, so the partition it held is read
    first and written back after the runs; `modularity_class` in the reply says so, and
    `modularity_class_restore_failed` says when it could not be. On a graph with no partition
    before, the column is left holding the last run. Each node's stability goes to
    `community_stability`, ready to colour or size by. On graphs over 50 nodes the reply carries summaries and the least stable nodes, not
    every node's score or every group's members; those are on the graph.

    Use this before describing communities as a finding. Answers gephi#2968, which Gephi closed
    as not planned, so nothing else in this ecosystem can tell you whether your groups are real.
    """
    if runs < 2:
        return fmt({"success": False,
                    "error": ("runs must be at least 2: a single run is the thing you already "
                              "have, and says nothing about whether it is reproducible.")})

    # Every run below rewrites modularity_class, so what it holds now is read first and written
    # back afterwards, whether or not the runs succeed.
    before = await _current_partition()
    if not before.get("success", True):
        return fmt({"success": False,
                    "error": ("Could not read modularity_class before running, so nothing was "
                              "run: the runs overwrite that column, and a partition that was not "
                              "read first could not be put back."),
                    "detail": before})
    had = before["partition"]
    try:
        collected = await _stability_runs(runs, resolution)
    finally:
        # Also on a cancelled or crashed call: stopping the runs must not leave one of them in
        # the person's column.
        failed = await _restore_partition_to_the_end(had)
    if isinstance(collected, dict):
        return fmt(_note_partition(dict(collected), had, failed))
    partitions, reruns, randomized = collected

    result: dict[str, Any] = {"success": True, "resolution": resolution}
    result.update(consensus(partitions))
    if reruns:
        result["reruns_after_nonconvergence"] = reruns
    if not randomized:
        result["randomize_warning"] = (
            "Gephi's modularity did not accept the Randomize setting, so the runs were not "
            "randomized: they may repeat one answer, and agreement between them does not show "
            "that the communities are stable.")
    _note_partition(result, had, failed)
    if not had:
        # Nothing to protect, and the plugin cannot drop a column, so the last run stays: say
        # so, because it is one draw and the consensus column is the partition to use.
        result["modularity_class"] = ("holds the last of these runs; the graph had no partition "
                                      "before this call. Use the consensus column instead.")

    groups = result.get("consensus_groups") or []
    cores = result.pop("stable_core_groups", None) or []
    stability = result.get("node_stability") or {}
    if groups:
        added = {"success": True}
        for name, kind in ((consensus_column, "integer"), (core_column, "integer"),
                           (STABILITY_COLUMN, "double")):
            made = await gephi.request("POST", "/graph/columns/add",
                                       json_data={"name": name, "type": kind, "target": "node"})
            # A second run on the same graph finds its columns in place and writes over them.
            if not made.get("success", True) and "already exists" not in str(made.get("error")):
                added = made
        core_of = {node: index for index, core in enumerate(cores) for node in core}
        updates = [{"id": node, "attributes": {consensus_column: index,
                                               core_column: core_of.get(node, -1),
                                               STABILITY_COLUMN: stability.get(node, 1.0)}}
                   for index, group in enumerate(groups) for node in group]
        written = await gephi.request("POST", "/graph/nodes/attributes",
                                      json_data={"updates": updates})
        # Both responses used to be discarded, so a failed write was reported as a successful
        # one and the caller was told a column existed that did not. Report what happened.
        if added.get("success", True) and written.get("success", True):
            result["consensus_column"] = consensus_column
            result["consensus_communities"] = len(groups)
            result["core_column"] = core_column
            result["stability_column"] = STABILITY_COLUMN
        else:
            result["consensus_column"] = None
            result["consensus_write_failed"] = (
                "The consensus partition was computed but could not be written to the graph. "
                "The stability numbers above are unaffected; the column is absent.")
            result["consensus_write_detail"] = added if not added.get("success", True) else written

    # Per-node lists are for small graphs. On a large one they flood the reply; the same values
    # are on the graph, in the columns above.
    if len(stability) > LIST_NODES_UP_TO:
        result.pop("node_stability", None)
        result["consensus_group_sizes"] = [len(g) for g in result.pop("consensus_groups", [])[:10]]

    LEDGER.record("community_stability", runs=runs, resolution=resolution,
                  mean_stability=result.get("mean_stability"),
                  consensus_column=result.get("consensus_column"))
    # With the person's partition back in the column, this call's runs are not what the column
    # holds; the run is in the receipt under analyses with its resolution.
    put_back = bool(had) and not failed
    return await fmt_stat("modularity", result, record=not put_back, resolution=resolution)


async def _compute_profile(include_slow: bool = False) -> dict:
    """Compute the structural profile panel on the CURRENT workspace.

    Shared by gephi_profile_graph and gephi_whatif so metric computation lives
    in exactly one place. Returns the profile dict (nodes, edges, density,
    degree, components, isolates, weighted, flags, plus modularity/clustering
    and — when include_slow — distance). On a failed GEXF export it returns
    that failed response verbatim (it carries "success": False); a successful
    profile dict has no "success" key, so callers test
    `profile.get("success", True)` to tell them apart.
    """
    exported = await _export_gexf_inline()
    if not exported.get("success"):
        return exported
    from gephi_mcp_viewer import parse_gexf
    from gephi_mcp_viewer.profile import structural_profile

    graph = parse_gexf(exported["content"], max_nodes=10**9)
    profile = structural_profile(graph)
    await _name_time_columns(profile)
    # The profile establishes, in passing, the one fact the caveat layer cannot afford to fetch
    # on the statistics path. Keeping it is what lets the edge-weight caveats ever fire.
    note_weights_vary(bool(profile.get("weighted")))

    # The run below rewrites modularity_class; the export above holds what was there, which goes
    # back so profiling never replaces a partition the person already had.
    had = _partition_of(graph["nodes"], "key")
    failed = None
    try:
        mod = await _run_modularity()
    finally:
        failed = await _restore_partition_to_the_end(had)
    _note_partition(profile, had, failed)
    if mod.get("success"):
        profile["modularity"] = {k: mod[k] for k in ("modularity", "communities") if k in mod}
    cc = await gephi.request("POST", "/statistics/clustering-coefficient", json_data={})
    if cc.get("success"):
        for k in ("average_clustering_coefficient", "clustering_coefficient", "average"):
            if k in cc:
                profile["clustering_coefficient"] = cc[k]
                break
    # Observed over the configuration model's expectation: a rough guide only, since Gephi's
    # figure averages each node's clustering while the expectation is for transitivity.
    expected = profile.get("clustering_expected_random", 0)
    observed = profile.get("clustering_coefficient")
    if observed is not None and expected:
        profile["clustering_vs_random"] = round(float(observed) / expected, 2)
        profile["clustering_vs_random_note"] = _CLUSTERING_RATIO_NOTE
    if include_slow and profile["nodes"] <= 3000:
        dist = await gephi.request("POST", "/statistics/avg-path-length", json_data={})
        if dist.get("success"):
            profile["distance"] = {k: dist[k] for k in ("diameter", "radius") if k in dist}
            # Gephi names it average_path_length; the profile has always called it avg_path_length.
            if "average_path_length" in dist:
                profile["distance"]["avg_path_length"] = dist["average_path_length"]
    return _carry_filter_warning(exported, profile)


_CLUSTERING_RATIO_NOTE = (
    "A rough ratio: Gephi's average clustering (each node's own, averaged) over the clustering a "
    "random graph with these degrees is expected to have overall (transitivity). The two "
    "measures part ways on graphs with hubs, so read it as a rough guide; "
    "gephi_compare_to_random tests clustering against chance.")


@_tool(name="gephi_profile_graph")
async def gephi_profile_graph(include_slow: bool = False) -> str:
    """Profile the whole graph in ONE call — run this first, before analyzing.

    Returns a compact quantitative picture: size, density, degree distribution
    (including gini — degree inequality, 0 equal to 1 winner-take-all — and
    assortativity — negative means hub-and-spoke wiring), connectivity
    (components, isolates), weight distribution when weights carry signal
    (weights.heavy_tailed means the strongest ties will dominate a force
    layout: log-transform weights or lower edgeWeightInfluence before laying
    out), reciprocity for directed graphs (the share of ties that are returned;
    low means people address hubs rather than converse with them), plus
    Gephi-computed modularity (community count and score; random graphs with the
    same degrees score 0.3-0.6, so the score alone never shows strong communities:
    run gephi_community_stability; a partition already in modularity_class is put back
    afterwards) and clustering coefficient with its
    random-graph expectation
    (clustering_vs_random is a rough ratio, observed over expected for this
    exact degree sequence, counting each node's distinct neighbours whichever
    way and however often the ties are stored; it divides average clustering
    by expected transitivity, two different measures, so quote it as rough,
    never the raw coefficient alone, and use gephi_compare_to_random to test
    clustering against chance).
    Auto-raised flags (fragmentation, hub dominance, likely hairball,
    heavy-tailed weights, strong disassortativity, mostly one-way ties) each name their fix — act
    on them before choosing layout parameters. One call = one approval prompt
    instead of six.

    centralization.degree is Freeman's degree centralization, from 0 (every node has as many
    contacts as any other) to 1 (a star). It counts each node's distinct contacts: direction,
    repeated ties and self-loops are set aside. Null below three nodes.
    degree.top_5pct_edge_share is the share of all ties that touch the best-connected 5% of
    nodes (at least one node); a tie between two of them counts once.

    `type_signals` lists what the structure suggests about the KIND of network: two_mode
    (the nodes split into two sets with ties only between them), all_ties_returned (a
    directed graph where every tie has its reverse, usually mutual ties stored both ways),
    negative_weights, self_loops, time, and weight_meaning (asked of every weighted graph:
    stronger or farther?). Each carries its evidence, a reading and one question. Structure
    shows what a network could be, never what it is: ask the person the questions before
    choosing metrics, and never state a type as a fact.

    USE IT TO GUIDE EVERYTHING DOWNSTREAM, together with the person's own
    description of their data: their description supplies meaning (what nodes
    and ties are, what they want to learn); this profile supplies measurement.
    Read both before choosing a layout (purpose table), a sizing metric, or a
    coloring — and turn the person's expectations into hypothesis tests (if
    they expect X to organize the network, check it against the partition
    baseline instead of assuming). Present a short plain-language first
    reading, then ask the two or three questions the numbers raise (the flags
    are candidates). THE FIRST READING IS PROVISIONAL: present impressions as
    things to check together, never findings; pair each pattern with a rival
    explanation; close with 2-3 places to look and let the person choose; no
    verdict language before a check has run with them. The goal is to help
    people explore their data, not to hand them conclusions.

    include_slow: also compute average path length / diameter (skipped by
    default; expensive on large graphs — only sensible under ~3k nodes).
    """
    profile = await _compute_profile(include_slow)
    if not profile.get("success", True):
        return fmt(profile)  # GEXF export failed
    profile["success"] = True
    return fmt(profile)

@_tool(name="gephi_list_statistics")
async def gephi_list_statistics() -> str:
    """List every statistic available in this Gephi instance, by name.

    Includes Gephi's built-ins AND any installed plugin that provides a metric
    (e.g. the Leiden Algorithm plugin from the Gephi plugin portal). Run any of
    them with gephi_run_statistic.
    """
    return fmt(await gephi.request("GET", "/statistics/available"))

@_tool(name="gephi_run_statistic")
async def gephi_run_statistic(name: str, params: dict[str, Any] | None = None) -> str:
    """Run any available statistic by name — including installed plugin metrics.

    With Gephi AI plugin 1.4.0+, statistics run through Gephi's Statistics panel, which shows
    each one running, its result and its report, and lets the user cancel it. Dynamic
    statistics (# Nodes, # Edges, Degree and Clustering Coefficient over time) need a network
    with time data and params {"window": ..., "tick": ...} in the network's time units (the
    width of each time slice and the step between slices); without them they are refused, and
    the error gives the network's time range.

    `name` matches an entry from gephi_list_statistics (case-insensitive).
    A statistic that is already running is refused ("already running"); wait for it, or
    call gephi_stop_statistic and run it again.
    `params`: optional {property: value} map set on the statistic before it runs
    (setters, bare fields, and enums-by-name all work). Results land in
    node/edge columns as usual (check gephi_list_columns, then size or color by
    the new column). This is the plugin-ecosystem passthrough: install a metric
    plugin in Gephi (Tools > Plugins) and it is immediately runnable here.
    `panel_result` (plugin 1.5.0+) is the line Gephi's Statistics panel shows for the run,
    when the statistic gives one: the headline for a plugin metric with no named field in the
    reply. It is display text and may be rounded; prefer the named fields when both exist.

    Plugin statistics configured by a UI dialog usually NEED params (their
    fields start null/zero). Verified example, the CWTS Leiden plugin:
    name="Leiden algorithm", params={"algorithm": "Leiden", "qualityFunction":
    "Modularity", "resolution": 1.0, "nIterations": 10, "nRestarts": 5}.
    If a run errors mid-execution, check gephi_health_check: a statistic that
    crashes while holding the graph lock can freeze Gephi's own UI (restart
    Gephi if graph_lock_stats shows readers stuck above zero).
    """
    return fmt(await gephi.request("POST", "/statistics/run",
                                   json_data=_body(name=name, params=params),
                                   timeout=SLOW_REQUEST_TIMEOUT))

@_tool(name="gephi_find_shortest_path")
async def gephi_find_shortest_path(source: str, target: str, weighting: Literal["none", "distance", "strength"] = "none",
                                   follow_direction: bool = True,
                                   mark_column: str | None = None) -> str:
    """Find the shortest path between two nodes (by id): the chain of nodes that links them.

    `weighting`: "none" counts steps (the usual reading of "how far apart"); "distance"
    reads each edge's weight as its length (kilometres, minutes); "strength" reads a
    heavier edge as a closer tie (frequent contact, many co-authored papers), so strong
    ties count as short. Pick by what the weights mean; ask when unsure.
    Directed edges are followed forwards only unless `follow_direction` is False.
    `equally_short_paths` says how many different paths share this length: when it is
    above 1, this path is one of several, so do not present its middle nodes as the only
    link. `mark_column` writes true/false into a node and an edge column, so the path
    can be coloured with gephi_color_by_partition.
    """
    body = _body(source=source, target=target, weighting=weighting,
                 follow_direction=follow_direction, mark_column=mark_column)
    return fmt(await gephi.request("POST", "/graph/shortest-path", json_data=body))


@_tool(name="gephi_stop_statistic")
async def gephi_stop_statistic() -> str:
    """Stop a statistic that is still running in Gephi (a slow betweenness, path length,
    or plugin metric on a large network). The stopped run writes nothing, so the columns
    keep their earlier values. Interrupting a statistic's call from the chat stops it in
    Gephi as well; this tool is for a run started elsewhere or left running. Statistics
    that offer no way to stop them are named in `cannot_stop`."""
    return fmt(await gephi.stop_statistics())

@_tool(name="gephi_compute_degree")
async def gephi_compute_degree() -> str:
    """Compute degree, in-degree and out-degree for every node: how many ties each has. The
    cheapest centrality and the first to run; prefer it to betweenness on very large graphs
    when the question is simply who has the most ties.
    """
    return await fmt_stat("degree", await gephi.request("POST", "/statistics/degree"))

@_tool(name="gephi_compute_betweenness")
async def gephi_compute_betweenness() -> str:
    """Compute betweenness/closeness centrality, eccentricity, diameter, radius, avg path length.

    This is all-pairs shortest paths (O(n*m)) — it is the slowest built-in metric
    and scales steeply: near-instant at 1k nodes, ~15s at 5k, ~1min at 10k. It runs
    with an extended timeout; on very large graphs (tens of thousands of nodes)
    expect a wait, and consider whether degree or PageRank answers the question more
    cheaply."""
    return await fmt_stat("betweenness",
                          await gephi.request("POST", "/statistics/betweenness",
                                              timeout=SLOW_REQUEST_TIMEOUT))

@_tool(name="gephi_compute_pagerank")
async def gephi_compute_pagerank() -> str:
    """Compute PageRank for every node: importance from being tied to important nodes, following
    edge direction on directed graphs. Stores 'pageranks' on nodes. Use it for influence or
    prestige; use betweenness for brokers between groups.
    """
    return await fmt_stat("pagerank", await gephi.request("POST", "/statistics/pagerank"))

@_tool(name="gephi_compute_connected_components")
async def gephi_compute_connected_components() -> str:
    """Compute connected components: which nodes can reach each other. Stores 'componentnumber' on
    nodes. Run it before path-based measures, which treat separate components as infinitely
    far apart; gephi_extract_giant_component keeps only the largest one.
    """
    return fmt(await gephi.request("POST", "/statistics/connected-components"))

@_tool(name="gephi_compute_clustering_coefficient")
async def gephi_compute_clustering_coefficient() -> str:
    """Compute the local clustering coefficient for every node: the share of a node's neighbours
    that are linked to each other. Stores 'clustering' on nodes. For whether the network is
    more clustered than chance, read clustering_vs_random from gephi_profile_graph instead.
    """
    return await fmt_stat("clustering_coefficient",
                          await gephi.request("POST", "/statistics/clustering-coefficient"))

@_tool(name="gephi_compute_avg_path_length")
async def gephi_compute_avg_path_length() -> str:
    """Compute the average shortest path length across all node pairs.

    All-pairs shortest paths (O(n*m)), as slow as betweenness on large graphs; runs
    with an extended timeout."""
    return await fmt_stat("avg_path_length",
                          await gephi.request("POST", "/statistics/avg-path-length",
                                              timeout=SLOW_REQUEST_TIMEOUT))

@_tool(name="gephi_compute_hits")
async def gephi_compute_hits() -> str:
    """Compute HITS hub and authority scores, for directed graphs where pointing to good sources
    (hubs) differs from being pointed to by them (authorities). Stores 'Authority' and 'Hub'
    on nodes. On an undirected graph both scores are the same; use PageRank instead.
    """
    return fmt(await gephi.request("POST", "/statistics/hits"))

@_tool(name="gephi_compute_eigenvector")
async def gephi_compute_eigenvector(iterations: int = 1000) -> str:
    """Compute eigenvector centrality. Stores 'eigencentrality' on nodes.

    iterations: how long Gephi iterates. Gephi's own default of 100 stops before the values
    settle on some networks and can put the wrong node first, so this runs 1,000 by
    default (about 3 seconds on 5,000 nodes). Values can still differ from an exact
    calculation by up to about a tenth: do not rank on small differences, and compare with
    PageRank when the order matters.
    """
    return await fmt_stat("eigenvector",
                          await gephi.request("POST", "/statistics/run",
                                              json_data={"name": "Eigenvector Centrality",
                                                         "params": {"numRuns": iterations}},
                                              timeout=SLOW_REQUEST_TIMEOUT),
                          iterations=iterations)


# ─── Filters ─────────────────────────────────────────────────

@_tool(name="gephi_filter_by_degree")
async def gephi_filter_by_degree(min: int = 0, max: int = 0, dry_run: bool = False) -> str:
    """Filter the graph by node degree range, removing nodes outside it. Destructive.

    max=0 means no upper limit. dry_run=True reports how many nodes would be removed.
    Removal is permanent (reset_filters does not restore deleted nodes), but an undo
    snapshot is taken automatically before a real run — gephi_undo restores the graph
    as it was. For a scoped, non-destructive filter instead, `gephi_apply_filter` with
    action="select" (visible-only) or "new_workspace" (subgraph copy) leaves the
    original intact.
    """
    undo = await _auto_snapshot("filter_by_degree") if not dry_run else False
    result = await gephi.request("POST", "/filter/degree",
                                 json_data={"min": min, "max": max, "dry_run": dry_run})
    return fmt(_with_undo(result, undo) if not dry_run else result)

@_tool(name="gephi_filter_by_edge_weight")
async def gephi_filter_by_edge_weight(min: float = 0, max: float = 0, dry_run: bool = False) -> str:
    """Filter the graph by edge weight range, removing edges outside it. Destructive.

    max=0 means no upper limit. dry_run=True reports how many edges would be removed.
    A real run auto-snapshots first; gephi_undo reverses it.
    """
    undo = await _auto_snapshot("filter_by_edge_weight") if not dry_run else False
    result = await gephi.request("POST", "/filter/edge-weight",
                                 json_data={"min": min, "max": max, "dry_run": dry_run})
    return fmt(_with_undo(result, undo) if not dry_run else result)

@_tool(name="gephi_remove_isolates")
async def gephi_remove_isolates(dry_run: bool = False) -> str:
    """Remove all isolated nodes (degree 0). Destructive; auto-snapshots first
    (gephi_undo reverses it). dry_run=True counts them (would_remove) and changes
    nothing. Isolates can be a finding, so say what would go before removing them."""
    if dry_run:
        refused = await _needs_plugin((1, 4, 0), "A dry run of remove_isolates")
        if refused:
            return fmt(refused)
        return fmt(await gephi.request("POST", "/filter/remove-isolates", json_data={"dry_run": True}))
    undo = await _auto_snapshot("remove_isolates")
    return fmt(_with_undo(await gephi.request("POST", "/filter/remove-isolates"), undo))

@_tool(name="gephi_extract_ego_network")
async def gephi_extract_ego_network(node_id: str, depth: int = 1) -> str:
    """Keep only a node and its neighbors within `depth`; remove everything else.
    Destructive; auto-snapshots first (gephi_undo reverses it)."""
    undo = await _auto_snapshot("extract_ego_network")
    return fmt(_with_undo(await gephi.request("POST", "/filter/ego-network",
                                              json_data={"node_id": node_id, "depth": depth}),
                          undo))

@_tool(name="gephi_extract_giant_component")
async def gephi_extract_giant_component() -> str:
    """Keep only the largest connected component; remove all smaller ones.
    Destructive; auto-snapshots first (gephi_undo reverses it)."""
    undo = await _auto_snapshot("extract_giant_component")
    return fmt(_with_undo(await gephi.request("POST", "/filter/giant-component"), undo))

@_tool(name="gephi_reset_filters")
async def gephi_reset_filters() -> str:
    """Turn off the filters on the visible graph and show the full graph again, also in Gephi's
    Filters panel. Data is untouched: select filters only hide. Filters that copied a subgraph
    into a new workspace or wrote a column are not undone by this.
    """
    return fmt(await gephi.request("POST", "/filter/reset"))


@_tool(name="gephi_list_filters")
async def gephi_list_filters() -> str:
    """List every filter available in this Gephi instance, with its settable properties.

    Covers the built-in topology filters (Degree Range, K-core, Giant Component,
    Ego Network, Neighbors, Edge Weight, …) AND a per-column attribute filter for
    each node/edge column currently in the graph, named by kind and column (e.g.
    "Equal: group String (Node)", "Non-null: email String (Node)") — so the exact
    set depends on what columns exist. Pass names exactly as listed.
    Each entry gives name, category, description, and `properties` (name + type)
    so you know what to pass to gephi_apply_filter. Range-typed properties take a
    [low, high] pair. This is the discovery step before applying an arbitrary
    filter, the same way gephi_list_statistics precedes gephi_run_statistic.
    """
    return fmt(await gephi.request("GET", "/filter/list"))


@_tool(name="gephi_apply_filter")
async def gephi_apply_filter(name: str, params: dict[str, Any] | None = None,
                             action: _FilterAction = "select", column: str | None = None,
                             dry_run: bool = False) -> str:
    """Apply a filter by name — the general-purpose filter tool.

    name matches an entry from gephi_list_filters (case-insensitive). params is a
    {property: value} map for that filter's properties (see the filter's
    `properties` in gephi_list_filters); a Range property takes a [low, high]
    pair, e.g. params={"range": [2, 10]}. If a property name doesn't
    match, the error lists the valid ones.

    action decides what happens with the matches:
    - "select" (default): filter the visible graph non-destructively (a
      GraphView — the underlying data is untouched; reset with
      gephi_reset_filters). Returns node/edge counts before and after.
    - "new_workspace": materialize the filtered subgraph into a new workspace.
      Prefer this when filtering repeatedly on a large graph — a visible-only
      filter keeps the hidden elements resident in memory, so chained filters
      can grow memory unbounded; exporting to a fresh workspace and working
      there avoids that.
    - "column": write filter membership into a boolean column named `column`
      (required for this action) instead of hiding anything — useful for
      marking "matches" to color or size by afterward. This writes a column and is not
      covered by the automatic undo snapshot: take gephi_snapshot first if the person may
      want it undone.

    This compiles a plain-language filtering intent ("nodes with degree ≥ 5 in
    the giant component", "only where type = X") into the right Gephi filter:
    pick the filter from gephi_list_filters, set its properties, choose the
    action. For AND, OR or NOT across several conditions, use gephi_apply_filters.

    `dry_run`=True counts what would stay and what would go (nodes_kept,
    nodes_removed, ...) and changes nothing; use it to tell the user what a filter
    will hide before applying it.
    """
    if dry_run:
        spec: dict[str, Any] = {"name": name}
        if params is not None:
            spec["params"] = params
        return fmt(await gephi.request("POST", "/filter/combine",
                                       json_data={"filters": [spec], "dry_run": True}))
    return fmt(await gephi.request("POST", "/filter/apply",
                                   json_data=_body(name=name, params=params,
                                                   action=action, column=column)))


@_tool(name="gephi_apply_filters")
async def gephi_apply_filters(filters: list[dict[str, Any]], combine: Literal["all", "any"] = "all",
                              action: _CombineFilterAction = "select", column: str | None = None,
                              dry_run: bool = False) -> str:
    """Apply several filters together, e.g. "degree at least 3 AND in community 2" or
    "Country is Peru OR Country is Chile".

    Each entry in `filters` is {"name": ..., "params": {...}} as for gephi_apply_filter,
    plus "exclude": true to keep the opposite of what that filter keeps (NOT).
    `combine`: "all" keeps what every filter keeps (AND), "any" what at least one keeps (OR).
    `action` is as for gephi_apply_filter: "select" (hide the rest, reversible with
    gephi_reset_filters), "new_workspace", or "column" (write membership into `column`; the
    automatic undo snapshot does not cover it, so take gephi_snapshot first if the person may
    want it undone).
    `dry_run`=True only counts what would stay and what would go; run it first and tell
    the user before hiding a large part of the network. The combined query appears in
    Gephi's Filters panel, so the user can adjust it there.
    """
    body = _body(filters=filters, combine=combine, action=action, column=column, dry_run=dry_run)
    return fmt(await gephi.request("POST", "/filter/combine", json_data=body))


@_tool(name="gephi_set_time_from_columns")
async def gephi_set_time_from_columns(start: str | None = None, end: str | None = None,
                                      target: _Table = "node", date_format: str | None = None) -> str:
    """Give nodes (or edges, target="edge") their time from a start column and/or an end
    column, so the network gains time data: Gephi's timeline, gephi_time_slice and the
    dynamic statistics then work.

    Columns holding numbers (years, for instance) are used as they are. Columns holding
    dates as text need `date_format`, a Java date pattern such as "yyyy-MM-dd" or
    "dd/MM/yyyy". A missing start means "from the beginning", a missing end "still
    present". Changes the network; an undo snapshot is taken first (gephi_undo reverses it).
    """
    body = _body(start=start, end=end, target=target, date_format=date_format)
    return fmt(await _snapshot_then("set_time_from_columns", "/time/from-columns", body))


@_tool(name="gephi_time_slice")
async def gephi_time_slice(start: float, end: float) -> str:
    """Open the network as it was between `start` and `end` in a new workspace: the nodes
    present at some moment in that window, and the edges present then between them.
    Nodes and edges without time data count as always present. The network itself and
    Gephi's timeline stay as they were; gephi_switch_workspace goes back.

    Use it to compare periods: slice each one, then run the same statistics in each
    workspace (gephi_compare_workspaces lines them up). Time-varying attribute values
    keep their full history in the slice. Needs time data (see gephi_get_timeline; add it
    with gephi_set_time_from_columns)."""
    return fmt(await gephi.request("POST", "/time/slice", json_data={"start": start, "end": end}))


@_tool(name="gephi_get_timeline")
async def gephi_get_timeline() -> str:
    """Report the graph's dynamic/timeline state (read-only).

    Returns graph_is_dynamic (does the data carry a time attribute), the time
    bounds (time_min/time_max) and format, the dynamic_columns the timeline
    recognizes, and the timeline's enabled/interval state. Use it to check
    whether an imported graph is dynamic and over what time range.

    To look at one period, gephi_time_slice opens it in a new workspace. Gephi's
    timeline itself is left to the user: moving it from outside destabilizes Gephi's
    drawing, so no tool drives it. A network without time data can get it from start
    and end columns with gephi_set_time_from_columns.
    """
    return fmt(await gephi.request("GET", "/timeline"))


@_tool(name="gephi_edit_column")
async def gephi_edit_column(column: str, action: Literal["delete", "rename", "convert", "fill_empty", "clear"],
                            target: _Table = "node",
                            value: str | None = None, type: _ColumnType | None = None,
                            new_name: str | None = None) -> str:
    """Tidy one column of the node table (or the edge table, target="edge").

    `action`:
    - "delete": remove the column.
    - "rename": give it `new_name`.
    - "convert": change its type to `type` (string, integer, long, float, double,
      boolean), e.g. numbers imported as text. Values that cannot be read as the new
      type become empty; the reply counts them in `values_lost`, so tell the user.
    - "fill_empty": write `value` into every empty cell, leaving filled ones alone.
    - "clear": empty every cell.
    The column is found by id or title. Gephi's own columns (id, label, time) cannot be
    deleted, renamed or converted. An undo snapshot is taken first (gephi_undo reverses it);
    a refused edit changes nothing and keeps the earlier undo point.
    """
    body = _body(column=column, action=action, target=target, value=value, type=type,
                 new_name=new_name)
    return fmt(await _snapshot_then("edit_column", "/datalab/column/edit", body))


@_tool(name="gephi_column_value_frequencies")
async def gephi_column_value_frequencies(column: str, target: _Table = "node") -> str:
    """Count how often each value appears in a column — the value distribution.

    Returns {value: count} for the given column, plus distinct_values and total.
    Use it to understand a categorical column before coloring/partitioning by it
    (how many groups, how skewed), to spot data-entry variants (the same place
    spelled three ways shows as three near-identical keys), or to sanity-check a
    computed column. target is "node" (default) or "edge".
    """
    return fmt(await gephi.request("POST", "/datalab/frequencies",
                                   json_data={"target": target, "column": column}))


@_tool(name="gephi_detect_duplicates")
async def gephi_detect_duplicates(column: str, target: _Table = "node",
                                  case_sensitive: bool = False) -> str:
    """Find groups of nodes (or edges) that share a value in one column.

    Returns duplicate_groups — a list of id-lists, one per value held by two or
    more elements — and group_count. The classic use is deduplication: find the
    nodes that are really the same entity (same email, same normalized name),
    then merge them with gephi_merge_nodes. case_sensitive=False (default)
    treats "Alice"/"alice" as the same; set True to keep them distinct. This
    only reports; it changes nothing.
    """
    return fmt(await gephi.request("POST", "/datalab/duplicates",
                                   json_data={"target": target, "column": column,
                                              "case_sensitive": case_sensitive}))


@_tool(name="gephi_merge_nodes")
async def gephi_merge_nodes(ids: list[str], into: str | None = None) -> str:
    """Merge several nodes into one, reassigning their edges. Destructive.

    Combines the given node ids into a single node (their edges are reattached
    to it), then deletes the others. `into` picks which id survives as the merged
    node (default: the first in `ids`). Only the survivor's own label and column
    values are kept: copy anything you need from the others first. A tie the
    survivor already has to the same node (same type and direction) is dropped with
    its weight, not added to it; `edges_dropped` counts them, and which weight stays
    can depend on the order of `ids`. A tie between two merged nodes becomes a tie
    from the survivor to itself. Pair with gephi_detect_duplicates: detect the
    groups, then merge each group. An undo snapshot is taken automatically first,
    so gephi_undo reverses a bad merge — but only the most recent one (one-level
    undo), so verify each merge before doing the next.
    """
    undo = await _auto_snapshot("merge_nodes")
    return fmt(_with_undo(await gephi.request("POST", "/datalab/merge-nodes",
                                              json_data=_body(ids=ids, into=into)), undo))


@_tool(name="gephi_create_regex_column")
async def gephi_create_regex_column(column: str, new_column: str, regex: str,
                                    target: _Table = "node") -> str:
    """Add a boolean column flagging rows whose value matches a regex.

    For each node/edge, tests `column`'s value against `regex` and writes
    True/False into a new column named `new_column` — without hiding anything.
    The regex must match the WHOLE value: "Dept-.*" flags every label starting
    "Dept-", ".*smith.*" every value containing "smith". The reply counts the
    rows that matched. Use it to mark a subset for later coloring/sizing/filtering.
    target is "node" (default) or "edge". Errors on an invalid regex.
    """
    return fmt(await gephi.request("POST", "/datalab/regex-column",
                                   json_data={"target": target, "column": column,
                                              "new_column": new_column, "regex": regex}))

@_tool(name="gephi_clear_graph")
async def gephi_clear_graph() -> str:
    """Remove all nodes and edges. The project/workspace stay open. Destructive;
    auto-snapshots first (gephi_undo brings the graph back)."""
    undo = await _auto_snapshot("clear_graph")
    return fmt(_with_undo(await gephi.request("POST", "/graph/clear"), undo))

@_tool(name="gephi_edge_thickness_by_weight")
async def gephi_edge_thickness_by_weight(min_thickness: float = 1, max_thickness: float = 5) -> str:
    """Draw each edge's thickness in proportion to its weight, so heavier ties stand out in the
    view and in exports. Changes only how edges are drawn, not the data. Check the weights
    mean strength first (gephi_profile_graph reports heavy-tailed weights). The legend keys it
    as edge width on the weights.
    """
    return _fmt_styled(await gephi.request("POST", "/appearance/edge/thickness-by-weight",
                                           json_data={"min_thickness": min_thickness,
                                                      "max_thickness": max_thickness}),
                       "edge_thickness_by_weight", column="weight",
                       min_thickness=min_thickness, max_thickness=max_thickness)


# ─── Preview ─────────────────────────────────────────────────

@_tool(name="gephi_get_preview_settings")
async def gephi_get_preview_settings() -> str:
    """Get current preview/rendering settings (background, labels, edge style, opacity, ...)."""
    return fmt(await gephi.request("GET", "/preview/settings"))

@_tool(name="gephi_set_preview_settings")
async def gephi_set_preview_settings(settings: dict[str, Any]) -> str:
    """Set preview/rendering settings used for export (PNG/PDF/SVG).

    settings is a {property: value} map, e.g. {"background.color": "#ffffff",
    "node.label.show": true, "edge.thickness": 2}. Valid property names are the
    keys returned by gephi_get_preview_settings.
    """
    result = await gephi.request("POST", "/preview/settings", json_data=settings)
    applied = result.get("properties_set")
    if result.get("success") and applied is not None and applied < len(settings):
        result["warning"] = (
            f"only {applied} of {len(settings)} properties matched — check the "
            "property names against gephi_get_preview_settings (unknown names are "
            "silently ignored)")
    coloured = [i["column"] for i in LEDGER.legend_items() if i["channel"] == "edge colour"]
    if (result.get("success") and coloured and "edge.color" in settings
            and settings["edge.color"] != "original"):
        result["edge_colour_note"] = (
            f"Edges were coloured by {', '.join(map(str, coloured))}, and edge.color "
            f"{settings['edge.color']!r} draws over those colours in every export, so the legend "
            "leaves their key out. Set edge.color back to \"original\" to show them.")
    return fmt(result)


# ─── Export ──────────────────────────────────────────────────

async def _derive_partition_colours(column: str, edges: bool = False) -> dict[str, str] | None:
    """Read the colour each group actually carries, from the graph rather than from assumption.

    When no palette is passed, Gephi assigns one and never reports it back, so the mapping is
    known but its colours are not. Reading them off the nodes is the only way a swatch can be
    trusted; inventing one would produce a legend that confidently mislabels the map.
    """
    exported = await _export_gexf_inline()
    if not (isinstance(exported, dict) and exported.get("success") and exported.get("content")):
        return None
    from gephi_mcp_viewer import parse_gexf
    return _partition_colours(parse_gexf(exported["content"], max_nodes=10**9), column, edges)


def _partition_colours(graph: dict, column: str, edges: bool = False) -> dict[str, str] | None:
    """Each group's colour as drawn, from a parsed graph: the first node (or edge, with `edges`)
    of each group decides.

    The column is resolved the way the viewer resolves it (by id or title), so a column that only
    looks like the named one is never read.
    """
    from gephi_mcp_viewer import resolve_column_key
    key = resolve_column_key(graph, column, edges=edges)
    groups: dict[str, str] = {}
    for item in graph["edges" if edges else "nodes"]:
        value = (item.get("attributes") or {}).get(key)
        if value is None or str(value) in groups:
            continue
        match = re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", str(item.get("color") or ""))
        if match:
            r, g, b = (int(v) for v in match.groups())
            groups[str(value)] = f"#{r:02x}{g:02x}{b:02x}"
    return groups or None


def _is_partition(item: dict) -> bool:
    """A colour mapping by groups, whose swatches are read back: not a ranking's gradient."""
    return (item["channel"] in ("node colour", "edge colour") and bool(item.get("column"))
            and not item.get("palette"))


async def _resolved_legend_items(items: list[dict], graph: dict | None = None) -> list[dict]:
    """The legend items with each colour partition's swatches read back from the graph.

    Gephi assigns a palette itself when none is given and never reports which one, so the
    colours are read off the nodes. Every legend this server draws goes through here, so two
    exports of the same session show the same entries. Given a parsed `graph`, the swatches
    come from it, and only its groups are listed: a file's legend then describes that file.
    """
    resolved = []
    for item in items:
        partition = _is_partition(item)
        edges = item["channel"] == "edge colour"
        if graph is not None and partition:
            drawn = _partition_colours(graph, item["column"], edges) or {}
            kept = ({k: v for k, v in item["groups"].items() if k in drawn}
                      if item.get("groups") else drawn)
            resolved.append({**item, "groups": kept} if kept else
                            {k: v for k, v in item.items() if k != "groups"})
            continue
        if item.get("groups") or not partition:
            resolved.append(item)
            continue
        groups = await _derive_partition_colours(item["column"], edges)
        resolved.append({**item, "groups": groups} if groups else item)
    return resolved


@_tool(name="gephi_export_legend")
async def gephi_export_legend(file: str) -> str:
    """Write a legend for the current map as SVG, so an export can be read without you present.

    A Gephi export is coloured circles with no key. This draws the key from the mappings applied
    in this session: which column each visual channel encodes, the groups and their swatches, and
    the column values a size mapping runs between (Gephi reports them; a key whose values are
    unknown says "low to high", and an edge width key always does). Swatch colours are read back from the graph, because Gephi
    assigns a palette itself when none is given and never reports which one.

    An edge colour key is drawn only while the export draws edges in their own colour (preview
    edge.color "original"); otherwise left_out says why it was dropped.

    Refuses when nothing was mapped through these tools. Styling done by hand in the Gephi window
    is invisible here, and a legend guessed from an unknown appearance would be confidently wrong,
    which is worse for a published figure than having no legend at all.

    Pair it with a PNG or PDF export, or splice it into an SVG one. Answers gephi/gephi#511.
    """
    items, left_out = await _drop_blended_edge_colour(LEDGER.legend_items())
    if not items and left_out:
        return fmt({"success": False, "error": left_out})
    if not items:
        return fmt({"success": False,
                    "error": ("Nothing to put in a legend: no colour, size, or width mapping has "
                              "been applied through these tools in this session. Anything styled "
                              "by hand in the Gephi window is not visible here, so a legend would "
                              "be a guess. Apply a mapping (gephi_color_by_partition, "
                              "gephi_size_by_ranking) and try again.")})

    resolved = await _resolved_legend_items(items)
    document = legend_document(resolved)
    if document is None:  # cannot happen: resolved holds every item, and items is not empty
        return fmt({"success": False, "error": "Nothing to put in a legend."})
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    try:
        Path(file).write_text(document, encoding="utf-8")
    except OSError as exc:
        return fmt({"success": False, "error": f"Could not write {file}: {exc}"})
    result: dict[str, Any] = {"success": True, "file": file, "items": resolved}
    if left_out:
        result["left_out"] = left_out
    return fmt(result)


@_tool(name="gephi_export_figure")
async def gephi_export_figure(
    file: str,
    title: str,
    subtitle: str | None = None,
    partition_column: str | None = None,
    extra_channels: list[dict] | None = None,
    notes: list[str] | None = None,
    detail_column: str | None = None,
    width: int = 2400,
    height: int = 2400,
) -> str:
    """Write the map and its legend as one figure, as a PDF on US Letter pages and a PNG at 300 dpi.

    gephi_export_png writes a map with no key and gephi_export_legend writes a key with no
    map; joining them has been left to whoever is driving, so the caveats that make a figure
    honest get remembered or not. This does the joining and keeps them attached.

    What it will not do is invent the parts only you can supply. `title` is a claim about the
    world and `notes` are the reading rules a stranger needs ("disc placement means nothing",
    "absent from the harvest is not the same as silent"); both are written down, never
    generated. That is the same refusal gephi_export_legend already makes about swatches.

    Colour and size come from the mappings made through these tools. `partition_column` also
    reads the colour each group actually carries off the graph, so a reopened project or a
    palette Gephi chose itself still gets a correct key.

    `extra_channels` carries a channel this server does not own, such as a shape mapping added
    by a plugin. Give it {"channel": "shape", "column": "...", "items": [{"label": ...,
    "glyph": "circle|square|triangle|diamond|star|pentagon|hexagon|cross", "note": ...,
    "stat": ...}]}. Naming a glyph rather than a plugin keeps this coupled to nothing.

    `detail_column` adds a second page of magnified crops, one per value of that column, cut
    at the export's own resolution. The mapping from graph coordinates to pixels is derived
    from the image and then checked against it; if the check fails the page is dropped and the
    result says so, because a crop that is subtly misaligned still looks plausible.
    """
    from PIL import Image as _Image

    import figure as _figure
    from gephi_mcp_viewer import parse_gexf

    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    base = Path(file)
    if base.suffix.lower() in (".pdf", ".png"):
        base = base.with_suffix("")
    notes = list(notes or [])
    warnings: list[str] = []

    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "map.png"
        exported = await gephi.request("POST", "/export/png",
                                       json_data={"file": str(raw), "width": width,
                                                  "height": height})
        if not (isinstance(exported, dict) and exported.get("success")):
            return fmt({"success": False, "error": "Map export failed", "detail": exported})
        if not raw.exists():
            return fmt({"success": False,
                        "error": f"Gephi reported success but wrote no file at {raw}"})
        map_image = _Image.open(raw)
        map_image.load()

    # One read of the graph serves the swatches, the diagnostics and the crops.
    graph = None
    gexf = await _export_gexf_inline()
    if isinstance(gexf, dict) and gexf.get("success") and gexf.get("content"):
        graph = parse_gexf(gexf["content"], max_nodes=10**9)

    def colours_for(column: str, edges: bool = False) -> dict[str, str] | None:
        return _partition_colours(graph, column, edges) if graph else None

    channels: list[dict] = []
    recorded, blended = await _drop_blended_edge_colour(LEDGER.legend_items())
    if blended:
        warnings.append(blended)
    for item in recorded:
        entry = dict(item)
        if _is_partition(entry) and not entry.get("groups"):
            derived = colours_for(entry["column"], entry["channel"] == "edge colour")
            if derived:
                entry["groups"] = derived
        channels.append(entry)

    if partition_column:
        derived = colours_for(partition_column)
        if derived:
            known = next((c for c in channels if c.get("column") == partition_column), None)
            if known is not None:
                known["groups"] = derived
            else:
                channels.insert(0, {"channel": "node colour", "column": partition_column,
                                    "groups": derived})
        else:
            warnings.append(
                f"No colours could be read back for '{partition_column}'; the column may not "
                "exist or its nodes may be uncoloured. The legend omits that channel rather "
                "than guessing one.")

    for extra in (extra_channels or []):
        for item in extra.get("items") or []:
            glyph = str(item.get("glyph", "circle")).lower()
            if glyph not in _figure.GLYPHS:
                return fmt({"success": False,
                            "error": f"Unknown glyph {glyph!r} in extra_channels; expected one "
                                     f"of {', '.join(_figure.GLYPHS)}"})
        channels.append(extra)

    if not channels:
        return fmt({"success": False,
                    "error": ("Nothing to put in a legend: no colour or size mapping has been "
                              "applied through these tools, no partition_column was given to "
                              "read colours back from the graph, and no extra_channels were "
                              "declared. A figure with an empty key is worse than none.")})

    # The composer draws whatever Gephi currently renders, so an unstyled map
    # becomes an unreadable figure without complaint. Run the same diagnostics
    # gephi_visual_qa runs and hand back what they say.
    if graph:
        try:
            diagnosis = gephi_mcp_viewer.analyze_graph(
                graph, partition_column=partition_column,
                categorical_column=LEDGER.colour_partition())
            for problem in diagnosis.get("warnings") or []:
                warnings.append(f"map: {problem}")
        except Exception as exc:  # diagnostics must never block the figure
            logging.getLogger(__name__).debug("figure diagnostics failed: %s", exc)

    pages = [_figure.compose(map_image, title, subtitle, channels, notes)]

    if detail_column:
        page, problem = _detail_page(map_image, graph, detail_column)
        if page is not None:
            pages.append(page)
        else:
            warnings.append(problem)

    try:
        written = _figure.write(pages, base)
    except OSError as exc:
        return fmt({"success": False, "error": f"Could not write {base}: {exc}"})

    result = {"success": True, **written,
              "channels": channels,
              "notes": notes}
    if warnings:
        result["warnings"] = warnings
    if not notes:
        result["reminder"] = ("No notes were given. A figure that leaves its reading rules "
                              "unstated invites the reader to over-read it; pass `notes` with "
                              "what the layout does and does not mean.")
    return fmt(result)


def _detail_page(map_image: Any, graph: dict | None, column: str):
    """Build the magnified-crops page, or explain why it cannot be trusted."""
    import figure as _figure

    if not graph:
        return None, "Detail page skipped: the graph could not be read back to locate groups."
    nodes = graph["nodes"]

    to_pixel = _figure.position_transform(nodes, _figure.content_box(map_image))
    if to_pixel is None:
        return None, ("Detail page skipped: the node positions have no extent to map onto the "
                      "image, or the drawn area is too small to hold the largest node.")

    hit = _figure.transform_hit_rate(map_image, nodes, to_pixel)
    if hit < 0.5:
        return None, (f"Detail page skipped: only {hit:.0%} of sampled nodes landed on drawn "
                      "pixels, so the crop boxes could not be trusted. A misaligned crop still "
                      "looks plausible, which is why it is dropped rather than shipped.")

    wanted = column.replace("_", "").replace(" ", "").lower()
    resolved = next((k for node in nodes for k in (node.get("attributes") or {})
                     if k.replace("_", "").replace(" ", "").lower() == wanted), None)
    if resolved is None:
        return None, f"Detail page skipped: no node column named '{column}'."

    boxes = _figure.group_boxes(nodes, resolved, to_pixel)
    if not boxes:
        return None, f"Detail page skipped: column '{column}' held no values."
    boxes = dict(sorted(boxes.items(),
                        key=lambda kv: -((kv[1][2] - kv[1][0]) * (kv[1][3] - kv[1][1])))[:6])
    return _figure.detail_page(
        map_image, boxes, f"Detail: {column}",
        "Same map, magnified at the export's own resolution."), ""


@_tool(name="gephi_session_receipt")
async def gephi_session_receipt(file: str | None = None) -> str:
    """Report how the current figure was made, ready to paste into a methods section.

    Gephi does not record which layout ran with which settings, or which statistics produced which
    columns, so six months later a figure cannot be explained or reproduced. This returns that
    record: the visual mappings in force, the statistics run and the parameters they ran under,
    the layout and its settings, and the plugin and server versions.

    `analyses` lists each partition comparison, community-stability run and edge-sensitivity
    check with its headline numbers. `earlier` keeps the records of graphs that were on screen before in this session
    (each with `ended_by`: an import, another workspace, a time slice), so that work is not
    lost; they do not describe the graph on screen now.

    The record covers what went through these tools. Work done by hand in the Gephi window is not
    visible here, and the receipt says so rather than letting silence read as completeness.
    """
    receipt: dict[str, Any] = {"success": True}
    receipt.update(LEDGER.receipt())
    health = await gephi.request("GET", "/health")
    receipt["versions"] = {
        # Never null: a receipt is provenance, and a blank version reads as though the
        # question was never asked rather than as though the answer was unavailable.
        "server": __version__ or "unknown (not an installed distribution)",
        "plugin": health.get("version") if isinstance(health, dict) else None,
    }
    if file:
        if (problem := _make_output_folder(file)):
            return fmt({"success": False, "error": problem})
        try:
            Path(file).write_text(json.dumps(receipt, indent=2), encoding="utf-8")
            receipt["file"] = file
        except OSError as exc:
            return fmt({"success": False, "error": f"Could not write {file}: {exc}"})
    return fmt(receipt)




@_tool(name="gephi_export_gexf")
async def gephi_export_gexf(file: str | None = None) -> str:
    """Export the graph to GEXF (preserves attributes, positions, and viz properties).

    With a file path, writes to disk. Without one, returns the GEXF document
    inline in the response's "content" field (plugin 1.2.1+) — no file round-trip.
    """
    if file and (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    return fmt(await (_export_gexf_to_file(file) if file else _export_gexf_inline()))

@_tool(name="gephi_export")
async def gephi_export(file: str, format: str) -> str:
    """Export the graph in any format Gephi supports, by name — the general exporter.

    format is the exporter name: `vna`, `pajek`, `dl` (UCINET interchange),
    `spreadsheet` (for non-technical readers), `gdf`, `gml`, `json`, plus
    `gexf`/`graphml`/`csv`. A file extension such as `net` also works. The common visual/graph
    formats keep their dedicated tools (gephi_export_gexf, gephi_export_png,
    gephi_export_csv, …); reach for this when you need one of the interchange
    formats they don't cover, e.g. handing the network to UCINET (`vna`/`dl`) or
    Pajek (`pajek`), or giving a collaborator a spreadsheet. Errors listing the
    known formats if the name isn't recognized.
    """
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    return fmt(await gephi.request("POST", "/export/format",
                                   json_data={"file": file, "format": format}))

@_tool(name="gephi_export_png")
async def gephi_export_png(file: str, width: int = 1920, height: int = 1080) -> str:
    """Export the graph visualization as PNG. Run a layout first to position nodes.

    Default rendering yields near-invisible output; before exporting: (1) size nodes
    with gephi_size_by_ranking (e.g. degree, default range); (2) colour groups with
    gephi_color_by_partition; (3) call gephi_set_preview_settings with
    {"edge.color": "#D0D0D0", "edge.opacity": 90, "edge.thickness": 1.0,
    "edge.curved": false, "node.opacity": 100, "node.border.width": 0.3,
    "arrow.size": 0}, light neutral edges so the groups read first (leave out edge.color if
    edges were coloured by a column, which needs it "original"). Then export, look
    at the image, and fix what is unreadable before declaring done.
    """
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    return fmt(await gephi.request("POST", "/export/png",
                                   json_data={"file": file, "width": width, "height": height}))

@_tool(name="gephi_export_screenshot")
async def gephi_export_screenshot(file: str, scale: int = 2, transparent_background: bool = False) -> str:
    """Screenshot the live Gephi canvas as the analyst sees it, selection and
    camera included. Captures selection highlighting, hover state, and current
    camera framing through Gephi's own screenshot feature. Use this instead of gephi_export_png whenever the
    figure needs to show what the analyst is currently looking at, most importantly
    an active selection: gephi_export_png renders the graph's stored data through
    Gephi's Preview pipeline, which has no concept of selection at all and can only
    fake it by recoloring nodes (the rest of the map stays at full strength instead
    of dimming). This tool captures the real rendered frame, so a box-drag selection
    shows dimmed-unselected / vivid-selected exactly as the person sees it.

    Tradeoff: this is the interactive Overview renderer, not the publication-quality
    Preview renderer gephi_export_png uses (no edge bundling, plainer typography), so
    a screenshot may look visually rougher than Preview-based exports. Use
    gephi_export_png for clean data-driven figures; use this specifically when
    selection state (or exactly what's on screen) needs to be in the image.

    scale: an integer multiplier on the current on-screen canvas size (Gephi's
    screenshot API takes a scale factor, not literal width/height like
    gephi_export_png). 2 is a reasonable default for print-quality output.
    transparent_background: if true, exports with a transparent background instead
    of Gephi's current canvas background.

    Desktop only; the Overview window must be visible (not minimized) since this
    reads the actual rendered pixels.
    """
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    return fmt(await gephi.request("POST", "/export/screenshot",
                                   json_data={"file": file, "scale": scale,
                                              "transparent_background": transparent_background}))

@_tool(name="gephi_export_pdf")
async def gephi_export_pdf(file: str) -> str:
    """Export the graph visualization as a PDF on a US Letter page: landscape (11 x 8.5 in) when
    the layout is wider than it is tall, portrait (8.5 x 11 in) otherwise."""
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    return fmt(await gephi.request("POST", "/export/pdf", json_data={"file": file}))

@_tool(name="gephi_export_svg")
async def gephi_export_svg(file: str) -> str:
    """Export the finished map as SVG, a vector image that stays sharp at any size and can be edited
    in Illustrator or Inkscape. Renders through Gephi's Preview settings; ship it with a
    caption. For a raster image use gephi_export_png, for print gephi_export_pdf.
    """
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    return fmt(await gephi.request("POST", "/export/svg", json_data={"file": file}))

@_tool(name="gephi_export_graphml")
async def gephi_export_graphml(file: str) -> str:
    """Export the graph to GraphML, the XML format most network libraries read (NetworkX, igraph,
    yEd), with nodes, edges and their columns. To reopen the map in Gephi with its layout and
    styling exactly as they are, use gephi_export_gexf, Gephi's own format.
    """
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    return fmt(await gephi.request("POST", "/export/graphml", json_data={"file": file}))

@_tool(name="gephi_export_csv")
async def gephi_export_csv(file: str, separator: str = ",", target: Literal["nodes", "edges", "both"] = "nodes") -> str:
    """Export the graph's tables to CSV for spreadsheets and other tools: the node table, the edge
    table, or both (target). Carries every column, including computed statistics. For a file
    another network tool should open, prefer gephi_export_gexf or gephi_export_graphml.
    """
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    return fmt(await gephi.request("POST", "/export/csv",
                                   json_data={"file": file, "separator": separator, "target": target}))

@_tool(name="gephi_focus_view")
async def gephi_focus_view(mode: Literal["graph", "zero", "node", "edge", "region"] = "graph", id: str | None = None,
                           source: str | None = None, target: str | None = None,
                           x: float | None = None, y: float | None = None,
                           w: float | None = None, h: float | None = None,
                           zoom: float | None = None,
                           select: list[str] | None = None) -> str:
    """Move Gephi Desktop's camera to direct the human viewer's attention.

    Use this in teaching/demo sessions so the person watching Gephi sees what you
    are working on: mode "graph" fits the whole graph, "node" centers on a node
    (id), "edge" on an edge (source+target), "region" on a rectangle (x, y, w, h in
    graph coordinates). Optional select highlights nodes visually (empty list
    clears the selection); zoom sets the zoom level. Call it after layouts, before
    narrating a cluster, or when saying "watch this part". Desktop only; returns an
    error when no visualization is available (headless).

    `select` is for VISUAL HIGHLIGHTING only (drawing the viewer's eye), not for
    setting up a selection you will read back. It switches Gephi's engine into
    "custom selection" mode, a separate mode from the rectangle box-drag the
    person uses to point, and confirmed unreliable to read back afterward via
    gephi_get_selection (Gephi's own selection-mode bookkeeping does not clean up
    the switch symmetrically). The response's `selected` count is verified at
    the moment of this call, but do not rely on it still being readable in a
    later call. For anything you need to read back, rely on the human's real
    box-drag selection (gephi_get_selection), not this parameter.
    """
    return fmt(await gephi.request("POST", "/view/focus",
                                   json_data=_body(mode=mode, id=id, source=source,
                                                   target=target, x=x, y=y, w=w, h=h,
                                                   zoom=zoom, select=select)))


@_tool(name="gephi_set_selection_mode")
async def gephi_set_selection_mode(mode: Literal["rectangle", "direct", "disable", "off"] = "rectangle") -> str:
    """Set how the human's mouse selects nodes in the Gephi window.

    This removes the one manual step the pointing feature (gephi_get_selection)
    otherwise requires: normally the person has to click the dashed-square
    rectangle-selection icon before they can box-select nodes. Call this with
    mode="rectangle" at the START of a teaching/watch-along session so pointing
    just works — they can immediately drag a box and gephi_get_selection reads
    it.

    mode: "rectangle" (drag a box to select — the persistent mode that pointing
    relies on), "direct" (click/mouse-radius selection), or "disable" (turn
    selection off). Desktop only; errors when no visualization is available
    (headless).
    """
    return fmt(await gephi.request("POST", "/view/selection", json_data={"mode": mode}))


@_tool(name="gephi_get_perspective")
async def gephi_get_perspective() -> str:
    """List Gephi Desktop's perspectives (tabs) and which one is active.

    Perspectives are the top-level tabs: Overview (the graph canvas), Data
    Laboratory (the node/edge tables), and Preview (the export-styling view).
    Returns the selected perspective plus the full list, each with name and
    display_name. Pair with gephi_switch_perspective to move the human's view
    to the right tab before discussing it. Desktop only.
    """
    return fmt(await gephi.request("GET", "/perspective"))


@_tool(name="gephi_switch_perspective")
async def gephi_switch_perspective(name: str) -> str:
    """Switch Gephi Desktop to a different perspective (tab) by name.

    name matches a perspective's name or display_name from gephi_get_perspective
    (case-insensitive) — typically "Overview", "Data Laboratory", or "Preview".
    Use in teaching mode to bring the human to the view you're about to talk
    about (e.g. switch to Data Laboratory before walking through the attribute
    table). Desktop only.
    """
    return fmt(await gephi.request("POST", "/perspective/switch", json_data={"name": name}))


@_tool(name="gephi_get_selection")
async def gephi_get_selection(clear: bool = False) -> str:
    """Read the nodes the human has SELECTED in the Gephi window — pointing,
    made legible.

    Call this whenever the person uses deictic words about the canvas: "these",
    "this group", "the ones I selected", "what did I grab?". Their selection is
    the answer; do not ask them to type node names.

    How the human points: the first call to this tool turns box-drag selection on
    (gephi_set_selection_mode with "rectangle" does it up front), so they can drag a
    box around nodes on the Overview canvas, and the selection persists until they box
    elsewhere, with no need to hunt for a toolbar tool. (If they switched to another mouse mode, the
    dashed-square rectangle icon in the thin left toolbar turns it back on; plain
    hover highlighting is transient and does not register.)

    Returns selected_now (the current persistent selection, capped at 200 with
    selected_count giving the true total), plus canvas state — rectangle_selection
    (is box-drag active), selection_enabled, and zoom — so an empty selection can
    be explained rather than left silent. Also returns clicks, a journal of node
    clicks (usually empty; selected_now is the primary channel). clear=True empties
    the click journal only; the live selection always reflects the canvas. Desktop only.

    Only reliably reads back the human's real box-drag (rectangle) selection.
    A selection set programmatically via gephi_focus_view's `select` parameter
    is NOT guaranteed to still be here — that parameter switches Gephi into a
    separate "custom selection" engine mode that does not interoperate cleanly
    with this read path (confirmed unreliable; do not chain the two).
    """
    return fmt(await gephi.request(
        "GET", f"/selection?clear={'true' if clear else 'false'}"))


@_tool(name="gephi_visual_qa")
async def gephi_visual_qa(partition_column: str | None = None) -> str:
    """Run visual-design diagnostics on the current graph. Cheap; use it often.

    Call BEFORE styling with partition_column set (e.g. "group", "modularity_class")
    to verify a claimed grouping is topologically real — if the verdict is "none",
    coloring by it would mislead; compute real communities instead. Call again AFTER
    styling/layout — always with partition_column when the graph has communities —
    to catch invisible node sizes, near-white colors, gradient color schemes, and
    to get the export dimensions that match the layout's shape
    (extent.suggested_export). Fix every warning before the final export.

    Layout-quality outputs: partition.separation measures how spatially mixed the
    partition is in the CURRENT layout (mean intra-community pair distance over
    mean random pair distance; 1.0 = fully mixed, near 0 = tight distinct
    clusters) — compare it across parameter changes instead of eyeballing PNGs,
    and quote the before/after when explaining an adjustment. extent.outliers
    lists nodes far outside the main cloud (the hub-and-spoke bounding-box
    blowout); when present, suggested_export already frames the main cloud, so
    export with it rather than hand-cropping. Non-finite positions (an exploded
    layout) are warned about and excluded from all extent math.
    """
    fd, path = tempfile.mkstemp(suffix=".gexf")
    os.close(fd)
    try:
        result = await _export_gexf_to_file(path)
        if not result.get("success", False):
            return fmt(result)
        graph = gephi_mcp_viewer.parse_gexf(path, max_nodes=1000000)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(path)
    return fmt(gephi_mcp_viewer.analyze_graph(graph, partition_column=partition_column,
                                              categorical_column=LEDGER.colour_partition()))


@_tool(name="gephi_label_clusters")
async def gephi_label_clusters(partition_column: str,
                               names: dict[str, str] | None = None,
                               caption_scale: float = 1.0,
                               prefer: str = "degree",
                               restore: bool = False) -> str:
    """Caption each cluster by labeling only its most salient (top-degree) node.

    The visual network analysis move for naming regions: every other label is
    blanked, each cluster's hub gets the cluster's name (from `names`, keyed by
    the partition value, e.g. {"1.0": "Engineering"}) or keeps its own label if
    no name is given, and preview switches to labeled mode with a white outline.
    Hubs sit near their cluster's center of gravity, so the caption lands on the
    region. caption_scale multiplies the auto-computed caption size (1.5-2 for
    louder, map-style captions); prefer="size" anchors captions on the visually
    largest node instead of the highest-degree one. Original labels are saved to
    a `label_backup` node attribute (never overwritten on repeat runs);
    restore=True puts everything back and hides labels again.
    """
    fd, path = tempfile.mkstemp(suffix=".gexf")
    os.close(fd)
    try:
        result = await _export_gexf_to_file(path)
        if not result.get("success", False):
            return fmt(result)
        graph = gephi_mcp_viewer.parse_gexf(path, max_nodes=1000000)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(path)

    # Labels go to Gephi in one request, through the node table's Label column. One request per
    # node took minutes on a graph of a few thousand nodes.
    if restore:
        originals = [{"id": n["key"], "attributes": {"Label": n["attributes"]["label_backup"]}}
                     for n in graph["nodes"] if n["attributes"].get("label_backup") is not None]
        if originals:
            put_back = await gephi.request("POST", "/graph/nodes/attributes",
                                           json_data={"updates": originals})
            if not put_back.get("success", False):
                return fmt(put_back)
        await gephi.request("POST", "/preview/settings",
                            json_data={"node.label.show": False})
        return fmt({"success": True, "restored": len(originals)})

    hubs = gephi_mcp_viewer.pick_cluster_hubs(graph, partition_column, prefer=prefer)
    if not hubs:
        return fmt({"success": False,
                    "error": f"no nodes carry the attribute '{partition_column}'"})
    label_by_key = {n["key"]: n["attributes"].get("label_backup") or n["label"]
                    for n in graph["nodes"]}
    labeled = {str(group): {"node": key, "label": (names or {}).get(str(group), label_by_key[key])}
               for group, key in hubs.items()}
    caption_of = {entry["node"]: entry["label"] for entry in labeled.values()}

    # The backup and the new label of a node travel together, so a label is never blanked
    # without its original saved.
    updates = []
    for n in graph["nodes"]:
        attributes = {"Label": caption_of.get(n["key"], "")}
        if n["attributes"].get("label_backup") is None:
            attributes["label_backup"] = n["label"]
        updates.append({"id": n["key"], "attributes": attributes})
    written = await gephi.request("POST", "/graph/nodes/attributes", json_data={"updates": updates})
    if not written.get("success", False):
        return fmt(written)
    blanked = len(updates) - len(caption_of)

    # Two Gephi label facts drive this recipe: with proportional size OFF the
    # renderer clamps labels to the node's bounds (captions can never outgrow
    # the hub), and with it ON the font multiplies by node size — which works in
    # our favor, since caption hosts are the biggest hubs. Base font still
    # scales with layout extent (fonts render in graph-coordinate space).
    xs = [n["x"] for n in graph["nodes"]] or [0.0]
    ys = [n["y"] for n in graph["nodes"]] or [0.0]
    extent_long = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    font_size = max(12, int(extent_long / 200 * caption_scale))
    await gephi.request("POST", "/preview/settings", json_data={
        "node.label.show": True, "node.label.proportinalSize": True,
        "node.label.font": f"Arial {font_size} Bold",
        "node.label.outline.size": max(4.0, font_size / 5),
        "node.label.outline.opacity": 95.0, "node.label.avoidOverlap": True})
    return fmt({"success": True, "labeled": labeled, "blanked": blanked,
                "caption_font": font_size})


@mcp.resource("ui://gephi/graph-view", name="gephi-graph-view",
              mime_type="text/html;profile=mcp-app")
def gephi_graph_view_app() -> str:
    """Static MCP App page that renders graph data pushed by the host."""
    return gephi_mcp_viewer.build_app_html()

def _preview_for_view(result: dict) -> dict | None:
    """Normalize Gephi's preview settings for the in-chat view so it draws the
    way Gephi's own export would (opacities as 0-1, the edge color mode as-is).
    Returns None when the settings could not be read; the app then uses defaults."""
    if not result.get("success", True):
        return None
    st = result.get("settings") or result
    if "edge.opacity" not in st:
        return None
    return {
        "edge_opacity": float(st.get("edge.opacity", 100.0)) / 100.0,
        "edge_curved": bool(st.get("edge.curved", False)),
        "edge_color": st.get("edge.color", "mixed"),
        "edge_thickness": float(st.get("edge.thickness", 1.0)),
        "node_border_width": float(st.get("node.border.width", 1.0)),
        "node_opacity": float(st.get("node.opacity", 100.0)) / 100.0,
        "label_show": bool(st.get("node.label.show", False)),
        "arrow_size": float(st.get("arrow.size", 3.0)),
    }


@_tool(name="gephi_view_graph",
          meta={"ui": {"resourceUri": "ui://gephi/graph-view"}})
async def gephi_view_graph(max_nodes: int = 1500, title: str = "Network view",
                           caption_column: str | None = None,
                           caption_names: dict[str, str] | None = None) -> CallToolResult:
    """Render the current graph as an interactive in-chat view (MCP App).

    In hosts that render MCP Apps (e.g. Claude Desktop chat) this displays an
    interactive visualization inline: pan, zoom, hover labels, click a node for
    its attributes. IMPORTANT — if your host did NOT render a visual (you only
    see this result as text/data), build an interactive visualization yourself
    from the result's structuredContent using the host's native visual surface
    (widget, canvas, artifact): every node carries x, y, color, size, label, and
    attributes, so no recomputation is needed. Prefer that over showing a PNG;
    inline PNGs render small. Run a layout first so nodes are positioned.
    Graphs larger than max_nodes are trimmed to the highest-degree nodes.
    """
    fd, path = tempfile.mkstemp(suffix=".gexf")
    os.close(fd)
    try:
        result = await _export_gexf_to_file(path)
        if not result.get("success", False):
            return CallToolResult(
                content=[TextContent(type="text", text=fmt(result))], is_error=True)
        graph = gephi_mcp_viewer.parse_gexf(path, max_nodes=max_nodes)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(path)

    if graph["truncated"]:
        summary = (f"Interactive view rendered with the {len(graph['nodes'])} highest-degree of "
                   f"{graph['node_count_total']} nodes ({len(graph['edges'])} edges shown). "
                   f"Raise max_nodes to show more.")
    else:
        summary = (f"Interactive view rendered: {graph['node_count_total']} nodes and "
                   f"{graph['edge_count_total']} edges.")
    summary += (" If no visual appeared in this client, render structuredContent yourself "
                "as an interactive visualization (native widget/canvas/artifact — nodes "
                "have x, y, color, size); avoid falling back to a static PNG.")
    structured = {**graph, "title": title}
    if caption_column:
        # Callers pass a column id (modularity_class); node attributes are keyed
        # by title (Modularity Class). Hand the app the key that is actually there.
        structured["captions"] = {
            "column": gephi_mcp_viewer.resolve_column_key(graph, caption_column),
            "names": caption_names or {}}
    preview = _preview_for_view(await gephi.request("GET", "/preview/settings"))
    if preview:
        structured["preview"] = preview
    return CallToolResult(
        content=[TextContent(type="text", text=summary)],
        structured_content=structured,
    )


@_tool(name="gephi_export_web_map")
async def gephi_export_web_map(file: str, caption: str, columns: list[str] | None = None,
                               anonymous: bool = False, title: str = "Network map",
                               max_nodes: int = web_map.DEFAULT_MAX_NODES,
                               allow_trim: bool = False) -> str:
    """Write the map as one HTML file anyone can open in a browser, offline, to explore it.

    For sharing with collaborators, research participants, or readers of a paper's
    supplementary materials: the reader can drag and scroll to move around, search node labels,
    and click a node to see its ties and the columns you chose to share. Nothing loads from the
    network. Run a layout and apply colour and size first; the file shows them as they are.

    `file` must be an absolute path (or start with ~), because this server writes it.

    What goes in is your choice, because the file outlives this conversation. Node ids never go
    in: a node with no label of its own is shown as "Node n"; a label that repeats its id (a
    CSV import copies it) is a label and goes in, and `label_note` counts those nodes so you can
    ask whether to export anonymously. `columns` names the node columns whose values a reader
    may see (by id or title; an exact name always wins over a loose match, and a loose name that
    fits two columns is refused); with
    none, nodes show only their labels. `anonymous=true` replaces every label with "Node 1",
    "Node 2", ..., for networks whose labels are people's names. Edges carry only their ends,
    weight and colour. The result lists the columns written, so you can confirm what the file
    shares before sending it on.

    `caption` is required and shown on the page: what the nodes and ties are, the layout, and
    what colour and size encode. The legend is the one gephi_export_legend draws, for mappings
    on shared columns (and the edge weight) only; a mapping on a column you did not share is
    left out, and the result says so.

    Graphs over `max_nodes` (5,000) are refused unless `allow_trim=true`, which keeps the
    highest-degree nodes and says on the page how much of the graph it shows. With a Gephi
    filter on, the file holds what the filter leaves visible, and the page and `filter_warning`
    say how much of the whole graph that is.

    Returns {success, file, nodes, edges, columns, anonymous, trimmed, filtered, legend,
    legend_left_out, filter_warning?, label_note?}.
    The export is recorded in gephi_session_receipt.
    """
    from defusedxml.ElementTree import ParseError

    from gephi_mcp_viewer import parse_gexf, resolve_column_key

    if not caption or not caption.strip():
        return fmt({"success": False,
                    "error": "A shared map needs a caption: what the nodes and ties are, the "
                             "layout, and what colour and size encode."})
    if max_nodes < 1:
        return fmt({"success": False, "error": "max_nodes must be at least 1."})
    file = os.path.expanduser(file)
    if not os.path.isabs(file):
        # This server writes the file itself, so a relative path would land wherever the server
        # happens to run, and the receipt could not say where the data went.
        return fmt({"success": False,
                    "error": f"file must be an absolute path (or start with ~): {file}"})
    fd, gexf_path = tempfile.mkstemp(suffix=".gexf")
    os.close(fd)
    try:
        exported = await _export_gexf_to_file(gexf_path)
        if not exported.get("success", False):
            return fmt(exported)
        try:
            graph = parse_gexf(gexf_path, max_nodes=max_nodes if allow_trim else 10**9)
        except (ParseError, ValueError, IndexError) as exc:
            return fmt({"success": False,
                        "error": f"Gephi's GEXF export could not be read ({exc}), so no map was "
                                 "written. Try gephi_export_gexf to see what Gephi writes."})
    finally:
        with contextlib.suppress(OSError):
            os.unlink(gexf_path)
    if not allow_trim and graph["node_count_total"] > max_nodes:
        return fmt({"success": False,
                    "error": f"The graph has {graph['node_count_total']} nodes; the limit is "
                             f"{max_nodes}. Pass allow_trim=true to keep the {max_nodes} "
                             "highest-degree nodes, or raise max_nodes."})
    # The plugin exports the graph a Gephi filter leaves visible, and says so; the page then
    # states how much of the whole network it holds.
    filter_warning = None
    full_nodes, full_edges = exported.get("full_node_count"), exported.get("full_edge_count")
    if (exported.get("filter_active") and exported.get("view", "visible") == "visible"
            and isinstance(full_nodes, int) and isinstance(full_edges, int)):
        graph.update(filtered=True, node_count_total=full_nodes, edge_count_total=full_edges)
        filter_warning = (f"A filter is active in Gephi, so the map holds the "
                          f"{len(graph['nodes'])} nodes it leaves visible, of {full_nodes} "
                          "in the whole graph; the page says so. Reset the filter first to "
                          "share the whole network.")
    try:
        payload = web_map.select(graph, columns=columns, anonymous=anonymous)
    except web_map.WebMapError as exc:
        return fmt({"success": False, "error": str(exc)})

    shared = set(payload["columns"])
    kept, left_out, edge_left_out = [], [], []
    for item in LEDGER.legend_items():
        column = str(item.get("column") or "")
        on_weight = item["channel"].startswith("edge") and column.strip().lower() == "weight"
        if on_weight:
            kept.append(item)
        elif item["channel"].startswith("edge"):
            # Edges share only their ends and weights: an edge column's values never go in.
            edge_left_out.append(column)
        elif resolve_column_key(graph, column) in shared:
            kept.append(item)
        else:
            left_out.append(column)
    legend_svg = None
    if kept:
        document = legend_document(await _resolved_legend_items(kept, graph))
        legend_svg = document.split("?>", 1)[1].strip() if document else None
    notes = []
    if left_out:
        notes.append(f"Left out of the legend: the mapping on {', '.join(left_out)}, because "
                     "that column is not shared in this map. Add it to `columns` to include "
                     "its legend.")
    if edge_left_out:
        notes.append(f"Left out of the legend: the edge colours by {', '.join(edge_left_out)}, "
                     "because the map shares no edge column, only each edge's ends and weight; "
                     "its groups would name that edge column's values. Say what the edge "
                     "colours mean in the caption if the reader needs it.")
    if notes:
        legend_note = " ".join(notes)
    elif not kept:
        legend_note = ("There is no colour or size mapping recorded in this session, so the map "
                       "has no legend. Styling done by hand in Gephi cannot be read back.")
    else:
        legend_note = None

    try:
        page = web_map.render(payload, title=title, caption=caption, legend_svg=legend_svg)
    except web_map.WebMapError as exc:
        return fmt({"success": False, "error": str(exc)})
    if (problem := _make_output_folder(file)):
        return fmt({"success": False, "error": problem})
    target = Path(file)
    try:
        # Written beside the target and moved into place, so a reader never sees half a file.
        fd, temp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(page)
            os.replace(temp, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temp)
            raise
    except OSError as exc:
        return fmt({"success": False, "error": f"Could not write {file}: {exc}"})

    shown = payload["shown"]
    LEDGER.record("web_map", file=file, columns=payload["columns"], anonymous=anonymous,
                  nodes=shown["nodes"], edges=shown["edges"], trimmed=shown["trimmed"],
                  filtered=shown["filtered"])
    result = {"success": True, "file": file, "nodes": shown["nodes"], "edges": shown["edges"],
              "columns": payload["columns"], "anonymous": anonymous,
              "trimmed": shown["trimmed"], "filtered": shown["filtered"],
              "legend": legend_svg is not None, "legend_left_out": legend_note}
    if filter_warning:
        result["filter_warning"] = filter_warning
    if not anonymous and (id_labels := web_map.id_labels(graph)):
        result["label_note"] = (f"{id_labels} node{'s' if id_labels != 1 else ''} in the map "
                                f"{'have labels that are' if id_labels != 1 else 'has a label that is'} "
                                "the same as the node id, so those ids are in the file as "
                                "labels. If they are names or addresses, export again with "
                                "anonymous=true.")
    return fmt(result)


# ─── Text ─────────────────────────────────────────────────────

@_tool(name="gephi_text_to_network")
async def gephi_text_to_network(text: str | list[str], window_size: int = 4,
                                min_edge_weight: float = 0.0,
                                extra_stopwords: list[str] | None = None,
                                pos_filter: str | None = None,
                                min_word_frequency: int = 1,
                                merge_phrases: bool = False,
                                self_referential_threshold: float = 0.5,
                                exclude_self_referential: bool = False,
                                context_snippets: int = 0,
                                clear_existing: bool = False) -> str:
    """Convert free text into a word co-occurrence network and load it into Gephi.

    Words are lemmatized and stopwords removed; an edge connects two words
    that appear within `window_size` tokens of each other, weighted by
    proximity (closer words get a stronger edge). The result is a normal
    Gephi graph, so every other tool here (layout, community detection,
    gephi_visual_qa, teachback) applies to it exactly as it would to any
    other network, with no special-casing needed.

    Pass a list of strings, not one concatenated string, whenever the input
    is naturally many separate units — article titles, survey responses,
    transcript turns, tweets. The co-occurrence window resets at each list
    item; it never bridges from the end of one document into the start of
    the next. Concatenating first and passing a single string will silently
    manufacture edges between the last word of one document and the first
    word of the next.

    Before trusting the result, check stats.self_referential_candidates —
    words appearing in an unusually large share of documents (the corpus's
    own subject name, or generic prose scaffolding in full-text corpora)
    will dominate the graph as a hub without discriminating anything, and
    raw frequency rank alone is not a reliable way to catch this: a word can
    be edged out of a top-N-by-count list by rarer, more topical words and
    still be the single most universal word in the corpus. Add any flagged
    candidate to extra_stopwords and rebuild rather than reporting it as a
    finding.

    Do not assume every high document-frequency word is generic scaffolding
    though — on real data, a word appearing in ~40-50% of documents is
    genuinely ambiguous: a legitimate topical hub word and a truly generic
    one can land at nearly the same document ratio, and graph-structural
    signals (degree, edge-weight concentration) don't reliably separate them
    either. A word can also be a genuine but minor sub-topic hiding inside
    what looks like scaffolding overall — on one real corpus, a word read as
    filler from two arbitrary example sentences, but its single
    highest-count document used it 184 times and turned out to be a genuine
    article specifically about that word's own subject; a blanket exclusion
    would have discarded that real sub-topic along with the actual noise.
    This has to be read, not computed: rebuild with context_snippets=2-3 (excerpts
    come from each word's highest-count documents first, precisely to catch
    concentration like this) and check each candidate's peak_document_count
    too — scaffolding words rarely repeat more than a dozen times even in
    their heaviest document, while a real topic spikes much higher in the
    documents actually about it. Neither signal is a substitute for reading
    the excerpts; a word that's generic scaffolding on one corpus can be
    exactly the topic on another, so treat both as evidence to weigh, not a
    rule to apply blindly.

    Suggested next steps: gephi_profile_network for structural stats, then a
    layout, then betweenness centrality — high-betweenness words are bridge
    concepts between topic clusters, a different signal from high-degree
    words (frequency). Two dense clusters with few or no connecting edges (a
    structural gap) is a candidate for insight, but verify it's a real
    pattern rather than an artifact of a small or skewed sample before
    treating it as a finding — run gephi_visual_qa with the partition set to
    confirm it's topologically real first. Before naming a detected
    community from its top words, read the source documents behind at least
    2-3 of them (not just the highest one) — a shared high-degree word can be
    a theoretical frame or stock phrase reused across otherwise-unrelated
    documents rather than a real shared topic; see
    references/text-network-analysis.md for how to tell the difference.

    extra_stopwords: additional words to filter beyond the built-in English
    stopword list (e.g. a recurring interviewer name in transcript data, or
    the corpus's own subject terms).
    pos_filter: None (default) keeps every part of speech. "nouns" restricts
    the graph to noun tokens only — nouns carry the concept-level structure
    of a discourse (Rule, Cointet, and Bearman 2015); a noun-only graph is
    sparser and more topically legible, at the cost of losing the relational/
    qualitative information verbs and adjectives carry. Falls back to no
    filtering (disclosed via stats.pos_filter_applied) if the POS tagger
    isn't installed.
    min_edge_weight: drop weak co-occurrence edges after aggregation. For a
    more principled alternative that doesn't apply one flat cutoff to every
    node regardless of its own degree, build with min_edge_weight=0 and run
    gephi_extract_backbone afterward instead.
    min_word_frequency: drop words appearing fewer than this many times in
    the whole corpus before building any edges (default 1 keeps everything).
    Most unique words in natural text occur once or twice and contribute
    long-tail node clutter rather than repeatable structure — raising this
    to 2 or 3 is standard practice for reducing that clutter without
    touching the edge-weight logic at all.
    merge_phrases: if True, cohesive two-word phrases ("machine learning")
    are detected corpus-wide and merged into one node instead of remaining
    two separately co-occurring unigrams — qualifies only if both the POS
    pattern (adjective+noun or noun+noun) and pointwise mutual information
    clear a threshold, so frequent-but-unrelated adjacent words don't merge.
    Disclosed via stats.phrases_detected. Default off (pure unigrams).
    self_referential_threshold: flags any word appearing in at least this
    fraction of documents (default 0.5) as a candidate self-referential/
    generic hub, via stats.self_referential_candidates (each entry:
    {"word", "document_frequency", "document_ratio", "peak_document_count"})
    and each node's document_frequency attribute. Lower it (e.g. 0.3) for a
    stricter check on a large or noisy corpus. Fewer than three documents
    flag nothing: in one (a single string) every word is in 1 of 1, and in
    two every word is in at least half.
    exclude_self_referential: if True, flagged words are actually dropped
    from the graph, not just reported. Worth turning on for large multi-
    document corpora specifically: a high min_word_frequency floor on its
    own can select FOR generic words rather than against them there (a word
    needs sustained presence across many documents to rack up a large total
    count — on a real 255-document corpus, requiring 200+ occurrences left
    half the surviving vocabulary flagged as present in most documents).
    Default False since dropping a large share of the vocabulary is a real
    methodological choice, not a silent default.
    context_snippets: how many short excerpts of original surrounding text to
    attach to each self_referential_candidate (default 0, off). Turn this on
    when reviewing the gray zone (see above) — excerpts are pulled from each
    word's highest-count documents first, not just the first documents it
    happens to appear in, so a word concentrated as a real sub-topic in a
    handful of documents doesn't get missed by chance. Reading those
    excerpts is enough to tell "generic scaffolding" from "genuine topic
    hub" on any dataset, without hand-grepping the source text or guessing
    from a word list tuned on a different corpus.
    clear_existing: if True, clears the current graph before loading this one
    (an undo snapshot is taken automatically before the clear; gephi_undo
    restores the previous graph).
    """
    graph = text_network.build_cooccurrence_graph(
        text, window_size=window_size, min_edge_weight=min_edge_weight,
        extra_stopwords=extra_stopwords, pos_filter=pos_filter,
        min_word_frequency=min_word_frequency, merge_phrases=merge_phrases,
        self_referential_threshold=self_referential_threshold,
        exclude_self_referential=exclude_self_referential,
        context_snippets=context_snippets,
    )
    if not graph["nodes"]:
        return fmt({"success": False,
                    "error": "No words survived stopword filtering; nothing to build.",
                    "stats": graph["stats"]})

    undo = False
    if clear_existing:
        undo = await _auto_snapshot("text_to_network")
        clear_result = await gephi.request("POST", "/graph/clear")
        if not clear_result.get("success", True):
            return fmt(clear_result)

    node_result = await gephi.request("POST", "/graph/nodes/add", json_data={"nodes": graph["nodes"]})
    if not node_result.get("success", True):
        return fmt(node_result)

    edge_result = await gephi.request("POST", "/graph/edges/add", json_data={"edges": graph["edges"]})

    out = {
        "success": edge_result.get("success", True),
        "stats": graph["stats"],
        "nodes_result": node_result,
        "edges_result": edge_result,
    }
    if clear_existing:  # only then was anything destroyed
        out["undo_available"] = undo
    return fmt(out)

def _pairs_to_remove(edges: list[dict[str, Any]],
                     kept: list[dict[str, Any]]) -> list[dict[str, str]]:
    """The removals that take every tie between the pairs the backbone dropped.

    Gephi is asked by the two ends and takes the first tie it finds, so a pair is named once per
    tie. An undirected tie is found from either end: beside a directed one it may be taken by the
    request meant for that, so such a pair is named both ways round for each of its ties. All the
    ties of a pair go, so it does not matter which request takes which."""
    survives = {frozenset((e["source"], e["target"])) for e in kept}
    dropped: dict[frozenset[str], list[dict[str, Any]]] = {}
    for e in edges:
        ends = frozenset((e["source"], e["target"]))
        if ends not in survives:
            dropped.setdefault(ends, []).append(e)
    out = []
    for ties in dropped.values():
        named = [{"source": e["source"], "target": e["target"]} for e in ties]
        if len({bool(e.get("directed")) for e in ties}) > 1:
            named += [{"source": p["target"], "target": p["source"]} for p in named]
        out += named
    return out


@_tool(name="gephi_extract_backbone")
async def gephi_extract_backbone(alpha: float = 0.05, max_edges: int = 20000,
                                 connected: bool = False) -> str:
    """Prune the current graph to its statistically significant backbone.

    Removes edges using the disparity filter (Serrano, Boguna, and
    Vespignani 2009) instead of a single global weight cutoff: for each node,
    an edge is judged significant relative to how that node's own total
    weight is split across its neighbors, so a low-degree node's one real
    connection survives even if its absolute weight is small, while a
    high-degree hub's genuinely insignificant edges still get pruned even if
    their absolute weight looks fine in isolation. This is the principled
    alternative to min_edge_weight on gephi_text_to_network (a flat
    threshold) or to visually rescaling edge thickness by weight (a display-
    only fix that leaves the underlying graph, and any statistics computed
    on it, unchanged).

    Works on any weighted graph already loaded in Gephi, not just text
    networks. Applies directly to the live graph: fetches all edges, computes
    the backbone, and removes every edge that doesn't survive. This changes
    the actual graph other tools see — recompute modularity/betweenness
    afterward if you need them to reflect the pruned structure, since values
    computed before pruning describe the pre-prune graph.

    alpha: significance threshold (lower keeps fewer edges, a stricter
    backbone); 0.05 and 0.01 are the values most commonly used in the
    disparity-filter literature. max_edges: safety cap on how many edges this
    will fetch/prune in one call; raise it deliberately rather than by default.
    connected: also keep the strongest ties that hold each component together (a maximum
    spanning forest). The filter alone leaves a node whose ties are about equal with none; on
    most real weighted networks that is more than a tenth of the nodes, and
    stats.nodes_without_ties counts them. Use it when the map must still show every node in its
    place, and say that ties were kept to connect, not because they stood out.
    A graph with more edges than max_edges is refused, not pruned in part: each
    tie is judged against the whole weight on its two nodes. Weights must be
    zero or more; a negative weight is refused. Direction is ignored (the
    undirected filter): all the ties between two nodes, both ways round and of
    every type, are one contact, judged on their combined weight and kept or
    removed together.
    The edges go in one request; a plugin without the bulk endpoint takes one
    request per edge, which is slow on a large graph.
    """
    edges_result = await gephi.request("GET", "/graph/edges", params={"limit": max_edges})
    if not edges_result.get("success", True):
        return fmt(edges_result)
    edges = edges_result.get("edges", [])
    if not edges:
        return fmt({"success": False, "error": "No edges found on the current graph."})
    total = edges_result.get("total")
    if isinstance(total, int) and total > len(edges):
        return fmt({"success": False,
                    "error": f"The graph has {total} edges and max_edges={max_edges} read "
                             f"{len(edges)}. Each tie is judged against the whole weight on its "
                             "two nodes, so a backbone from part of the edges would prune on the "
                             f"wrong totals. Nothing was removed; set max_edges to {total} or "
                             "more."})
    for e in edges:
        w = e.get("weight")
        if isinstance(w, bool) or not isinstance(w, (int, float)) or not math.isfinite(w) or w < 0:
            return fmt({"success": False,
                        "error": f"The edge {e.get('source')} to {e.get('target')} has weight "
                                 f"{w!r}. The disparity filter reads a weight as a share of each "
                                 "node's total, which needs weights of zero or more. Nothing was "
                                 "removed."})

    backbone = text_network.extract_backbone(edges, alpha=alpha, connected=connected)
    pairs = _pairs_to_remove(edges, backbone["edges"])

    # Snapshot after the (read-only) fetch + computation, right before pruning —
    # so a call that errors out or removes nothing doesn't roll away a useful
    # undo point.
    undo = await _auto_snapshot("extract_backbone")

    removed = 0
    bulk: dict[str, Any] = {"success": True, "removed": 0}
    if pairs:
        bulk = await gephi.request("POST", "/graph/edges/remove", json_data={"edges": pairs},
                                   timeout=SLOW_REQUEST_TIMEOUT)
    if bulk.get("success", False):
        removed = int(bulk.get("removed", 0))
    elif str(bulk.get("error", "")).startswith("Unknown endpoint"):
        # A plugin from before the bulk endpoint: one request per edge.
        for pair in pairs:
            result = await gephi.request("POST", "/graph/edge/remove", json_data=pair)
            if result.get("success", True):
                removed += 1
    else:
        return fmt({**bulk, "undo_available": undo})

    return fmt({
        "success": True,
        "stats": backbone["stats"],
        "edges_removed_from_graph": removed,
        "edges_remaining": len(edges) - removed,
        "undo_available": undo,
    })


# ─── Counterfactual / comparison ─────────────────────────────

async def _read_graph(workspace: int | None = None,
                      stranded: list[int] | None = None) -> dict[str, Any] | None:
    """Parse the graph of a workspace, switching to it and back if one is named. When the
    switch back cannot be confirmed, the workspace is added to `stranded`, whether or not the
    graph was read."""
    original = None
    if workspace is not None:
        listed = await gephi.request("GET", "/workspace/list")
        if not (isinstance(listed, dict) and listed.get("success")):
            return None
        # The list reports an id; every switch/rename call takes a zero-based INDEX. They are
        # different numbers, and using the id lands on the wrong workspace or on none at all.
        original = next((i for i, w in enumerate(listed.get("workspaces", []))
                         if w.get("current")), None)
        # The switches are bookkeeping: the graph on screen is the same once this returns, so
        # they must not end the methods record.
        with _workspace_bookkeeping():
            switched = await gephi.request("POST", "/workspace/switch",
                                           json_data={"index": workspace})
        if not (isinstance(switched, dict) and switched.get("success")):
            return None
    graph: dict[str, Any] | None = None
    try:
        exported = await _export_gexf_inline()
        if isinstance(exported, dict) and exported.get("success") and exported.get("content"):
            from gephi_mcp_viewer import parse_gexf
            graph = parse_gexf(exported["content"], max_nodes=10**9)
    finally:
        if workspace is not None:
            # Unless the switch back is confirmed, another workspace may be on screen, and the
            # methods record would describe a graph the person is not looking at.
            back: Any = None
            try:
                if original is not None:
                    with _workspace_bookkeeping():
                        back = await gephi.request("POST", "/workspace/switch",
                                                   json_data={"index": original})
            finally:
                if not (isinstance(back, dict) and back.get("success")):
                    LEDGER.start_new_graph(_OFF_ORIGINAL)
                    if stranded is not None:
                        stranded.append(workspace)
    return graph


_NOT_SWITCHED_BACK = (
    "Gephi could not be switched back to the workspace that was on screen, so another "
    "workspace may be showing now. Check gephi_list_workspaces and switch back before going "
    "on; the session record starts anew from here.")


@_tool(name="gephi_compare_partitions")
async def gephi_compare_partitions(column: str, against: str) -> str:
    """How far two groupings of the same nodes agree: detected communities against a grouping
    the person already has (factions, departments, field sites), or two detection runs.

    column and against are node columns, by id or by the title shown in Gephi (for example
    column="modularity_class", against="department"). Returns:
    - groups: for each group in `column`, the `against` value most of its members hold and the
      share that do. Read this first; it says which detected group matches what. When values
      tie, `tied` lists them all and `mostly` is only the first by name: report the tie.
    - table: how many nodes fall in each combination.
    - adjusted_rand: how often two nodes grouped together in one are together in the other,
      corrected for chance: 1 is the same grouping, about 0 is what chance gives, and it can
      go below 0 (Hubert and Arabie 1985).
    - normalized_mutual_information: how much knowing one grouping tells about the other,
      from 0 (nothing) to 1 (everything) (Danon et al. 2005).
    Group names do not matter to either score. Nodes missing either value are left out and
    counted in left_out. Report the scores with the table, and state no verdict ("strong",
    "clear") from a score alone: check community stability before reading detected groups.
    """
    graph = await _read_graph()
    if graph is None:
        return fmt({"success": False, "error": "Could not read the current graph."})
    nodes = graph.get("nodes", [])
    # The parsed graph keys attributes by title; a statistic's id can differ from it entirely.
    column, against = (gephi_mcp_viewer.resolve_column_key(graph, c) for c in (column, against))
    for name in (column, against):
        if not any(column_value(n.get("attributes"), name) is not None for n in nodes):
            return fmt({"success": False,
                        "error": f"No node has a value in {name!r}. Check the column with "
                                 "gephi_get_columns; run the statistic first if it is a "
                                 "detected grouping."})
    try:
        result = compare_partitions((column_value(n.get("attributes"), column),
                                     column_value(n.get("attributes"), against)) for n in nodes)
    except ValueError as exc:
        return fmt({"success": False, "error": str(exc)})
    LEDGER.record("compare_partitions", column=column, against=against,
                  compared=result["compared"], left_out=result["left_out"],
                  adjusted_rand=result["adjusted_rand"],
                  normalized_mutual_information=result["normalized_mutual_information"])
    return fmt({"success": True, "column": column, "against": against, **result})


@_tool(name="gephi_compare_workspaces")
async def gephi_compare_workspaces(before: int, after: int, compare: str | None = None,
                                   directed: bool = False) -> str:
    """Compare the same network at two points in time, held in two workspaces. Also the one call
    for whether two workspaces share any nodes: `nodes.shared` counts them.

    Reports which nodes and edges arrived, which left, and — when `compare` names a numeric column
    such as Degree — which of the nodes present in both grew and which shrank. Answering this today
    means exporting both sides and comparing by hand.

    The comparison rests entirely on node identity: the two sides only diff meaningfully if the
    same id means the same thing in both. When they share no nodes at all the result says so
    rather than reporting total turnover, because a mismatched identifier looks identical to a
    network that replaced every member and is very much more common: the added and removed lists
    then keep five examples each, with the totals in added_count and removed_count, and
    `nodes.label_overlap` says whether the labels match instead (count, how many are unique on
    both sides, and examples), so there is no need to read each workspace's labels by hand.
    A label counts as a candidate key only when exactly one node on each side carries it. When the
    graphs overlap, a list longer than 200 is cut to its first 200 entries with its *_count.

    `before` and `after` are zero-based workspace indexes, the `index` field of
    gephi_list_workspaces (not its `id`).

    Answers gephi/gephi#2013.
    """
    stranded: list[int] = []

    def unread(index: int) -> str:
        failed: dict[str, Any] = {"success": False, "error": (
            f"Could not read workspace {index}: workspaces are named by the zero-based index "
            "from gephi_list_workspaces, not by its id.")}
        if stranded:
            failed["workspace_warning"] = _NOT_SWITCHED_BACK
        return fmt(failed)

    left = await _read_graph(before, stranded)
    if left is None:
        return unread(before)
    right = await _read_graph(after, stranded)
    if right is None:
        return unread(after)
    result: dict[str, Any] = {"success": True, "before_workspace": before, "after_workspace": after}
    result.update(diff_graphs(left, right, compare=compare, directed=directed))
    if stranded:
        result["workspace_warning"] = _NOT_SWITCHED_BACK
    return fmt(result)


@_tool(name="gephi_bipartite_layout")
async def gephi_bipartite_layout(mode_column: str, separation: float = 600.0,
                                 spacing: float = 60.0) -> str:
    """Lay a two-mode network out as two columns, one per mode.

    Two-mode data — people by events, authors by concepts, informants by sites — is drawn by Gephi
    as though every node were the same kind of thing, which misreads the data at a glance. This
    places each mode in its own column so the structure is visible.

    `mode_column` names the attribute separating the two kinds; Gephi has no notion of a node's
    mode, so it has to be told. A column holding more than two distinct values is refused rather
    than guessed at.

    Answers gephi/gephi#3131. Computed here and pushed as coordinates, so no layout plugin is
    involved.
    """
    graph = await _read_graph()
    if graph is None:
        return fmt({"success": False, "error": "Could not read the current graph."})
    try:
        positions = bipartite_positions(graph, mode_column,
                                        separation=separation, spacing=spacing)
    except ValueError as exc:
        return fmt({"success": False, "error": str(exc)})
    pushed = await gephi.request("POST", "/graph/nodes/positions",
                                 json_data={"positions": positions})
    if not (isinstance(pushed, dict) and pushed.get("success")):
        return fmt(pushed)
    LEDGER.record("run_layout", algorithm="gephi_bipartite_layout", mode_column=mode_column,
                  separation=separation, spacing=spacing)
    left, right = split_modes(graph, mode_column)
    return fmt({"success": True, "positioned": len(positions),
                "modes": {"left": len(left), "right": len(right)},
                "mode_column": mode_column})


@_tool(name="gephi_bipartite_projection")
async def gephi_bipartite_projection(mode_column: str, keep: str,
                                     workspace_name: str | None = None,
                                     weighting: str = "shared") -> str:
    """Collapse a two-mode network onto one mode, in a new workspace.

    Two people who attended the same event become connected. This is the standard way to
    analyse two-mode data as a social network, and Gephi cannot do it at all.

    weighting sets the tie strength: "shared" (default) counts the events two people shared;
    "jaccard" divides that by all the events either attended, so people who attend everything
    do not dominate "who is closest"; "newman" counts each shared event as 1/(attendees - 1),
    so a small meeting ties people more closely than a large gathering (Newman 2001, the usual
    choice for coauthorship). Say which weighting was used when reporting ties.

    Nodes sharing no partner are kept with no edges. Dropping them would quietly remove people
    from the network, which produces a different graph rather than a tidier one. A node with no
    value in mode_column is in neither mode: it is not counted as a shared partner, and
    `edges_without_mode` and the warning say how many edges touched one.

    The original is left untouched: the projection is built in a new workspace, so the two-mode
    data survives alongside the one-mode view of it.
    """
    graph = await _read_graph()
    if graph is None:
        return fmt({"success": False, "error": "Could not read the current graph."})
    try:
        projected = project_bipartite(graph, mode_column, keep=keep, weighting=weighting)
    except ValueError as exc:
        return fmt({"success": False, "error": str(exc)})

    created = await gephi.request("POST", "/workspace/new")
    if not (isinstance(created, dict) and created.get("success")):
        return fmt(created)
    if workspace_name:
        listed = await gephi.request("GET", "/workspace/list")
        if isinstance(listed, dict) and listed.get("success"):
            # Rename addresses a workspace by index, and the new one is current.
            index = next((i for i, w in enumerate(listed.get("workspaces", []))
                          if w.get("current")), None)
            if index is not None:
                await gephi.request("POST", "/workspace/rename",
                                    json_data={"index": index, "name": workspace_name})
    await gephi.request("POST", "/graph/nodes/add",
                        json_data={"nodes": [{"id": n} for n in projected["nodes"]]})
    if projected["edges"]:
        await gephi.request("POST", "/graph/edges/add",
                            json_data={"edges": [{"source": e["source"], "target": e["target"],
                                                  "weight": e["weight"], "directed": False}
                                                 for e in projected["edges"]]})
    result = {"success": True, "nodes": len(projected["nodes"]),
              "edges": len(projected["edges"]), "kept_mode": keep, "weighting": weighting,
              "note": "Sharing one event ties everyone at it, so this projection is clustered by "
                      "construction. To ask whether it is more clustered than chance, go back to "
                      "the two-mode workspace and run gephi_compare_to_random with "
                      f"mode_column={mode_column!r} and keep={keep!r}; run on the projection, it "
                      "answers a different question."}
    if projected.get("warning"):
        result["warning"] = projected["warning"]
        result["within_mode_edges"] = projected["within_mode_edges"]
        result["edges_without_mode"] = projected["edges_without_mode"]
    return fmt(result)




# Scalar metrics worth diffing before/after a hypothetical edit, as
# (label, path-into-the-profile-dict). Curated rather than a blind recursive
# diff so the result reports only the numbers a counterfactual actually turns
# on, and skips bools/flags/lists that don't diff meaningfully.
_WHATIF_METRICS = [
    ("nodes", ("nodes",)),
    ("edges", ("edges",)),
    ("density", ("density",)),
    ("max_degree", ("degree", "max")),
    ("median_degree", ("degree", "median")),
    ("components", ("components", "count")),
    ("giant_component_share", ("components", "giant_share")),
    ("isolates", ("isolates",)),
    ("modularity", ("modularity", "modularity")),
    ("communities", ("modularity", "communities")),
    ("clustering_coefficient", ("clustering_coefficient",)),
    ("avg_path_length", ("distance", "avg_path_length")),
    ("diameter", ("distance", "diameter")),
]


def _dig(d: dict, path: tuple) -> Any:
    """Follow a key path into a nested dict; None if any hop is missing."""
    cur = d
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def _diff_profiles(before: dict, after: dict) -> list[dict]:
    """Per-metric {before, after, delta} for the curated whatif metrics.

    Skips any metric absent from both profiles; computes delta only when both
    sides are numeric (so a metric present in one profile but not the other is
    still reported, just without a delta)."""
    diff = []
    for label, path in _WHATIF_METRICS:
        b, a = _dig(before, path), _dig(after, path)
        if b is None and a is None:
            continue
        entry = {"metric": label, "before": b, "after": a}
        if isinstance(b, (int, float)) and not isinstance(b, bool) \
                and isinstance(a, (int, float)) and not isinstance(a, bool):
            delta = a - b
            if isinstance(delta, float):
                # Four decimals, unless that would print a change as none: the density of a
                # large graph moves in the sixth decimal when one tie goes.
                delta = round(delta, 4) or float(f"{delta:.4g}")
            entry["delta"] = delta
        diff.append(entry)
    return diff


async def _apply_edit(edit: dict) -> dict:
    """Dispatch one whatif edit op to its existing graph endpoint."""
    op = edit.get("op")
    try:
        if op == "remove_node":
            return await gephi.request("DELETE", f"/graph/node/{edit['id']}")
        if op == "remove_nodes":
            return await gephi.request("POST", "/graph/nodes/remove", json_data={"ids": edit["ids"]})
        if op == "add_edge":
            e = {"source": edit["source"], "target": edit["target"]}
            if "weight" in edit:
                e["weight"] = edit["weight"]
            if "directed" in edit:
                e["directed"] = edit["directed"]
            return await gephi.request("POST", "/graph/edges/add", json_data={"edges": [e]})
        if op == "remove_edge":
            return await gephi.request("POST", "/graph/edge/remove",
                                       json_data={"source": edit["source"], "target": edit["target"]})
    except KeyError as missing:
        return {"success": False, "error": f"edit op {op!r} missing field {missing}"}
    return {"success": False, "error": f"unknown edit op: {op!r}"}


async def _cleanup_scratch(scratch_id: Any, orig_id: Any, edited_from: str | None = None) -> dict:
    """Restore the original workspace and delete the scratch copy, by id.

    Switches to the original FIRST (so we are never deleting the current
    workspace), then deletes the scratch. Correlates by stable id and re-lists
    between steps because deleting a workspace shifts indices.

    When the original was closed meanwhile, the copy may be the last copy of the person's
    graph, so it is kept. A copy that carries edits (`edited_from` names the original) is
    renamed so it is not read as the real graph, and the result says so."""
    info: dict[str, Any] = {"scratch_deleted": False, "returned_to_workspace_id": None}
    ws = await gephi.request("GET", "/workspace/list")
    workspaces = ws.get("workspaces", []) if ws.get("success", True) else []
    orig_idx = next((i for i, w in enumerate(workspaces) if w.get("id") == orig_id), None)
    if orig_idx is not None:
        s = await gephi.request("POST", "/workspace/switch", json_data={"index": orig_idx})
        if s.get("success", True):
            info["returned_to_workspace_id"] = orig_id
    ws2 = await gephi.request("GET", "/workspace/list")
    workspaces2 = ws2.get("workspaces", []) if ws2.get("success", True) else []
    scratch_idx = next((i for i, w in enumerate(workspaces2) if w.get("id") == scratch_id), None)
    if scratch_idx is None:
        return info
    if orig_idx is None:
        if edited_from is not None:
            info.update(await _keep_edited_copy(scratch_idx, scratch_id, edited_from))
        return info
    d = await gephi.request("DELETE", "/workspace/delete", params={"index": str(scratch_idx)})
    info["scratch_deleted"] = bool(d.get("success", False))
    return info


async def _keep_edited_copy(index: int, scratch_id: Any, original: str) -> dict[str, Any]:
    """Rename a what-if copy kept because its original is gone, and say why it was kept."""
    why = "the original workspace was closed before the what-if finished"
    name = f"what-if copy, edited: {original}"
    r = await gephi.request("POST", "/workspace/rename", json_data={"index": index, "name": name})
    if r.get("success", True):
        return {"scratch_kept": {"workspace_id": scratch_id, "name": name},
                "note": f"{why}, so its copy was kept rather than deleted, in case it is the "
                        f"last copy of the graph. The copy carries the what-if edits and is "
                        f'named "{name}"; do not read it as the original.'}
    return {"scratch_kept": {"workspace_id": scratch_id, "name": None},
            "note": f"{why}, so its copy was kept rather than deleted, in case it is the last "
                    "copy of the graph. It could not be renamed; it carries the what-if edits, "
                    "so do not read it as the original."}


@_tool(name="gephi_whatif")
async def gephi_whatif(edits: list[dict[str, Any]], include_slow: bool = False) -> str:
    """Test a hypothetical edit on a throwaway copy — never touches the real graph.

    Duplicates the current workspace, applies `edits` to the copy, measures the
    structural before/after, and returns the diff. The original workspace is
    never modified and the scratch copy is deleted afterward (even if an edit
    fails), so this is safe to run repeatedly for scenario-testing. If the
    original workspace was closed meanwhile, the copy may be the last copy of
    the graph: it is kept, renamed "what-if copy, edited: <name>", and
    cleanup.scratch_kept and cleanup.note say so. Use it for scenarios like:
    "what would removing this node do to path length and community structure?"

    edits: an ordered list of operations, each one of:
      - {"op": "remove_node", "id": str}
      - {"op": "remove_nodes", "ids": [str, ...]}
      - {"op": "add_edge", "source": str, "target": str, "weight"?: float, "directed"?: bool}
      - {"op": "remove_edge", "source": str, "target": str}
    include_slow: also diff average path length / diameter (expensive; only
    under ~3k nodes, same gate as gephi_profile_graph). Default off.

    Returns {success, edits_applied, diff, cleanup}. `diff` is a list of
    {metric, before, after, delta} for global structural metrics (nodes, edges,
    density, degree, components, the share of nodes in the largest component,
    isolates, modularity, clustering, and path length/diameter when include_slow). The tool returns measurements,
    not conclusions — narrate the result yourself, and remember a counterfactual
    on a small or skewed graph can mislead the same way any single sample can.
    If an edit fails (e.g. add_edge on a pair that already has an edge), the
    run stops, no diff is produced, and the failure is reported — the scratch
    copy is still cleaned up.
    """
    # This tool duplicates a workspace, works on the copy, deletes it, and returns. Every one
    # of those calls hits /workspace/, which would reset the methods record. That is right for a
    # real change of graph and wrong here, because the caller is handed back the same graph with
    # the same styling. So the calls run as bookkeeping and leave the record alone.
    with _workspace_bookkeeping():
        ws_list = await gephi.request("GET", "/workspace/list")
        if not ws_list.get("success", True):
            return fmt(ws_list)
        workspaces = ws_list.get("workspaces", [])
        orig = next((w for w in workspaces if w.get("current")), None)
        if orig is None:
            return fmt({"success": False,
                        "error": "No current workspace to run a counterfactual on."})
        orig_id = orig.get("id")
        orig_index = workspaces.index(orig)
        before_ids = {w.get("id") for w in workspaces}

        # The record is reset unless the person is confirmed back on their own workspace. That
        # is the default, so a cancellation or an unexpected error resets it too.
        on_original = False
        try:
            try:
                dup = await gephi.request("POST", "/workspace/duplicate",
                                          json_data={"index": orig_index})
            except BaseException:
                found = await _discard_new_copy(before_ids, orig, None)
                on_original = found["on_original"]
                raise
            if not dup.get("success", True):
                # A duplicate that failed on the client side, such as a timeout, can still
                # have completed in Gephi, so look for a copy to remove. After a timeout the
                # copy may appear later, so the list is polled for a while.
                if _timed_out(dup):
                    try:
                        found = await _discard_late_copy(before_ids, orig)
                    except BaseException:
                        found = await _discard_new_copy(before_ids, orig, None, late=True)
                        on_original = found["on_original"]
                        raise
                else:
                    found = await _discard_new_copy(before_ids, orig, dup.get("workspace_id"))
                on_original = found["on_original"]
                if found["note"]:
                    dup = {**dup, "error": _with_note(dup.get("error", "duplicate failed"),
                                                      found["note"])}
                return fmt(dup)
            reported = dup.get("workspace_id")
            wss_after = await _workspaces()
            scratch_id = (_new_copy_id(before_ids, wss_after, orig_id, reported)
                          if wss_after is not None else None)
            if scratch_id is None:
                # The duplicate claims success, but the copy it reports cannot be told apart
                # from a workspace that was already there. Editing or deleting it would risk
                # the person's own graph, so neither happens; only what is known is reported.
                found = await _discard_new_copy(before_ids, orig, reported)
                on_original = found["on_original"]
                return fmt({"success": False,
                            "error": "could not identify the duplicate's copy, so nothing was "
                                     "edited or removed" + found["note"]})

            outcome: dict[str, Any]
            try:
                before = await _compute_profile(include_slow)
                if not before.get("success", True):
                    outcome = {"success": False, "stage": "baseline_profile", "detail": before}
                else:
                    failed = None
                    for i, edit in enumerate(edits):
                        er = await _apply_edit(edit)
                        if not er.get("success", True):
                            failed = {"success": False, "stage": "edit", "index": i,
                                      "edit": edit, "detail": er}
                            break
                    if failed:
                        outcome = failed
                    else:
                        after = await _compute_profile(include_slow)
                        if not after.get("success", True):
                            outcome = {"success": False, "stage": "after_profile",
                                       "detail": after}
                        else:
                            outcome = {"success": True, "edits_applied": edits,
                                       "diff": _diff_profiles(before, after)}
            finally:
                # Shielded, so a cancelled call still removes the copy and switches back.
                cleanup = await _shielded(_cleanup_scratch, scratch_id, orig_id,
                                          str(orig.get("name") or f"workspace {orig_id}"))
                if cleanup is None:
                    cleanup = {"scratch_deleted": False, "returned_to_workspace_id": None,
                               "error": "the cleanup did not finish in time"}
                on_original = (orig_id is not None
                               and cleanup.get("returned_to_workspace_id") == orig_id)
        finally:
            # If the person is left on the edited scratch copy, or it cannot be confirmed that
            # they are not, the record would describe a graph they are not looking at.
            if not on_original:
                LEDGER.start_new_graph(_OFF_ORIGINAL)

    outcome["cleanup"] = cleanup
    return fmt(outcome)


#: Edges read for gephi_edge_sensitivity in one request. Past it the tool refuses rather than
#: measure a partial graph.
SENSITIVITY_MAX_EDGES = 200_000

#: Edges gephi_group_mixing reads; and gephi_compare_to_random, where 100 rewirings of a graph
#: this size take about a minute.
CHANCE_MAX_EDGES = 200_000
STRUCTURE_MAX_EDGES = 20_000

#: Ties a projection could hold when its memberships are shuffled. A projection of 54,000
#: possible ties takes about 25 seconds for 100 shuffles.
PROJECTION_MAX_TIES = 60_000


async def _read_all_nodes(columns: str) -> dict[str, Any]:
    """Every node, with one column, or a failure saying why not. A short read is refused."""
    if "," in columns:
        # The plugin splits `columns` at commas, so "Dept, 2020" would come back as Dept alone,
        # and Dept would be measured under the other name.
        return {"success": False,
                "error": f"Column {columns} has a comma in its name, which Gephi's node listing "
                         "reads as two columns. Rename it with gephi_edit_column and try again."}
    nodes = await gephi.request("GET", "/graph/nodes", params={"columns": columns, "limit": 10**9})
    if not nodes.get("success", True):
        return nodes
    node_list = nodes.get("nodes") or []
    node_total = nodes.get("total")
    if isinstance(node_total, int) and node_total > len(node_list):
        return {"success": False,
                "error": f"the graph has {node_total} nodes and {len(node_list)} were read, so "
                         "the check would measure part of the graph; try again"}
    return {"success": True, "nodes": node_list}


async def _read_whole_graph(columns: str, max_edges: int, too_many: str
                            ) -> dict[str, Any]:
    """Every node (with `columns`) and every edge, or a failure saying why not.

    A read that comes back short is refused, never measured: a result must describe the whole
    graph. `too_many` is the refusal when the graph has more edges than `max_edges`, formatted
    with {total}, {read} and {limit}.
    """
    nodes = await _read_all_nodes(columns)
    if not nodes.get("success"):
        return nodes
    edges = await gephi.request("GET", "/graph/edges", params={"limit": max_edges},
                                timeout=SLOW_REQUEST_TIMEOUT)
    if not edges.get("success", True):
        return edges
    edge_list = edges.get("edges") or []
    total = edges.get("total")
    if isinstance(total, int) and total > len(edge_list):
        return {"success": False,
                "error": too_many.format(total=total, read=len(edge_list), limit=max_edges)}
    directed_flags = {bool(e.get("directed")) for e in edge_list}
    return {"success": True, "nodes": nodes["nodes"], "edges": edge_list,
            "directed": directed_flags == {True}, "mixed": len(directed_flags) > 1}


_MIXED_NOTE = "the graph mixes directed and undirected edges; it was measured as undirected"


@_tool(name="gephi_edge_sensitivity")
async def gephi_edge_sensitivity(claim: dict[str, Any],
                                 drop_weight_below: list[float] | None = None,
                                 uncertain: dict[str, Any] | None = None,
                                 type_column: str | None = None) -> str:
    """Does a structural claim depend on how the ties were defined? Re-measures it under each edge definition.

    A claim rests on one definition of a tie: every coded edge, at any weight, of any type,
    however sure the coder was. This rebuilds the graph under the other defensible definitions
    and measures the claim in each, so the finding can be stated with its dependence on those
    coding decisions ("holds in 4 of 5 edge definitions; breaks when ties below weight 2 are
    dropped"). Read-only: it reads the full graph once (filters are ignored) and computes
    everything in the server, so nothing in Gephi changes. Complements gephi_community_stability
    (is a partition stable across runs?) and gephi_whatif (does the network survive losing a
    node?); this asks whether the claim survives a change in what counts as an edge.

    claim, one of:
      - {"kind": "top_rank", "metric": M, "node": id, "top": k}: node is in the top k on M,
        ties counted against it
      - {"kind": "higher", "metric": M, "a": id, "b": id}: a scores higher than b on M
      - {"kind": "connected", "a": id, "b": id}: some path joins a and b (direction ignored)
      - {"kind": "cut_node", "node": id}: removing the node disconnects others (a broker)
      - {"kind": "same_group", "a": id, "b": id, "seeds"?: 5}: Louvain puts a and b together
        in most seeds
      M is "degree", "weighted_degree", "betweenness" (unweighted shortest paths, as Gephi
      counts them; refused past 3,000 nodes), "effective_size", "constraint" (ranked lowest
      first: a low constraint is the broker's position), or "brokerage" with "role" and
      "group_column" (a Gould-Fernandez role from gephi_brokerage, or "total"; the count of
      open two-step paths in that role). The last three are refused past 100,000 edges; a
      node with no value (no ties, or no group) ranks below every node with one. A node may be
      named by id or by a unique label.
    drop_weight_below: weight cuts to try, e.g. [2]. Omitted, and when weights vary, two cuts
      are tried: the ties at the lowest weight dropped, and the ties below the median dropped.
      A cut reads the weight between two nodes, all the ties between them added (both ways
      round when undirected), as every measure here does.
    uncertain: drop ties marked uncertain, as {"column": c, "values": [...]} (values matched
      without case) or {"column": c, "below": x} for a numeric column. Ties with no value in c
      are kept and counted.
    type_column: an edge column holding the edge type, or "label", or "type" for Gephi's own
      edge type (the one gephi_add_edges' edge_type sets; sent by plugin 1.8.0 and later). Each
      type is tried alone and each one removed (the 8 most frequent types; any others are named
      in notes).

    Every measurement is recomputed here, on the full graph too, so values can differ slightly
    from Gephi's own columns; the full-graph row is the reference for the others. A definition
    that drops no tie or every tie is skipped, and one that keeps the same ties as another is
    listed once; notes say which. "Only type T" asks a narrower question (does the pattern exist
    within one relation?), so a claim breaking there is expected more often than elsewhere.

    Returns {success, claim, graph, variants, summary, notes}. Each variant gives its name,
    family, edges kept and dropped, whether the claim holds, and the measured values. summary
    gives holds_on_full_graph, holds_in, out_of, breaks_in, seeds_split_in (rows where the
    Louvain seeds disagreed, so the verdict is a majority of a split, not a firm result), and a
    sentence to report. Values within floating-point rounding of each other count as tied. Pass the
    counts to gephi_claim_record under `numbers`, and say in its caveat where the claim breaks.
    """
    group_column = (claim.get("group_column") if isinstance(claim, dict)
                    and claim.get("metric") == "brokerage" else None) or None
    read = await _read_whole_graph(
        str(group_column) if group_column else "label", SENSITIVITY_MAX_EDGES,
        "the graph has {total} edges and {read} were read; past {limit} edges this check "
        "refuses rather than measure part of the graph. Check the claim on a subgraph (an ego "
        "network or one component) in its own workspace.")
    if not read.get("success"):
        return fmt(read)
    try:
        result = await asyncio.to_thread(
            edge_sensitivity_run, read["nodes"], read["edges"], claim,
            directed=read["directed"], drop_weight_below=drop_weight_below,
            uncertain=uncertain, type_column=type_column,
            groups=({str(n["id"]): _column_value(n, str(group_column)) for n in read["nodes"]}
                    if group_column else None))
    except SensitivityError as refused:
        return fmt({"success": False, "error": str(refused)})
    if read["mixed"]:
        result["notes"].append(_MIXED_NOTE)
    LEDGER.record("edge_sensitivity", claim=result["claim"],
                  definitions=[v["name"] for v in result["variants"]],
                  holds_in=result["summary"]["holds_in"], out_of=result["summary"]["out_of"])
    return fmt({"success": True, **result})


_TOO_BIG_TO_COMPARE = ("The graph has {total} edges; this comparison handles up to {limit}. "
                       "Compare a component or an ego network in its own workspace.")


def _chance_notes(read: dict[str, Any], set_aside: dict[str, int]) -> list[str]:
    notes = [_MIXED_NOTE] if read["mixed"] else []
    if set_aside["self_loops"] or set_aside["repeated_ties"]:
        notes.append(f"{set_aside['self_loops']} self-loops and {set_aside['repeated_ties']} "
                     "repeated ties were set aside; each pair of nodes counts one tie")
    return notes


def _column_value(node: dict[str, Any], column: str) -> Any:
    """The node's value in the one column asked for. The plugin keys values by the column's
    title and matches the name asked for by id or title, so a lone value is that column's."""
    attributes = node.get("attributes") or {}
    if len(attributes) == 1:
        return next(iter(attributes.values()))
    wanted = column.strip().lower()
    return next((v for k, v in attributes.items() if k.strip().lower() == wanted), None)


@_tool(name="gephi_group_mixing")
async def gephi_group_mixing(column: str, numeric: bool = False,
                             permutations: int = chance.PERMUTATIONS,
                             seed: int | None = None) -> str:
    """Do ties keep inside groups more than group sizes alone would make them? Read-only.

    A large group has mostly internal ties even when ties form at random, so a low E-I index
    says little by itself. This measures the E-I index, (external - internal) / (external +
    internal) ties, overall and per group, and the assortativity coefficient, then compares each
    whole-graph value with the same value after shuffling the group labels across the nodes
    `permutations` times (100 to 10,000), keeping every tie and every group's size.

    column: a node column, by id or title. Nodes with no value are left out with their ties,
      and counted. numeric=true measures a number column (age, years in post) by numeric
      assortativity instead of groups.
    seed: repeats a run exactly; when omitted one is drawn and returned.

    The share is the fraction of shuffles at least as far from the shuffled mean as the observed
    value, (k + 1) / (n + 1), never 0. Above 0.05 the sentence says the value is within what
    shuffled labels produce. Self-loops and repeated ties are set aside, and each pair counts once.

    Returns {success, column, numeric, graph, observed, groups (categories only), chance,
    permutations, seed, left_out, set_aside, notes, sentence}. Each chance entry is {observed,
    mean, low, high, share, compared}, low and high bounding the middle 95% of the shuffles and
    compared counting the shuffles where the measure is defined. Report the
    sentence; the run is recorded in gephi_session_receipt.
    """
    try:
        chance.check_range("permutations", permutations, chance.PERMUTATIONS_RANGE)
    except chance.ChanceError as refused:
        return fmt({"success": False, "error": str(refused)})
    read = await _read_whole_graph(column, CHANCE_MAX_EDGES, _TOO_BIG_TO_COMPARE)
    if not read.get("success"):
        return fmt(read)
    graph, set_aside = chance.simple_graph([n["id"] for n in read["nodes"]], read["edges"],
                                           read["directed"])
    values = {str(n["id"]): _column_value(n, column) for n in read["nodes"]}
    try:
        result = await asyncio.to_thread(chance.mixing, graph, values, numeric=numeric,
                                         permutations=permutations, seed=seed)
    except chance.ChanceError as refused:
        return fmt({"success": False, "error": str(refused)})
    result = {"success": True, "column": column, "numeric": numeric, **result,
              "set_aside": set_aside, "notes": _chance_notes(read, set_aside)}
    result["sentence"] = chance.sentence(result)
    LEDGER.record("group_mixing", column=column, numeric=numeric, permutations=permutations,
                  seed=result["seed"],
                  shares={k: v["share"] for k, v in result["chance"].items()})
    return fmt(result)


async def _read_rule(rule_column: str, nodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Each node's value in the rule column, or a failure. A read of its own, because
    `_column_value` can tell a value's column only when one column was asked for."""
    read = await _read_all_nodes(rule_column)
    if not read.get("success"):
        return read
    values = {str(n["id"]): _column_value(n, rule_column) for n in read["nodes"]}
    if values.keys() != {str(n["id"]) for n in nodes}:
        return {"success": False,
                "error": "The graph changed while it was being read; try again."}
    if all(v is None for v in values.values()):
        return {"success": False,
                "error": f"No node has a value in {rule_column!r}. gephi_get_columns lists the "
                         "columns."}
    return {"success": True, "values": values}


async def _compare_projection(mode_column: str, keep: str, rewirings: int, seed: int | None,
                              rule_column: str | None, time_column: str | None,
                              time_rule: str | None) -> str:
    """gephi_compare_to_random for two-mode data: the projection against shuffled memberships."""
    read = await _read_whole_graph(mode_column, CHANCE_MAX_EDGES, _TOO_BIG_TO_COMPARE)
    if not read.get("success"):
        return fmt(read)
    graph = {"nodes": [{"key": str(n["id"]),
                        "attributes": {mode_column: _column_value(n, mode_column)}}
                       for n in read["nodes"]],
             "edges": [{"source": str(e["source"]), "target": str(e["target"])}
                       for e in read["edges"]]}
    ruled = {k: v for k, v in (("rule_column", rule_column), ("time_column", time_column),
                               ("time_rule", time_rule)) if v is not None}
    held: dict[str, dict[str, Any]] = {"rule_column": {}, "time_column": {}}
    for which in [w for w in held if w in ruled]:
        rule = await _read_rule(ruled[which], read["nodes"])
        if not rule.get("success"):
            return fmt(rule)
        held[which] = rule["values"]
    try:
        kept, pairs, within, unplaced = memberships(graph, mode_column, keep)
        allowed = await asyncio.to_thread(
            chance.membership_rule, held["rule_column"], pairs, times=held["time_column"],
            order=time_rule or "overlap") if ruled else None
        most = chance.most_shared_ties(pairs)
        if most > PROJECTION_MAX_TIES:
            raise ValueError(
                f"The projection could hold {most:,} ties; this comparison handles up to "
                f"{PROJECTION_MAX_TIES:,}. A few very large events make most of them: leave those "
                "out, in a copy of the workspace, and say so.")
        result = await asyncio.to_thread(chance.shared_structure, kept, pairs,
                                         rewirings=rewirings, seed=seed, allowed=allowed)
    except ValueError as refused:
        return fmt({"success": False, "error": str(refused)})
    notes = set_aside_notes(within, unplaced, mode_column)
    recorded: dict[str, Any] = {}
    if ruled:
        recorded = {**ruled, "without_rule": {k: v["share"]
                                              for k, v in result["without_rule"].items()}}
        for which, column in (("rule_column", rule_column), ("time_column", time_column)):
            if column is None:
                continue
            blank = sum(not chance.rule_values(held[which][n])
                        for n in {n for p in pairs for n in p})
            if blank:
                notes.append(f"{blank:,} node(s) have no value in {column!r}, so that rule left "
                             "them open to every partner")
        stuck = result["never_moved"]
        if stuck:
            notes.append(f"{stuck:,} of {result['memberships']:,} memberships were the same in "
                         "every shuffle under the rule; the more there are, the less a pattern "
                         "within chance says about choice")
    result = {"success": True, "mode_column": mode_column, "kept_mode": keep, **ruled, **result,
              "notes": notes}
    result["sentence"] = chance.sentence(result)
    LEDGER.record("random_comparison", mode_column=mode_column, kept_mode=keep,
                  rewirings=rewirings, seed=result["seed"],
                  shares={k: v["share"] for k, v in result["chance"].items()}, **recorded)
    return fmt(result)


@_tool(name="gephi_compare_to_random")
async def gephi_compare_to_random(rewirings: int = chance.REWIRINGS,
                                  seed: int | None = None, mode_column: str | None = None,
                                  keep: str | None = None,
                                  rule_column: str | None = None,
                                  time_column: str | None = None,
                                  time_rule: str | None = None) -> str:
    """Is the graph more clustered, or more divided into groups, than its degrees alone make it?

    Read-only. A graph with a few hubs shows clustering and communities whatever made its ties.
    This compares average clustering and Louvain modularity with `rewirings` graphs (20 to
    1,000) whose ties are swapped so every node keeps its degree (in and out separately when
    directed), with no self-loop or repeated tie. The rewired graphs form one chain: 10 swap
    attempts per edge before the first, then one per edge between graphs; a refused attempt
    still counts, which keeps the draw uniform over the graphs the swaps reach. Undirected that
    is every graph with these degrees. Directed, a swap cannot reverse a three-node cycle, so a
    rare graph with these degrees can be out of reach.

    seed: repeats a run exactly; when omitted one is drawn and returned.

    mode_column and keep: for two-mode data (people and the events they attended), or a claim
    about a projection made from it. Run it in the two-mode workspace, not on the projection.
    Everyone at one event is tied to everyone else there, so a projection looks clustered
    whoever attended, and rewiring its ties reports that as a finding. With these two arguments,
    named as for gephi_bipartite_projection, the projection's clustering and modularity are
    compared with projections of shuffled memberships: every person keeps their number of events
    and every event its size.

    rule_column: with those two, for data where a rule decided who could join what (members of
    one chamber, entrants of one sex, staff of one site). Name a column that people and events
    both carry; a person is then placed only at events sharing a value. "|" separates several
    values, and a node with none is open to all. The comparison is made both ways, `chance`
    under the rule and `without_rule` ignoring it, and the sentence says when the rule accounts
    for the pattern. Refused when a recorded membership breaks the rule.

    time_column and time_rule: the same for time, alone or with rule_column. time_column holds a
    year, month, day (1998-05-02) or range (1990/2005) on both kinds of node. time_rule says how
    the partner's time must stand to the kept node's: "not_later" (a paper uses only sources out
    by then), "not_earlier" (people join events only after they arrive), or "overlap" (people
    attend events held while they were there).

    The share is the fraction of rewired graphs scoring at least the observed value, (k + 1) /
    (n + 1), never 0. Above 0.05 the sentence says the value is within what rewiring produces.
    Refuses graphs over 20,000 edges (100 rewirings of 10,000 edges take about half a minute),
    and graphs too small or too dense to rewire; for two-mode data the limit is
    60,000 ties the projection could hold.

    Returns {success, graph, observed, chance, rewirings, swaps, seed, set_aside, notes,
    sentence}. Each chance entry is {observed, mean, low, high, share, compared}, compared
    counting the rewired graphs where the measure is defined. Report the sentence; the
    run is recorded in gephi_session_receipt.
    """
    try:
        chance.check_range("rewirings", rewirings, chance.REWIRINGS_RANGE)
    except chance.ChanceError as refused:
        return fmt({"success": False, "error": str(refused)})
    if (time_column is None) != (time_rule is None) or (
            time_rule is not None and time_rule not in chance.TIME_RULES):
        return fmt({"success": False,
                    "error": "time_column and time_rule go together, and time_rule is one of "
                             f"{', '.join(chance.TIME_RULES)}: how the partner's time must stand "
                             "to the kept node's."})
    if (mode_column is None) != (keep is None):
        return fmt({"success": False,
                    "error": "mode_column and keep go together: the column that separates the two "
                             "kinds of node, and the kind whose shared ties are measured."})
    if mode_column is not None and keep is not None:
        return await _compare_projection(mode_column, keep, rewirings, seed, rule_column,
                                         time_column, time_rule)
    if rule_column is not None or time_rule is not None:
        return fmt({"success": False,
                    "error": "rule_column and time_rule need mode_column and keep: they say which "
                             "of the kept nodes could belong to which partners in two-mode data."})
    read = await _read_whole_graph("label", STRUCTURE_MAX_EDGES, _TOO_BIG_TO_COMPARE)
    if not read.get("success"):
        return fmt(read)
    graph, set_aside = chance.simple_graph([n["id"] for n in read["nodes"]], read["edges"],
                                           read["directed"])
    try:
        result = await asyncio.to_thread(chance.structure, graph, rewirings=rewirings, seed=seed)
    except chance.ChanceError as refused:
        return fmt({"success": False, "error": str(refused)})
    result = {"success": True, **result, "set_aside": set_aside,
              "notes": _chance_notes(read, set_aside)}
    result["sentence"] = chance.sentence(result)
    LEDGER.record("random_comparison", rewirings=rewirings, seed=result["seed"],
                  shares={k: v["share"] for k, v in result["chance"].items()})
    return fmt(result)


#: Edges gephi_brokerage reads. Constraint and the role counts grow with each node's degree
#: squared, so past this a hub-heavy graph can take minutes.
BROKERAGE_MAX_EDGES = 100_000

_TOO_BIG_TO_MEASURE = ("The graph has {total} edges; this measure handles up to {limit}. "
                       "Measure a component or an ego network in its own workspace.")


def _brokerage_columns(roles: list[str] | None) -> list[tuple[str, str]]:
    """The columns written, with their Gephi types: the two hole measures, then one per role."""
    columns = [("constraint", "double"), ("effective_size", "double")]
    if roles is not None:
        columns += [(f"broker_{r}", "integer") for r in [*roles, "total"]]
    return columns


#: The column types an overwrite may write into without Gephi converting the values.
_SAME_KIND = {"double": ("Double",), "integer": ("Integer", "Long")}


def _exists_error(names: list[str]) -> dict[str, Any]:
    listed = ", ".join(names)
    error = (f"Columns {listed} already exist. Pass overwrite=true to replace them, "
             if len(names) > 1 else
             f"Column {listed} already exists. Pass overwrite=true to replace it, ")
    return {"success": False, "error": error + "or leave write_columns off."}


async def _existing_node_columns(names: list[str]) -> dict[str, str] | dict[str, Any]:
    """{name: Gephi type} for each of `names` the node table already holds, matched by id or
    title without case, as the plugin matches them; or the failed listing, marked by its
    "success" key."""
    listing = await gephi.request("GET", "/graph/columns", params={"target": "node"})
    if not listing.get("success", True):
        return {"success": False, **listing}
    held: dict[str, str] = {}
    for column in listing.get("columns") or []:
        for key in ("id", "title"):
            held.setdefault(str(column.get(key, "")).strip().lower(), str(column.get("type")))
    return {n: held[n.lower()] for n in names if n.lower() in held}


async def _write_brokerage_columns(result: dict[str, Any], columns: list[tuple[str, str]],
                                   overwrite: bool) -> dict[str, Any] | None:
    """Make the columns with number types, then send every node's values in one batch. An
    undefined value is sent empty, so an overwritten column keeps no stale value. Returns the
    failure, or None.

    A column another session made after the listing is found here, as "already exists", and is
    refused like a listed one unless `overwrite`."""
    for name, kind in columns:
        made = await gephi.request("POST", "/graph/columns/add",
                                   json_data={"name": name, "type": kind, "target": "node"})
        if not made.get("success", True):
            if "already exists" not in str(made.get("error")):
                return made
            if not overwrite:
                return _exists_error([name])
    roles = result.get("roles") or {}
    updates = []
    for node, holes in result["holes"].items():
        attributes: dict[str, Any] = dict(holes)
        for name, _ in columns[2:]:
            attributes[name] = (roles.get(node) or {}).get(name.removeprefix("broker_"))
        updates.append({"id": node, "attributes": attributes})
    written = await gephi.request("POST", "/graph/nodes/attributes",
                                  json_data={"updates": updates})
    if not written.get("success", False):
        return written
    missed = written.get("not_found") or 0
    if missed:
        # The plugin answers success when some ids are gone: the graph changed after the read.
        return {"success": False,
                "error": f"{missed} nodes measured here were no longer in Gephi when the columns "
                         "were written, so the graph changed after it was read and the columns "
                         "hold values for a graph that no longer exists. Run gephi_brokerage "
                         "again with overwrite=true."}
    return None


@_tool(name="gephi_brokerage")
async def gephi_brokerage(group_column: str | None = None, weighted: bool = False,
                          top: int = brokerage.TOP, write_columns: bool = False,
                          overwrite: bool = False) -> str:
    """Who brokers? Burt's structural holes for every node and, given groups, Gould-Fernandez roles.

    Betweenness counts shortest paths through a node; it does not say whether the node's
    contacts are otherwise unconnected, or which groups it joins. This measures both:
      - constraint (low = the node's contacts are not tied to each other, so it spans holes) and
        effective size (contacts minus their redundancy, by Burt's definition), for every
        node; a node with no ties has neither (null, never 0).
      - with group_column, each node's count of open two-step paths a -> v -> c (a and c not
        tied) in each role: coordinator (all three in one group), itinerant (a and c share a
        group v is outside), representative (v carries its group's ties out), gatekeeper (v
        lets ties into its group), liaison (three groups). Undirected graphs merge representative
        and gatekeeper into representative_or_gatekeeper and count each pair {a, c} once. Paths
        through a node with no group are left out and counted.

    group_column: a node column of groups, by id or title.
    weighted: use edge weights as tie strength. Repeated ties merge with their weights added;
      self-loops are set aside. Both are counted in set_aside. Weights must be zero or more: a
      negative weight is refused, since the measures read a weight as a share of tie strength.
    top: rows in lowest_constraint and in each top_per_role list (1 to 1,000).
    write_columns: write constraint, effective_size and, with groups, broker_<role> and
      broker_total node columns to Gephi, for sizing or colouring the map. Without it the tool
      only reads. An existing column of the same name is refused unless overwrite=true,
      and one holding another type is refused even then.

    Reads the whole graph (filters are ignored); refuses past 100,000 edges.

    Returns {success, graph, weighted, holes, lowest_constraint, roles?, top_per_role?,
    role_names?, group_column?, left_out_paths?, set_aside, columns_written, notes}. The run is
    recorded in gephi_session_receipt.
    """
    if not 1 <= top <= 1000:
        return fmt({"success": False, "error": "top must be between 1 and 1,000."})
    columns = _brokerage_columns(None)
    read = await _read_whole_graph(group_column or "label", BROKERAGE_MAX_EDGES,
                                   _TOO_BIG_TO_MEASURE)
    if not read.get("success"):
        return fmt(read)
    graph, set_aside = brokerage.build_graph([n["id"] for n in read["nodes"]], read["edges"],
                                             read["directed"])
    groups = ({str(n["id"]): _column_value(n, group_column) for n in read["nodes"]}
              if group_column else None)

    def measure() -> dict[str, Any]:
        out: dict[str, Any] = {"holes": brokerage.holes(graph, weighted=weighted)}
        if groups is not None:
            out.update(brokerage.roles(graph, groups, column=f"column {group_column}"))
        return out

    try:
        measured = await asyncio.to_thread(measure)
    except brokerage.BrokerageError as refused:
        return fmt({"success": False, "error": str(refused)})
    label = {str(n["id"]): n.get("label") for n in read["nodes"]}
    result: dict[str, Any] = {
        "success": True,
        "graph": {"nodes": graph.number_of_nodes(), "ties": graph.number_of_edges(),
                  "directed": read["directed"]},
        "weighted": weighted, "holes": measured["holes"],
        "lowest_constraint": [{"id": r["id"], "label": label.get(r["id"]),
                               "constraint": r["constraint"],
                               "effective_size": r["effective_size"]}
                              for r in brokerage.lowest_constraint(measured["holes"], top)],
    }
    if groups is not None:
        tops = brokerage.top_per_role(measured["counts"], measured["roles"], top)
        columns = _brokerage_columns(measured["roles"])
        result.update({
            "group_column": group_column, "role_names": measured["roles"],
            "roles": measured["counts"], "left_out_paths": measured["left_out"],
            "top_per_role": {role: [{"id": r["id"], "label": label.get(r["id"]),
                                     "count": r["count"]} for r in rows]
                             for role, rows in tops.items()},
        })
    result["set_aside"] = set_aside
    result["notes"] = _chance_notes(read, set_aside)
    result["columns_written"] = []
    if write_columns:
        names = [name for name, _ in columns]
        held = await _existing_node_columns(names)
        if held.get("success") is False:
            return fmt(held)
        if held and not overwrite:
            return fmt(_exists_error(list(held)))
        for name, kind in columns:
            if name in held and held[name] not in _SAME_KIND[kind]:
                # Gephi converts a value to the column's type: 0.72 into an Integer column is 0.
                return fmt({"success": False,
                            "error": f"Column {name} holds {held[name]} values, and its values "
                                     f"here are {kind}s, so writing over it would change them. "
                                     "Delete or rename it with gephi_edit_column, or leave "
                                     "write_columns off."})
        failed = await _write_brokerage_columns(result, columns, overwrite)
        if failed is not None:
            return fmt(failed)
        result["columns_written"] = names
    measures = ["structural_holes"] + (["brokerage_roles"] if groups is not None else [])
    LEDGER.record("brokerage", measures=measures,
                  group_column=group_column, weighted=weighted,
                  columns_written=result["columns_written"])
    return fmt(result)

@_tool(name="gephi_compare_nodes")
async def gephi_compare_nodes(id_a: str, id_b: str, metric: str) -> str:
    """Compare two nodes on one metric — a deterministic answer to "which is more X?".

    Reads both nodes and reports each one's value for `metric` and which is
    higher. Turns a claim like "she is more central than he is" into a single
    checkable call instead of two reads plus manual arithmetic.

    metric: a node column that already exists — either a computed statistic in
    the node's attributes ("Betweenness Centrality", "Degree", "pageranks",
    "frequency") or a built-in field ("size"). If the column is absent, this
    errors and tells you to compute the relevant statistic first (e.g. run the
    betweenness statistic before comparing betweenness). Attributes are checked
    before top-level fields.

    Returns {success, metric, a, b, higher, difference}. `higher` is the id of
    the larger value, or null on a tie. `difference` is abs(a - b). A value that
    is NaN (a statistic undefined for that node) is refused: it ranks nowhere, and so is a
    true/false column, which is a yes or no rather than a measure.
    """
    def _value(node: dict) -> Any:
        attrs = node.get("attributes") or {}
        if metric in attrs:
            return attrs[metric]
        if metric in node:
            return node[metric]
        return None

    ra = await gephi.request("GET", f"/graph/node/get/{id_a}")
    if not ra.get("success", True):
        return fmt(ra)
    rb = await gephi.request("GET", f"/graph/node/get/{id_b}")
    if not rb.get("success", True):
        return fmt(rb)

    va = _value(ra.get("node", {}))
    vb = _value(rb.get("node", {}))
    missing = [nid for nid, v in ((id_a, va), (id_b, vb)) if v is None]
    if missing:
        return fmt({"success": False,
                    "error": f"metric {metric!r} not found on node(s) {missing} — "
                             f"compute that statistic first, then compare."})
    # A boolean is a yes or no, not a measure, though Python counts True as 1.
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (va, vb)):
        return fmt({"success": False,
                    "error": f"metric {metric!r} is not numeric (got {va!r}, {vb!r})."})
    unranked = [nid for nid, v in ((id_a, va), (id_b, vb)) if math.isnan(v)]
    if unranked:
        # Every comparison with NaN is false, so it would read as the lower value, or a tie.
        return fmt({"success": False,
                    "error": f"metric {metric!r} is not a number (NaN) on node(s) {unranked}, "
                             "so neither node is higher. The statistic is undefined there; "
                             "compare on another metric."})

    higher = None if va == vb else (id_a if va > vb else id_b)
    return fmt({"success": True, "metric": metric, "a": va, "b": vb,
                "higher": higher, "difference": abs(va - vb)})


_VERDICTS = {"confirmed": "confirmed", "refuted": "refuted", "cant_tell": "cannot tell"}


@_tool(name="gephi_claim_record")
async def gephi_claim_record(claim: str, classification: str, verdict: str,
                             metric: str | None = None,
                             nodes: list[str] | None = None,
                             values: dict[str, float] | None = None,
                             numbers: dict[str, Any] | None = None,
                             caveat: str = "",
                             export: str | None = None) -> CallToolResult:
    """Record a verified claim with its receipts, checked against the live graph.

    Call this once a claim has been measured and a verdict reached, passing the
    node ids and numbers the verdict rests on. The tool re-reads every cited node
    from Gephi and compares each cited value with the live value of `metric`, so
    the record cannot restate numbers the graph does not hold. The result is a
    structured record a person can read, cite, or hand to a reviewer: claim,
    classification, metric, verdict, the evidence nodes with their labels and
    live values, any other cited numbers, the checks, and a caption sentence.

    classification: comparison | connectivity | centrality | robustness | grouping.
    verdict: confirmed | refuted | cant_tell. The tool never changes the verdict;
    `verified` reports only whether the receipts matched the graph: true when at
    least one value was cited under `values`, every one equals the live value, and
    every cited node exists. `checks.status` tells the two ways it can be false
    apart: "mismatch" (a cited node is missing or a cited value differs; measure
    again) and "nothing_checked" (no value was cited, so nothing was compared).
    values: {node_id: cited value of `metric`}; list each node under `nodes` too.
    A grouping or connectivity claim has values as well: cite each node's
    "Modularity Class" or "Component ID". numbers: other cited figures (a
    within-group edge share, a component count), kept as given and never re-read;
    the caption says so.
    export: optional path; writes the record as JSON for a methods appendix.
    Writes nothing to the graph; the only side effect is that file, when asked.
    """
    if verdict not in _VERDICTS:
        return CallToolResult(
            content=[TextContent(type="text", text=fmt({
                "success": False,
                "error": f"verdict must be one of {sorted(_VERDICTS)}, got {verdict!r}"}))],
            is_error=True)
    nodes = nodes or []
    values = values or {}
    evidence = []
    missing: list[str] = []
    mismatches: list[dict[str, Any]] = []
    for nid in nodes:
        r = await gephi.request("GET", f"/graph/node/get/{nid}")
        if not r.get("success", True) or "node" not in r:
            missing.append(nid)
            continue
        node = r["node"]
        attrs = node.get("attributes") or {}
        live = None
        if metric is not None:
            live = attrs.get(metric, node.get(metric))
        entry: dict[str, Any] = {"id": nid, "label": node.get("label", nid)}
        if metric is not None:
            entry["value"] = live
        if nid in values:
            cited = values[nid]
            entry["cited"] = cited
            # A metric the node does not carry matches nothing, not even a cited null.
            if live is None or not _close(cited, live):
                mismatches.append({"id": nid, "cited": cited, "live": live})
        evidence.append(entry)
    for nid in values:
        if nid not in nodes:
            missing.append(nid)
    matched = sum("cited" in entry for entry in evidence) - len(mismatches)
    status = "mismatch" if missing or mismatches else "matched" if matched else "nothing_checked"
    verified = status == "matched"
    record: dict[str, Any] = {
        "claim": claim, "classification": classification, "metric": metric,
        "verdict": verdict, "verified": verified,
        "evidence": {"nodes": evidence},
        "numbers": numbers or {},
        "caveat": caveat,
        "checks": {"status": status, "values_matched": matched,
                   "nodes_checked": len(nodes) - len([m for m in missing if m in nodes]),
                   "nodes_missing": missing, "value_mismatches": mismatches},
    }
    record["caption"] = _claim_caption(record)
    if export:
        with open(os.path.expanduser(export), "w", encoding="utf-8") as fh:
            json.dump(record, fh, indent=2)
        record["export"] = export
    text = record["caption"]
    if status == "nothing_checked":
        text += (" To verify the record, cite under `values` what the nodes hold for `metric`; "
                 "a claim that rests only on `numbers` cannot be verified this way.")
    elif not verified:
        text += (" Receipts did not match the graph:"
                 + (f" missing nodes {missing};" if missing else "")
                 + (f" value mismatches {mismatches};" if mismatches else ""))
    return CallToolResult(content=[TextContent(type="text", text=text)],
                          structured_content=record)


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=1e-9)
    return a == b


def _claim_caption(rec: dict[str, Any]) -> str:
    """One sentence a person can paste: claim, verdict, the numbers, the caveat."""
    parts = [f"Claim: {rec['claim'].rstrip('.')}", f"Verdict: {_VERDICTS[rec['verdict']]}"]
    if rec["metric"] and rec["evidence"]["nodes"]:
        vals = ", ".join(f"{n['label']} = {n['value']}" if n["value"] is not None
                         else f"{n['label']} has no value" for n in rec["evidence"]["nodes"])
        parts.append(f"{rec['metric']}: {vals}")
    if rec["numbers"]:
        parts.append("Given, not re-read: "
                     + ", ".join(f"{k} = {v}" for k, v in rec["numbers"].items()))
    if rec["checks"]["status"] == "nothing_checked":
        parts.append("no cited value was checked against the live graph")
    elif not rec["verified"]:
        parts.append("receipts did not match the live graph")
    if rec["caveat"]:
        parts.append(f"Caveat: {rec['caveat'].rstrip('.')}")
    return ". ".join(parts) + "."


# ─── Import ──────────────────────────────────────────────────

def _import_body(file: str, mode: str | None, max_node_size: float | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"file": file}
    if mode is not None:
        body["mode"] = mode
    if max_node_size is not None:
        body["max_node_size"] = max_node_size
    return body

def _edge_list_facts(file: str) -> dict[str, Any] | None:
    """What a spreadsheet edge list says for itself: whether it states direction, and its rows.

    Returns None for anything that is not a readable edge list (no source and target columns,
    not text, not there), so the caller says only what it knows.
    """
    try:
        with open(file, newline="", encoding="utf-8-sig") as handle:
            header = handle.readline()
            delimiter = max(",;\t", key=header.count)
            names = [h.strip().lower() for h in next(csv.reader([header], delimiter=delimiter), [])]
            if "source" not in names or "target" not in names:
                return None
            src, tgt = names.index("source"), names.index("target")
            rows = sum(1 for row in csv.reader(handle, delimiter=delimiter)
                       if len(row) > max(src, tgt) and row[src].strip() and row[tgt].strip())
    except (OSError, UnicodeDecodeError, csv.Error):
        return None
    return {"states_direction": "type" in names, "rows": rows}


def _explain_import(result: Any, file: str, mode: str | None = None) -> Any:
    """Say in plain words what Gephi decided while importing, where it changes later numbers."""
    if not (isinstance(result, dict) and result.get("success")):
        return result
    spreadsheet = file.lower().endswith((".csv", ".tsv"))
    facts = _edge_list_facts(file) if spreadsheet else None
    issues = result.get("import_issues") or []
    if any("parallel edges" in str(i.get("message", "")).lower() for i in issues):
        counted = ""
        ties = result.get("edge_count")
        # In append mode edge_count is the whole graph's, so the difference would mean nothing.
        if facts and mode != "append" and isinstance(ties, int) and facts["rows"] > ties:
            result["merged_rows"] = {"rows": facts["rows"], "ties": ties,
                                     "merged": facts["rows"] - ties}
            counted = f"The file has {facts['rows']} rows and the graph has {ties} ties. "
        result["merged_rows_note"] = (
            "Some rows named the same pair of nodes more than once. " + counted + "Gephi merged "
            "each repeated pair into one tie and added the rows' weights together, so an edge "
            "weight now counts how many rows the pair had (or sums their weights). Tell the "
            "person, and read weights as counts."
        )
    if spreadsheet and not (facts and facts["states_direction"]):
        result["direction_note"] = (
            "Gephi reads a spreadsheet edge list as directed unless the file says otherwise. "
            "The direction here is that default, not a fact about the data: ask whether the "
            "ties have a direction before reading in-degree, out-degree or reciprocity."
        )
    return result


@_tool(name="gephi_import_gexf")
async def gephi_import_gexf(file: str, mode: _ImportMode | None = None) -> str:
    """Import a graph from a GEXF file into a new workspace (see gephi_import_file for `mode`)."""
    return fmt(await gephi.request("POST", "/import/gexf", json_data=_import_body(file, mode)))

@_tool(name="gephi_import_graphml")
async def gephi_import_graphml(file: str, mode: _ImportMode | None = None) -> str:
    """Import a graph from a GraphML file into a new workspace (see gephi_import_file for `mode`)."""
    return fmt(await gephi.request("POST", "/import/graphml", json_data=_import_body(file, mode)))

@_tool(name="gephi_import_csv")
async def gephi_import_csv(file: str, mode: _ImportMode | None = None) -> str:
    """Import a graph from a CSV file into a new workspace (see gephi_import_file for `mode`)."""
    return fmt(_explain_import(
        await gephi.request("POST", "/import/csv", json_data=_import_body(file, mode)), file, mode))

@_tool(name="gephi_import_file")
async def gephi_import_file(file: str, max_node_size: float | None = None,
                           mode: _ImportMode | None = None) -> str:
    """Import a graph from any supported format (GEXF, GraphML, GML, CSV, DOT, Pajek, ...).

    Auto-detected by extension. If the imported graph looks collapsed into a small
    cluster, the file's coordinates are very small; run a layout.

    `mode`: by default ("new_workspace") the file opens in its own workspace, as it does
    from Gephi's File > Open, so its time format and id type always fit. An empty workspace
    still under Gephi's default name ("Workspace 1") is removed; one holding a graph, or one
    the person named, is kept, and gephi_switch_workspace returns to it. "append" adds the file to the current workspace instead, for merging two files;
    Gephi refuses when their settings differ (for example one has timestamps and the other
    intervals). When Gephi merged repeated rows into weighted ties the reply says so in
    `merged_rows_note` (with the counts in `merged_rows` when the file can be read), and a
    spreadsheet edge list with no Type column carries `direction_note`, because Gephi reads
    it as directed by default; pass both on to the person.
    Warnings Gephi raised while reading the file come back as `import_issues`;
    tell the user about any that matter, such as nodes Gephi created because an edge names a node the file does not list.

    No file path? (e.g. the user attached a spreadsheet/CSV/JSON/RDF in chat):
    parse the content yourself and build the graph with gephi_add_nodes +
    gephi_add_edges in batches — that path handles ANY format you can read.
    Common shapes: edge list (source,target[,weight] rows) -> add directly;
    adjacency matrix -> one edge per nonzero cell; two-column co-occurrence
    (person,event) -> bipartite, or project it (edge when two rows share a
    value); rows-as-entities with attributes -> nodes with attributes, then
    edges from a relationship column or attribute similarity; RDF triples ->
    subject/object as nodes, predicate as edge label.

    `max_node_size` caps imported node sizes. Leave it unset and the file's own sizes are
    kept, so an import followed by an export round-trips unchanged. Set it (30 is a sensible
    value) when a GEXF carries `viz:size` values large enough that a few nodes cover the
    whole map; the reply then reports how many nodes were changed.
    """
    return fmt(_explain_import(
        await gephi.request("POST", "/import/file",
                            json_data=_import_body(file, mode, max_node_size)), file, mode))


@_tool(name="gephi_generate_graph")
async def gephi_generate_graph(
    model: Annotated[Literal["preferential_attachment", "random"], Field(
        description="preferential_attachment (Barabasi-Albert: hubs emerge) or random (Erdos-Renyi)")],
    nodes: Annotated[int, Field(ge=2, le=100_000, description=(
        "How many nodes. Up to 100,000; the random model allows up to 20,000."))],
    edges_per_node: Annotated[int | None, Field(ge=1, le=1000, description=(
        "preferential_attachment only: links each new node makes (default 2); less than nodes."))] = None,
    wiring_probability: Annotated[float | None, Field(gt=0, le=1, description=(
        "random only: chance that any two nodes are linked (default 0.05)."))] = None,
    seed: Annotated[int | None, Field(description=(
        "preferential_attachment only: makes the graph reproducible; one is chosen and returned "
        "when omitted."))] = None,
) -> str:
    """Generate a synthetic graph with Gephi's own generators, in a new workspace.

    For teaching, for trying a layout or statistic on a graph of known shape, and for
    comparing a real network with a model of the same size (a null model). Never use it
    as data about the person's network.

    `model`:
    - "preferential_attachment" (Barabasi-Albert, Gephi 0.11.4+): starts from a star of
      `edges_per_node` + 1 nodes, then attaches each new node to `edges_per_node` (default 2)
      existing nodes chosen in proportion to their degree, so a few hubs emerge. It has
      exactly edges_per_node + (nodes - edges_per_node - 1) * edges_per_node edges. Its
      heavy-tailed degrees come from the model; they say nothing about whether any real
      network is scale-free, and a real network's degrees should never be described that way.
      Up to 100,000 nodes and 2 million edges. `seed` makes it reproducible; without one, a seed is chosen and
      returned, so it can always be made again.
    - "random" (Erdos-Renyi): links each pair of nodes with `wiring_probability`
      (default 0.05). Up to 20,000 nodes and about 2 million expected edges. Gephi's random
      generator takes no seed, so this graph cannot be made again (`reproducible: false`);
      save or export it to keep it.

    Both models make an undirected graph (`directed: false`, plugin 1.6.0+). The workspace is
    named after the model and its settings; an empty workspace still under Gephi's default name
    is removed, and one the person named is kept. Returns node_count, edge_count, the settings
    used, and `reproducible`. A seed reproduces the structure; Gephi numbers node ids from a
    counter, so the ids differ between two runs of the same seed.
    """
    body: dict[str, Any] = {"model": model, "nodes": nodes}
    if edges_per_node is not None:
        body["edges_per_node"] = edges_per_node
    if wiring_probability is not None:
        body["wiring_probability"] = wiring_probability
    if seed is not None:
        body["seed"] = seed
    return fmt(await gephi.request("POST", "/graph/generate", json_data=body))


# ==================== Main Entry Point ====================

if __name__ == "__main__":
    mcp.run()
