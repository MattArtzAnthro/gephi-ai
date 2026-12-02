"""gephi_group_mixing and gephi_compare_to_random: the tools around chance.py.

Spec: specs/against-chance

The module answers the question; these tests hold the tools to reading the whole graph with GET
requests only, refusing a partial or oversized read, and putting each run on the receipt.
"""

import json

import pytest

import chance
import gephi_mcp
from session_ledger import Ledger

GROUP = {"a": "X", "b": "X", "c": "X", "d": "Y", "e": "Y", "f": "Y"}
PAIRS = [("a", "b"), ("b", "c"), ("a", "c"), ("d", "e"), ("e", "f"), ("d", "f"), ("c", "d")]


def nodes(column_title="Team"):
    return [{"id": n, "label": n.upper(), "attributes": {column_title: g}}
            for n, g in GROUP.items()]


def edges(pairs=PAIRS, directed=False):
    return [{"source": s, "target": t, "weight": 1.0, "directed": directed} for s, t in pairs]


class Recorder:
    """The plugin's two listing endpoints, paged as the plugin pages them."""

    def __init__(self, node_list=None, edge_list=None, node_total=None, edge_total=None):
        self.calls = []
        self.node_list = nodes() if node_list is None else node_list
        self.edge_list = edges() if edge_list is None else edge_list
        self.node_total = len(self.node_list) if node_total is None else node_total
        self.edge_total = len(self.edge_list) if edge_total is None else edge_total

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        self.calls.append({"method": method, "endpoint": endpoint, "params": params})
        limit = int((params or {}).get("limit", 100))
        if method == "GET" and endpoint == "/graph/nodes":
            return {"success": True, "nodes": self.node_list[:limit], "total": self.node_total}
        if method == "GET" and endpoint == "/graph/edges":
            return {"success": True, "edges": self.edge_list[:limit], "total": self.edge_total}
        raise AssertionError(f"unexpected call {method} {endpoint}")


@pytest.fixture
def ledger(monkeypatch):
    fresh = Ledger()
    monkeypatch.setattr(gephi_mcp, "LEDGER", fresh)
    return fresh


@pytest.fixture
def recorder(monkeypatch, ledger):
    rec = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    return rec


def use(monkeypatch, rec):
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    return rec


async def mixing(**kw):
    kw.setdefault("column", "team")
    kw.setdefault("permutations", 200)
    kw.setdefault("seed", 1)
    return json.loads(await gephi_mcp.gephi_group_mixing(**kw))


async def random_comparison(**kw):
    kw.setdefault("rewirings", 20)
    kw.setdefault("seed", 1)
    return json.loads(await gephi_mcp.gephi_compare_to_random(**kw))


# ─── R4.1: read only ──────────────────────────────────────────────────────────

async def test_r4_1_only_get_requests_reach_gephi(recorder):
    await mixing()
    await random_comparison()
    assert recorder.calls
    assert {c["method"] for c in recorder.calls} == {"GET"}
    assert {c["endpoint"] for c in recorder.calls} == {"/graph/nodes", "/graph/edges"}


async def test_the_mixing_read_asks_for_the_column_only(recorder):
    await mixing(column="Team")
    asked = [c["params"] for c in recorder.calls if c["endpoint"] == "/graph/nodes"]
    assert asked[0]["columns"] == "Team"


# ─── R4.2: whole graph or nothing ─────────────────────────────────────────────

async def test_r4_2_a_short_node_read_is_refused(monkeypatch, ledger):
    use(monkeypatch, Recorder(node_total=60))
    for out in (await mixing(), await random_comparison()):
        assert out["success"] is False and "part of the graph" in out["error"]
    assert ledger.receipt()["analyses"] == []


async def test_r4_2_a_short_edge_read_is_refused(monkeypatch, ledger):
    use(monkeypatch, Recorder(edge_total=500))
    out = await mixing()
    assert out["success"] is False and "500 edges" in out["error"]


# ─── R4.4: edge limits ────────────────────────────────────────────────────────

async def test_r4_4_mixing_over_the_edge_limit_is_refused_naming_the_limit(monkeypatch, ledger):
    monkeypatch.setattr(gephi_mcp, "CHANCE_MAX_EDGES", 5)
    use(monkeypatch, Recorder())
    out = await mixing()
    assert out == {"success": False,
                   "error": "The graph has 7 edges; this comparison handles up to 5. Compare a "
                            "component or an ego network in its own workspace."}


async def test_r4_4_rewiring_over_its_edge_limit_is_refused_naming_the_limit(monkeypatch, ledger):
    monkeypatch.setattr(gephi_mcp, "STRUCTURE_MAX_EDGES", 6)
    use(monkeypatch, Recorder())
    out = await random_comparison()
    assert out["success"] is False and "7 edges" in out["error"] and "up to 6" in out["error"]


def test_r4_4_the_limits_are_the_designed_ones():
    assert gephi_mcp.CHANCE_MAX_EDGES == 200_000
    assert gephi_mcp.STRUCTURE_MAX_EDGES == 20_000


# ─── Bounds are checked before Gephi is asked ─────────────────────────────────

async def test_a_shuffle_count_out_of_range_is_refused_before_any_request(recorder):
    out = await mixing(permutations=50)
    assert out == {"success": False, "error": "permutations must be between 100 and 10,000."}
    assert recorder.calls == []


async def test_a_rewiring_count_out_of_range_is_refused_before_any_request(recorder):
    out = await random_comparison(rewirings=5000)
    assert out == {"success": False, "error": "rewirings must be between 20 and 1,000."}
    assert recorder.calls == []


# ─── The results ──────────────────────────────────────────────────────────────

async def test_mixing_reads_the_column_by_its_title_and_reports_the_module_result(recorder):
    out = await mixing(column="team")
    assert out["success"] is True and out["column"] == "team" and out["numeric"] is False
    assert out["observed"]["ei"] == pytest.approx(-5 / 7)
    assert out["groups"]["X"]["size"] == 3
    assert out["sentence"] == chance.sentence(out)
    assert out["permutations"] == 200 and out["seed"] == 1


async def test_a_column_no_node_holds_is_refused_as_an_error(monkeypatch, ledger):
    use(monkeypatch, Recorder(node_list=[{"id": n, "label": n} for n in GROUP]))
    out = await mixing(column="nope")
    assert out["success"] is False and "gephi_get_columns" in out["error"]


async def test_self_loops_and_repeated_ties_are_set_aside_and_noted(monkeypatch, ledger):
    use(monkeypatch, Recorder(edge_list=edges(PAIRS + [("a", "a"), ("b", "a")])))
    out = await mixing()
    assert out["set_aside"] == {"self_loops": 1, "repeated_ties": 1}
    assert any("set aside" in note for note in out["notes"])


async def test_a_graph_of_both_directions_is_measured_as_undirected_and_says_so(monkeypatch,
                                                                               ledger):
    mixed = edges(PAIRS[:4]) + edges(PAIRS[4:], directed=True)
    use(monkeypatch, Recorder(edge_list=mixed))
    out = await mixing()
    assert out["graph"]["directed"] is False
    assert any("mixes directed and undirected" in note for note in out["notes"])


async def test_the_random_comparison_reports_both_measures_and_a_sentence(recorder):
    out = await random_comparison(rewirings=20, seed=4)
    assert out["success"] is True
    assert set(out["chance"]) == {"clustering", "modularity"}
    assert out["sentence"] == chance.sentence(out)
    assert out["rewirings"] == 20 and out["seed"] == 4


async def test_a_graph_too_small_to_rewire_is_an_error(monkeypatch, ledger):
    use(monkeypatch, Recorder(edge_list=edges([("a", "b")])))
    out = await random_comparison()
    assert out["success"] is False and "cannot be rewired" in out["error"]


# ─── R5.3: on the receipt ─────────────────────────────────────────────────────

async def test_r5_3_each_run_is_on_the_receipt_with_its_count_seed_and_shares(recorder, ledger):
    mixed = await mixing(column="team", permutations=300, seed=5)
    rewired = await random_comparison(rewirings=25, seed=6)
    assert ledger.receipt()["analyses"] == [
        {"operation": "group_mixing", "column": "team", "numeric": False, "permutations": 300,
         "seed": 5, "shares": {k: v["share"] for k, v in mixed["chance"].items()}},
        {"operation": "random_comparison", "rewirings": 25, "seed": 6,
         "shares": {k: v["share"] for k, v in rewired["chance"].items()}},
    ]


async def test_a_refused_run_is_not_on_the_receipt(monkeypatch, ledger):
    use(monkeypatch, Recorder(edge_list=edges([("a", "b")])))
    await random_comparison()
    assert ledger.receipt()["analyses"] == []


# ─── R5.4, R5.5: the claim-verifier and the docs ──────────────────────────────

ROOT = __import__("pathlib").Path(__file__).resolve().parents[2]
TOOLS = ("gephi_group_mixing", "gephi_compare_to_random")
PACKAGES = ("claude-code", "gephi-network-analysis")


def rows_naming(text, tool):
    return [line for line in text.splitlines() if line.startswith("|") and f"`{tool}" in line]


def test_r5_4_the_claim_verifier_routes_group_and_cluster_claims_here():
    agent = (ROOT / "plugins/claude-code/agents/claim-verifier.md").read_text(encoding="utf-8")
    tool_line = next(line for line in agent.splitlines() if line.startswith("tools:"))
    body = agent.split("---", 2)[2]
    for tool in TOOLS:
        assert f"mcp__plugin_gephi-network-analysis_gephi-ai__{tool}" in tool_line, tool
        assert tool in body, f"the agent's method never says when to use {tool}"
    for package in PACKAGES:
        guide = (ROOT / "plugins" / package / "skills/gephi/references/claim-verification.md"
                 ).read_text(encoding="utf-8")
        mixing_rows = rows_naming(guide, "gephi_group_mixing")
        assert any("keep to themselves" in row or "barely interact" in row for row in mixing_rows)
        random_rows = rows_naming(guide, "gephi_compare_to_random")
        assert any("cluster" in row or "communit" in row for row in random_rows)
    codex = (ROOT / "plugins/gephi-network-analysis/skills/verify-claim/SKILL.md"
             ).read_text(encoding="utf-8")
    for tool in TOOLS:
        assert tool in codex, f"the Codex verify-claim skill never names {tool}"


@pytest.mark.parametrize("package", PACKAGES)
@pytest.mark.parametrize("tool", TOOLS)
def test_r5_5_both_tool_references_document_each_tool_and_parameter(package, tool):
    import inspect
    import re

    reference = (ROOT / "plugins" / package / "skills/gephi/references/tool-reference.md"
                 ).read_text(encoding="utf-8")
    assert f"### {tool}\n" in reference
    section = reference.split(f"### {tool}\n", 1)[1].split("\n### ", 1)[0]
    params = next(line for line in section.splitlines() if line.startswith("- **Params**"))
    for name in inspect.signature(getattr(gephi_mcp, tool)).parameters:
        assert re.search(rf"\b{name}\??:", params), f"{name} missing from {package}'s Params"


@pytest.mark.parametrize("tool", TOOLS)
def test_r4_1_both_tools_are_listed_as_read_only(tool):
    listed = {t.name: t for t in gephi_mcp.mcp._tool_manager.list_tools()}
    assert listed[tool].annotations.read_only_hint is True
    assert listed[tool].annotations.destructive_hint is False
    assert not gephi_mcp._runs_alone(tool)



@pytest.mark.parametrize("call", ["mixing", "brokerage"])
async def test_a_column_name_with_a_comma_is_refused_before_any_request(recorder, call):
    # Gephi's node listing splits its columns parameter at commas, so "Dept, 2020" would come
    # back as Dept, and Dept would be measured under the other name.
    if call == "mixing":
        out = await mixing(column="Dept, 2020")
    else:
        out = json.loads(await gephi_mcp.gephi_brokerage(group_column="Dept, 2020"))
    assert out == {"success": False,
                   "error": "Column Dept, 2020 has a comma in its name, which Gephi's node "
                            "listing reads as two columns. Rename it with gephi_edit_column "
                            "and try again."}
    assert recorder.calls == []
