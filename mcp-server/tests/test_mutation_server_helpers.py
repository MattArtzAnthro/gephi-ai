"""The small decisions in gephi_mcp.py that tools are built on.

Version comparison, which tools wait their turn, whether a workspace is the one on screen, what
an undo snapshot was called before it was one, when a plugin is too old for an option. Mutation
testing changed each of these without a test failing. The cases here are the inputs on which a
changed decision gives a different answer.
"""

from __future__ import annotations

import pytest

import gephi_mcp as g

# ── versions ──────────────────────────────────────────────────────────────


def test_a_version_is_its_first_three_numbers():
    assert g._semver("1.2.3.4") == (1, 2, 3)
    assert g._semver("v0.11.4-SNAPSHOT build 77") == (0, 11, 4)
    assert g._is_behind("1.2.3.4", "1.2.3.9") is False, "a fourth number is not part of a release"


def _client(payload, seen):
    class _Resp:
        def json(self):
            return payload

    class _Client:
        def __init__(self, *args, **kwargs):
            seen.append(("opened", args, kwargs))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            seen.append(("get", url))
            if isinstance(payload, Exception):
                raise payload
            return _Resp()

    return _Client


@pytest.fixture
def lookup(monkeypatch):
    """Switch the version lookup on, with a stand-in for the HTTP client."""
    def arrange(payload, version="1.0.0"):
        seen: list = []
        g._freshness_cache.clear()
        monkeypatch.delenv("GEPHI_SKIP_UPDATE_CHECK", raising=False)
        monkeypatch.setattr(g, "__version__", version)
        monkeypatch.setattr(g.httpx, "AsyncClient", _client(payload, seen))
        return seen

    yield arrange
    g._freshness_cache.clear()


async def test_the_lookup_asks_the_published_address_and_waits_two_seconds_at_most(lookup):
    seen = lookup({"server": "1.0.0", "nbm": "1.0.0"})
    await g._check_freshness({"version": "1.0.0", "gephi_version": "0.11.4"})
    opened = [entry for entry in seen if entry[0] == "opened"]
    assert len(opened) == 1 and opened[0][2]["timeout"] == 2.0
    assert [entry[1] for entry in seen if entry[0] == "get"] == [g.LATEST_URL]


async def test_a_lookup_that_fails_says_nothing_and_is_not_repeated_for_the_same_gephi(lookup):
    seen = lookup(OSError("offline"))
    health = {"version": "1.0.0", "gephi_version": "0.11.4"}
    assert await g._check_freshness(health) is None
    assert await g._check_freshness(health) is None
    assert len([entry for entry in seen if entry[0] == "get"]) == 1


async def test_the_lookup_is_made_again_when_gephi_itself_has_changed_version(lookup):
    seen = lookup({"server": "1.0.0", "nbm": "1.0.0"})
    await g._check_freshness({"version": "1.0.0", "gephi_version": "0.11.3"})
    await g._check_freshness({"version": "1.0.0", "gephi_version": "0.11.3"})
    await g._check_freshness({"version": "1.0.0", "gephi_version": "0.11.4"})
    assert len([entry for entry in seen if entry[0] == "get"]) == 2


async def test_what_is_behind_is_named_by_component(lookup):
    lookup({"server": "2.0.0", "nbm": "1.7.0"})
    update = await g._check_freshness({"version": "1.6.0", "gephi_version": "0.11.4"})
    assert update["behind"] == [
        {"component": "gephi-ai plugin + server", "installed": "1.0.0", "latest": "2.0.0"},
        {"component": "Gephi Desktop plugin (.nbm)", "installed": "1.6.0", "latest": "1.7.0"}]


# ── how tools are announced and queued ────────────────────────────────────

def test_only_reading_tools_are_announced_as_safe_to_repeat():
    read, write = g._annotations_for("gephi_get_graph_stats"), g._annotations_for("gephi_clear_graph")
    assert (read.read_only_hint, read.idempotent_hint) == (True, True)
    assert (write.read_only_hint, write.idempotent_hint) == (False, False)


def test_only_the_health_check_is_announced_as_reaching_beyond_gephi():
    assert g._annotations_for("gephi_health_check").open_world_hint is True
    assert g._annotations_for("gephi_get_graph_stats").open_world_hint is False
    assert g._annotations_for("gephi_clear_graph").open_world_hint is False


@pytest.mark.parametrize("name, alone", [
    ("gephi_clear_graph", True), ("gephi_get_graph_stats", False),
    ("gephi_whatif", True), ("gephi_profile_graph", True),
    ("gephi_session_receipt", False), ("gephi_claim_record", False)])
def test_a_tool_waits_its_turn_when_it_changes_the_graph_or_switches_workspace(name, alone):
    assert g._runs_alone(name) is alone


# ── a plugin too old for an option ────────────────────────────────────────

def _health(monkeypatch, reply):
    calls = []

    async def request(method, endpoint, **kw):
        calls.append((method, endpoint))
        return reply

    monkeypatch.setattr(g.gephi, "request", request)
    return calls


async def test_an_older_plugin_is_refused_an_option_it_would_ignore(monkeypatch):
    calls = _health(monkeypatch, {"success": True, "version": "1.5.0"})
    assert await g._needs_plugin((1, 6, 0), "A dry run") == {
        "success": False,
        "error": "A dry run needs Gephi AI plugin 1.6.0 or later; this Gephi has 1.5.0. "
                 "Update the plugin (see gephi_health_check), or leave the option out."}
    assert calls == [("GET", "/health")]
    assert await g._needs_plugin((1, 5, 0), "A dry run") is None


async def test_a_plugin_version_with_a_suffix_is_judged_on_its_three_numbers(monkeypatch):
    _health(monkeypatch, {"success": True, "version": "1.5.0.beta"})
    refusal = await g._needs_plugin((1, 6, 0), "A cap")
    assert refusal is not None and "this Gephi has 1.5.0.beta" in refusal["error"]


@pytest.mark.parametrize("reply", [["not", "a", "dict"], "gone", None, {"success": True}])
async def test_a_plugin_whose_version_cannot_be_read_is_let_through(monkeypatch, reply):
    _health(monkeypatch, reply)
    assert await g._needs_plugin((1, 6, 0), "A cap") is None


@pytest.mark.parametrize("reply", [["not", "a", "dict"], None])
async def test_a_health_reply_that_is_not_a_record_counts_as_a_gephi_that_can_loop(monkeypatch, reply):
    calls = _health(monkeypatch, reply)
    assert await g._modularity_can_loop() is True
    assert calls == [("GET", "/health")]


# ── workspaces and snapshots ──────────────────────────────────────────────

def test_a_workspace_is_current_only_when_it_is_both_the_one_named_and_on_screen():
    wss = [{"id": 1, "current": True}, {"id": 2, "current": False}]
    assert g._is_current(wss, 1) is True
    assert g._is_current(wss, 2) is False, "named but not on screen"
    assert g._is_current(wss, 3) is False and g._is_current([], 1) is False
    assert g._is_current([{"current": True}], None) is False, "no workspace named"


def test_a_snapshots_name_gives_back_the_workspaces_own_name():
    prefix = g.UNDO_PREFIX
    assert g._original_name(f"{prefix}Fieldwork (before clear graph)") == "Fieldwork"
    assert g._original_name(f"{prefix}Wave 2 (before merge) (before clear graph)") == "Wave 2 (before merge)"
    assert g._original_name(f"{prefix}Kin (before 1990) ties") == "Kin (before 1990) ties", \
        "only a trailing '(before ...)' is the snapshot's own"
    assert g._original_name("Fieldwork (2)") == "Fieldwork (2)"


def test_a_method_record_names_a_known_change_and_gives_any_other_endpoint_as_it_is():
    assert g._graph_change("/import/gexf") == "a file was imported"
    assert g._graph_change("/graph/clear") == "the graph was cleared"
    assert g._graph_change("/something/else") == "/something/else"


# ── small conversions ─────────────────────────────────────────────────────

def test_a_note_replaces_the_messages_full_stop_and_no_note_leaves_the_message_alone():
    assert g._with_note("Removed 3 nodes.", "; undo with gephi_undo") == "Removed 3 nodes; undo with gephi_undo"
    assert g._with_note("Removed 3 nodes.", "") == "Removed 3 nodes."
    assert g._with_note("Kept MAX.", "; done") == "Kept MAX; done", "only the full stop goes"


def test_a_colour_channel_outside_0_to_255_is_held_to_that_range():
    assert g._hex(300, -5, 256) == "#ff00ff"
    assert g._hex(0, 128, 255) == "#0080ff"


@pytest.mark.parametrize("a, b, close", [
    (1_000_000.0, 1_000_000.5, True),   # within a millionth of the value
    (1_000_000.0, 1_000_002.0, False),
    (0.0, 1e-10, True),                 # within a billionth outright, where a share of zero is zero
    (0.0, 1e-8, False),
    ("a", "a", True), ("a", "b", False), (1, "1", False)])
def test_two_numbers_agree_within_a_millionth_of_their_size_or_a_billionth_outright(a, b, close):
    assert g._close(a, b) is close


# ── partitions, profiles and edge lists ───────────────────────────────────

@pytest.mark.parametrize("attributes, value", [
    ({"modularity_class": 2}, 2), ({"Modularity Class": 3}, 3), ({"MODULARITY": 1}, 1),
    ({"degree": 4, "modularity_class": 0}, 0), ({"degree": 4}, None), ({}, None), (None, None)])
def test_the_community_of_a_node_is_read_however_the_column_is_spelled(attributes, value):
    assert g._partition_value(attributes) == value


def test_a_change_in_a_measure_is_given_to_four_decimals_and_a_count_as_a_whole_number():
    before = {"nodes": 10, "density": 0.2, "degree": {"max": 7}}
    after = {"nodes": 8, "density": 0.323456789, "degree": {}}
    assert g._diff_profiles(before, after) == [
        {"metric": "nodes", "before": 10, "after": 8, "delta": -2},
        {"metric": "density", "before": 0.2, "after": 0.323456789, "delta": 0.1235},
        {"metric": "max_degree", "before": 7, "after": None}]
    delta = g._diff_profiles(before, after)[0]["delta"]
    assert type(delta) is int


def _csv(tmp_path, text, encoding="utf-8"):
    path = tmp_path / "edges.csv"
    path.write_bytes(text.encode(encoding))
    return str(path)


def test_an_edge_list_needs_both_a_source_and_a_target_column(tmp_path):
    assert g._edge_list_facts(_csv(tmp_path, "source,weight\na,1\n")) is None
    assert g._edge_list_facts(_csv(tmp_path, "target,weight\na,1\n")) is None
    assert g._edge_list_facts(_csv(tmp_path, "Source, Target ,Type\na,b,Directed\n")) == {
        "states_direction": True, "rows": 1}


def test_only_rows_that_name_both_ends_are_counted(tmp_path):
    text = "source,target\na,b\nc\n,d\ne, \nf,g\n"
    assert g._edge_list_facts(_csv(tmp_path, text)) == {"states_direction": False, "rows": 2}


def test_an_edge_list_saved_by_a_spreadsheet_with_a_byte_order_mark_is_still_read(tmp_path):
    path = _csv(tmp_path, "source;target\na;b\n", encoding="utf-8-sig")
    assert g._edge_list_facts(path) == {"states_direction": False, "rows": 1}


def test_the_separator_is_whichever_of_comma_semicolon_and_tab_the_header_uses_most(tmp_path):
    assert g._edge_list_facts(_csv(tmp_path, "source;target;XXL\na;b;1\n")) == {
        "states_direction": False, "rows": 1}
    assert g._edge_list_facts(_csv(tmp_path, "source\ttarget\na\tb\nc\td\n")) == {
        "states_direction": False, "rows": 2}
