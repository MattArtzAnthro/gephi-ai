"""gephi_brokerage: the tool around brokerage.py.

Spec: specs/brokerage

The module computes the measures; these tests hold the tool to reading the whole graph, writing
to Gephi only when asked and never over an existing column without leave, and putting each run
on the receipt.
"""

import json

import networkx as nx
import pytest

import brokerage
import gephi_mcp
from session_ledger import Ledger

GROUP = {"a1": "A", "a2": "A", "a3": "A", "b1": "B", "b2": "B", "c1": "C"}
PAIRS = [("a1", "a2"), ("a2", "a3"), ("a1", "b1"), ("b1", "a3"), ("a2", "b2"), ("b2", "c1"),
         ("c1", "b1"), ("c1", "a2")]


def nodes(groups=GROUP, title="Team", isolate=True):
    rows = [{"id": n, "label": n.upper(), "attributes": {title: g}} for n, g in groups.items()]
    if isolate:
        rows.append({"id": "z", "label": "Z", "attributes": {title: "A"}})
    return rows


def edges(pairs=PAIRS, directed=True, weights=None):
    return [{"source": s, "target": t, "directed": directed,
             "weight": 1.0 if weights is None else weights[i]}
            for i, (s, t) in enumerate(pairs)]


class Recorder:
    """The plugin's listing, column and attribute endpoints."""

    def __init__(self, node_list=None, edge_list=None, node_total=None, edge_total=None,
                 columns=(), write_reply=None):
        self.calls = []
        self.node_list = nodes() if node_list is None else node_list
        self.edge_list = edges() if edge_list is None else edge_list
        self.node_total = len(self.node_list) if node_total is None else node_total
        self.edge_total = len(self.edge_list) if edge_total is None else edge_total
        # A name alone is a Double column; (name, type) gives the type the listing reports.
        self.columns = [{"id": c.lower(), "title": c, "type": kind, "property": False}
                        for c, kind in (c if isinstance(c, tuple) else (c, "Double")
                                        for c in columns)]
        self.write_reply = write_reply or {"success": True, "set": len(self.node_list),
                                           "not_found": 0}

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        self.calls.append({"method": method, "endpoint": endpoint, "params": params,
                           "json": json_data})
        limit = int((params or {}).get("limit", 100))
        if method == "GET" and endpoint == "/graph/nodes":
            return {"success": True, "nodes": self.node_list[:limit], "total": self.node_total}
        if method == "GET" and endpoint == "/graph/edges":
            return {"success": True, "edges": self.edge_list[:limit], "total": self.edge_total}
        if method == "GET" and endpoint == "/graph/columns":
            return {"success": True, "target": "node", "columns": self.columns}
        if method == "POST" and endpoint == "/graph/columns/add":
            # The plugin's own reply for a column the table already holds.
            name = json_data["name"].lower()
            held = next((c for c in self.columns if name in (c["id"], c["title"].lower())), None)
            if held is not None:
                return {"success": False, "error": f"Column already exists: {held['title']} "
                                                  f"(id {held['id']})"}
            return {"success": True}
        if method == "POST" and endpoint == "/graph/nodes/attributes":
            return self.write_reply
        raise AssertionError(f"unexpected call {method} {endpoint}")

    def writes(self):
        return [c for c in self.calls if c["endpoint"] == "/graph/nodes/attributes"]


@pytest.fixture
def ledger(monkeypatch):
    fresh = Ledger()
    monkeypatch.setattr(gephi_mcp, "LEDGER", fresh)
    return fresh


def use(monkeypatch, rec):
    monkeypatch.setattr(gephi_mcp.gephi, "request", rec)
    return rec


async def run(**kw):
    return json.loads(await gephi_mcp.gephi_brokerage(**kw))


# ─── R3.2: nothing written unless asked ───────────────────────────────────────

async def test_r3_2_without_write_columns_only_get_requests_reach_gephi(monkeypatch, ledger):
    rec = use(monkeypatch, Recorder())
    out = await run(group_column="team")
    assert out["success"] is True
    assert rec.calls and all(c["method"] == "GET" for c in rec.calls)
    assert out["columns_written"] == []


async def test_a_refused_top_sends_no_request(monkeypatch, ledger):
    rec = use(monkeypatch, Recorder())
    for top in (0, 1001):
        out = await run(top=top)
        assert out == {"success": False, "error": "top must be between 1 and 1,000."}
    assert rec.calls == []
    assert (await run(top=1000))["success"] and (await run(top=1))["success"]


# ─── R1 through the tool: the reported values ─────────────────────────────────

async def test_r1_the_tool_reports_networkx_values_for_every_node(monkeypatch, ledger):
    use(monkeypatch, Recorder())
    out = await run()
    ref = nx.DiGraph(PAIRS)
    constraint = nx.constraint(ref)
    for node, value in constraint.items():
        assert out["holes"][node]["constraint"] == pytest.approx(value, abs=1e-9)
    assert out["holes"]["z"] == {"constraint": None, "effective_size": None}
    assert out["graph"] == {"nodes": 7, "ties": 8, "directed": True}
    assert out["weighted"] is False
    assert "roles" not in out and "top_per_role" not in out


async def test_r1_3_weighted_reaches_the_measures(monkeypatch, ledger):
    weights = [1.0, 5.0, 1.0, 2.0, 1.0, 3.0, 1.0, 1.0]
    use(monkeypatch, Recorder(edge_list=edges(weights=weights)))
    out = await run(weighted=True)
    ref = nx.DiGraph()
    ref.add_weighted_edges_from((s, t, w) for (s, t), w in zip(PAIRS, weights, strict=True))
    for node, value in nx.constraint(ref, weight="weight").items():
        assert out["holes"][node]["constraint"] == pytest.approx(value, abs=1e-9)
    assert out["weighted"] is True


async def test_r1_5_lowest_constraint_rows_carry_the_label_and_respect_top(monkeypatch, ledger):
    use(monkeypatch, Recorder())
    out = await run(top=3)
    rows = out["lowest_constraint"]
    assert len(rows) == 3
    assert [r["constraint"] for r in rows] == sorted(r["constraint"] for r in rows)
    assert all(r["label"] == r["id"].upper() for r in rows)
    assert set(rows[0]) == {"id", "label", "constraint", "effective_size"}


# ─── R2 through the tool ──────────────────────────────────────────────────────

async def test_r2_roles_come_from_the_named_column(monkeypatch, ledger):
    rec = use(monkeypatch, Recorder())
    out = await run(group_column="team", top=2)
    nodes_read = next(c for c in rec.calls if c["endpoint"] == "/graph/nodes")
    assert nodes_read["params"]["columns"] == "team"
    assert out["group_column"] == "team"
    assert out["role_names"] == list(brokerage.ROLES_DIRECTED)
    assert out["roles"]["a2"]["total"] == 4
    assert out["left_out_paths"] == 0
    assert out["top_per_role"]["total"] == [{"id": "a2", "label": "A2", "count": 4},
                                            {"id": "b1", "label": "B1", "count": 2}]


async def test_r2_4_a_column_no_node_holds_is_refused_by_name(monkeypatch, ledger):
    blank = {n: None for n in GROUP}
    use(monkeypatch, Recorder(node_list=nodes(blank, isolate=False)))
    out = await run(group_column="Team")
    assert out == {"success": False, "error": "No node has a value in column Team. Check the "
                                              "column name with gephi_get_columns."}
    assert ledger.receipt()["analyses"] == []


async def test_r2_3_an_undirected_graph_reports_the_merged_role(monkeypatch, ledger):
    use(monkeypatch, Recorder(edge_list=edges(directed=False)))
    out = await run(group_column="team")
    assert out["role_names"] == list(brokerage.ROLES_UNDIRECTED)
    assert out["graph"]["directed"] is False


async def test_mixed_direction_is_measured_undirected_and_noted(monkeypatch, ledger):
    mixed = edges()
    mixed[0]["directed"] = False
    use(monkeypatch, Recorder(edge_list=mixed))
    out = await run()
    assert out["graph"]["directed"] is False
    assert any("mixes directed and undirected" in n for n in out["notes"])


async def test_set_aside_ties_are_counted_and_noted(monkeypatch, ledger):
    use(monkeypatch, Recorder(edge_list=edges([*PAIRS, ("a1", "a2"), ("b1", "b1")])))
    out = await run()
    assert out["set_aside"] == {"self_loops": 1, "repeated_ties": 1}
    assert any("1 self-loops and 1 repeated ties" in n for n in out["notes"])


# ─── R3.4 and the edge limit ──────────────────────────────────────────────────

async def test_r3_4_a_short_node_read_is_refused(monkeypatch, ledger):
    use(monkeypatch, Recorder(node_total=50))
    out = await run(write_columns=True)
    assert out["success"] is False and "50 nodes" in out["error"]
    assert ledger.receipt()["analyses"] == []


async def test_r3_4_a_graph_past_the_edge_limit_is_refused_with_the_limit(monkeypatch, ledger):
    monkeypatch.setattr(gephi_mcp, "BROKERAGE_MAX_EDGES", 5)
    rec = use(monkeypatch, Recorder())
    out = await run(write_columns=True)
    assert out == {"success": False,
                   "error": "The graph has 8 edges; this measure handles up to 5. Measure a "
                            "component or an ego network in its own workspace."}
    assert rec.writes() == []
    edge_read = next(c for c in rec.calls if c["endpoint"] == "/graph/edges")
    assert edge_read["params"]["limit"] == 5


def test_the_edge_limit_is_100_000():
    assert gephi_mcp.BROKERAGE_MAX_EDGES == 100_000


# ─── R3.1 and R3.3: writing columns ───────────────────────────────────────────

def written_values(rec):
    (write,) = rec.writes()
    return {u["id"]: u["attributes"] for u in write["json"]["updates"]}


async def test_r3_1_write_columns_sends_one_batch_holding_the_reported_values(monkeypatch,
                                                                              ledger):
    rec = use(monkeypatch, Recorder())
    out = await run(group_column="team", write_columns=True)
    sent = written_values(rec)
    columns = ["constraint", "effective_size",
               *[f"broker_{r}" for r in brokerage.ROLES_DIRECTED], "broker_total"]
    assert out["columns_written"] == columns
    for node, values in out["holes"].items():
        assert sent[node]["constraint"] == values["constraint"]
        assert sent[node]["effective_size"] == values["effective_size"]
    for node, counts in out["roles"].items():
        for role in brokerage.ROLES_DIRECTED:
            assert sent[node][f"broker_{role}"] == counts[role]
        assert sent[node]["broker_total"] == counts["total"]
    # Undefined is empty, never 0.
    assert sent["z"]["constraint"] is None and sent["z"]["effective_size"] is None


async def test_r3_1_the_columns_are_made_with_number_types_first(monkeypatch, ledger):
    rec = use(monkeypatch, Recorder())
    await run(group_column="team", write_columns=True)
    made = [c["json"] for c in rec.calls if c["endpoint"] == "/graph/columns/add"]
    assert {"name": "constraint", "type": "double", "target": "node"} in made
    assert {"name": "broker_total", "type": "integer", "target": "node"} in made
    first_write = next(i for i, c in enumerate(rec.calls)
                       if c["endpoint"] == "/graph/nodes/attributes")
    assert all(i < first_write for i, c in enumerate(rec.calls)
               if c["endpoint"] == "/graph/columns/add")


async def test_r3_1_without_a_group_column_only_the_hole_columns_are_written(monkeypatch,
                                                                             ledger):
    rec = use(monkeypatch, Recorder())
    out = await run(write_columns=True)
    assert out["columns_written"] == ["constraint", "effective_size"]
    assert set(written_values(rec)["a1"]) == {"constraint", "effective_size"}


async def test_r3_1_a_failed_write_is_reported_not_hidden(monkeypatch, ledger):
    use(monkeypatch, Recorder(write_reply={"success": False, "error": "No project open"}))
    out = await run(write_columns=True)
    assert out["success"] is False and "No project open" in out["error"]
    assert ledger.receipt()["analyses"] == []


async def test_r3_3_an_existing_column_is_refused_by_name(monkeypatch, ledger):
    rec = use(monkeypatch, Recorder(columns=["Constraint", "Effective_Size", "Label"]))
    out = await run(write_columns=True)
    assert out == {"success": False,
                   "error": "Columns constraint, effective_size already exist. Pass "
                            "overwrite=true to replace them, or leave write_columns off."}
    assert all(c["method"] == "GET" for c in rec.calls)


async def test_r3_3_one_existing_column_is_named_alone(monkeypatch, ledger):
    use(monkeypatch, Recorder(columns=["broker_total"]))
    out = await run(group_column="team", write_columns=True)
    assert out["error"] == ("Column broker_total already exists. Pass overwrite=true to replace "
                            "it, or leave write_columns off.")


async def test_r3_3_overwrite_replaces_an_existing_column(monkeypatch, ledger):
    rec = use(monkeypatch, Recorder(columns=["constraint", "effective_size"]))
    out = await run(write_columns=True, overwrite=True)
    assert out["success"] is True
    assert out["columns_written"] == ["constraint", "effective_size"]
    assert len(rec.writes()) == 1


async def test_r3_3_columns_that_do_not_exist_need_no_overwrite(monkeypatch, ledger):
    use(monkeypatch, Recorder(columns=["Label", "Degree"]))
    assert (await run(write_columns=True))["success"] is True


# ─── R4.5: the receipt ────────────────────────────────────────────────────────

async def test_r4_5_the_receipt_records_measures_group_column_and_columns_written(monkeypatch,
                                                                                  ledger):
    use(monkeypatch, Recorder())
    await run()
    await run(group_column="team", weighted=True, write_columns=True)
    assert ledger.receipt()["analyses"] == [
        {"operation": "brokerage", "measures": ["structural_holes"], "group_column": None,
         "weighted": False, "columns_written": []},
        {"operation": "brokerage", "measures": ["structural_holes", "brokerage_roles"],
         "group_column": "team", "weighted": True,
         "columns_written": ["constraint", "effective_size",
                             *[f"broker_{r}" for r in brokerage.ROLES_DIRECTED],
                             "broker_total"]},
    ]


def test_the_tool_is_annotated_as_a_write_that_is_not_destructive():
    listed = {t.name: t for t in gephi_mcp.mcp._tool_manager.list_tools()}
    tool = listed["gephi_brokerage"]
    assert tool.annotations.read_only_hint is False
    assert tool.annotations.destructive_hint is False


class Failing(Recorder):
    def __init__(self, endpoint, reply, **kw):
        super().__init__(**kw)
        self.endpoint, self.reply = endpoint, reply

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == self.endpoint:
            self.calls.append({"method": method, "endpoint": endpoint, "params": params,
                               "json": json_data})
            return self.reply
        return await super().__call__(method, endpoint, params, json_data, timeout)


async def test_r3_3_a_column_listing_that_fails_stops_the_write(monkeypatch, ledger):
    rec = use(monkeypatch, Failing("/graph/columns", {"success": False, "error": "busy"}))
    out = await run(write_columns=True)
    assert out == {"success": False, "error": "busy"}
    assert rec.writes() == []


async def test_r3_1_a_column_gephi_cannot_make_stops_the_write(monkeypatch, ledger):
    rec = use(monkeypatch, Failing("/graph/columns/add",
                                   {"success": False, "error": "bad type"}))
    out = await run(write_columns=True)
    assert out == {"success": False, "error": "bad type"}
    assert rec.writes() == []


MADE_MEANWHILE = {"success": False, "error": "Column already exists: constraint (id constraint)"}


async def test_r3_3_a_column_made_after_the_listing_is_refused_without_overwrite(monkeypatch,
                                                                                  ledger):
    rec = use(monkeypatch, Failing("/graph/columns/add", MADE_MEANWHILE))
    out = await run(write_columns=True)
    assert out == {"success": False,
                   "error": "Column constraint already exists. Pass overwrite=true to replace "
                            "it, or leave write_columns off."}
    assert rec.writes() == [] and ledger.receipt()["analyses"] == []


async def test_r3_3_a_column_made_after_the_listing_is_replaced_with_overwrite(monkeypatch,
                                                                                ledger):
    rec = use(monkeypatch, Failing("/graph/columns/add", MADE_MEANWHILE))
    out = await run(write_columns=True, overwrite=True)
    assert out["success"] is True and len(rec.writes()) == 1


async def test_r3_1_a_write_that_misses_nodes_is_an_error_not_a_result(monkeypatch, ledger):
    use(monkeypatch, Recorder(write_reply={"success": True, "set": 0, "not_found": 7}))
    out = await run(write_columns=True)
    assert out["success"] is False
    assert "7 nodes" in out["error"] and "run gephi_brokerage again" in out["error"].lower()
    assert ledger.receipt()["analyses"] == []


@pytest.mark.parametrize("held", [("constraint", "Integer"), ("effective_size", "String"),
                                  ("broker_total", "Double")])
async def test_r3_1_overwrite_refuses_a_column_whose_type_would_change_the_values(
        monkeypatch, ledger, held):
    rec = use(monkeypatch, Recorder(columns=[held]))
    out = await run(group_column="team", write_columns=True, overwrite=True)
    name, kind = held
    wanted = "integer" if name.startswith("broker_") else "double"
    assert out == {"success": False,
                   "error": f"Column {name} holds {kind} values, and its values here are "
                            f"{wanted}s, so writing over it would change them. Delete or rename "
                            "it with gephi_edit_column, or leave write_columns off."}
    assert rec.writes() == []


async def test_r3_1_overwrite_accepts_columns_of_the_same_kind(monkeypatch, ledger):
    use(monkeypatch, Recorder(columns=[("constraint", "Double"), ("broker_total", "Integer"),
                                       ("broker_liaison", "Long")]))
    out = await run(group_column="team", write_columns=True, overwrite=True)
    assert out["success"] is True


async def test_r3_1_an_overwrite_clears_the_broker_columns_of_a_node_with_no_group(monkeypatch,
                                                                                   ledger):
    rec = use(monkeypatch, Recorder(node_list=nodes({**GROUP, "b2": None}),
                                    columns=[("broker_total", "Integer")]))
    out = await run(group_column="team", write_columns=True, overwrite=True)
    sent = written_values(rec)
    assert "b2" not in out["roles"]
    assert all(sent["b2"][f"broker_{r}"] is None for r in [*brokerage.ROLES_DIRECTED, "total"])
    assert sent["b2"]["constraint"] == out["holes"]["b2"]["constraint"] is not None


async def test_r2_4_a_node_row_with_no_attributes_has_no_group(monkeypatch, ledger):
    rows = nodes(isolate=False)
    del next(r for r in rows if r["id"] == "b2")["attributes"]
    use(monkeypatch, Recorder(node_list=rows))
    out = await run(group_column="team")
    assert "b2" not in out["roles"] and out["left_out_paths"] == 5


# ─── R4.4 and R4.6: the claim-verifier and the docs ───────────────────────────

PACKAGES = ("claude-code", "gephi-network-analysis")


def _root():
    from pathlib import Path
    return Path(__file__).resolve().parents[2]


def _rows_naming(text, tool):
    return [line for line in text.splitlines() if line.startswith("|") and f"`{tool}" in line]


def test_r4_4_the_claim_verifier_routes_broker_claims_here():
    root = _root()
    agent = (root / "plugins/claude-code/agents/claim-verifier.md").read_text(encoding="utf-8")
    tool_line = next(line for line in agent.splitlines() if line.startswith("tools:"))
    body = agent.split("---", 2)[2]
    assert "mcp__plugin_gephi-network-analysis_gephi-ai__gephi_brokerage" in tool_line
    assert "gephi_brokerage" in body
    assert "mcp__plugin_gephi-network-analysis_gephi-ai__gephi_edge_sensitivity" in tool_line
    codex = (root / "plugins/gephi-network-analysis/skills/verify-claim/SKILL.md"
             ).read_text(encoding="utf-8")
    for text in [body, codex]:
        assert "gephi_brokerage" in text
        assert "betweenness alone" in text.lower()
    for package in PACKAGES:
        guide = (root / "plugins" / package / "skills/gephi/references/claim-verification.md"
                 ).read_text(encoding="utf-8")
        rows = _rows_naming(guide, "gephi_brokerage")
        assert any("broker" in row.lower() for row in rows), package
        assert "betweenness alone" in guide.lower(), package
        skill = (root / "plugins" / package / "skills/gephi/SKILL.md").read_text(encoding="utf-8")
        assert "gephi_brokerage" in skill, package


@pytest.mark.parametrize("package", PACKAGES)
def test_r4_6_both_tool_references_document_the_tool_and_each_parameter(package):
    import inspect
    import re

    reference = (_root() / "plugins" / package / "skills/gephi/references/tool-reference.md"
                 ).read_text(encoding="utf-8")
    assert "### gephi_brokerage\n" in reference
    section = reference.split("### gephi_brokerage\n", 1)[1].split("\n### ", 1)[0]
    params = next(line for line in section.splitlines() if line.startswith("- **Params**"))
    for name in inspect.signature(gephi_mcp.gephi_brokerage).parameters:
        assert re.search(rf"\b{name}\??:", params), f"{name} missing from {package}'s Params"
    sensitivity = reference.split("### gephi_edge_sensitivity\n", 1)[1].split("\n### ", 1)[0]
    for metric in ("effective_size", "constraint", "brokerage"):
        assert f"`{metric}`" in sensitivity, f"{metric} missing from {package}'s sensitivity"
