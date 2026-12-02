"""What the one-request tools send to Gephi, and what they hand back.

Each of these tools is one HTTP request to the plugin. The plugin reads the method, the path and
the field names, so a renamed field or a swapped verb reaches Gephi as a different request: it
answers "missing id" or, worse, applies a default. Each row states the request the plugin's
endpoint expects; the answer, a refusal included, has to come back as Gephi wrote it.
"""

import json

import pytest
from test_tools import Recorder

import gephi_mcp


class TimedRecorder(Recorder):
    """The shared recorder, also keeping the timeout each request was given."""

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        answer = await super().__call__(method, endpoint, params, json_data, timeout)
        self.calls[-1]["timeout"] = timeout
        return answer


@pytest.fixture
def rec(monkeypatch):
    r = TimedRecorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    gephi_mcp.LEDGER.reset()
    return r


NODES = [{"id": "a", "label": "Ada", "attributes": {"team": "red"}}, {"id": "b"}]
POSITIONS = [{"id": "a", "x": 1.5, "y": -2.0}]
UPDATES = [{"id": "a", "attributes": {"team": "red"}}]
COLOURS = [{"id": "a", "r": 255, "g": 0, "b": 0}]

# tool, arguments, method, endpoint, query parameters, JSON body
ONE_REQUEST = [
    ("gephi_get_project_info", {}, "GET", "/project/info", None, None),
    ("gephi_new_workspace", {}, "POST", "/workspace/new", None, None),
    ("gephi_list_workspaces", {}, "GET", "/workspace/list", None, None),
    ("gephi_duplicate_workspace", {"index": 2}, "POST", "/workspace/duplicate", None, {"index": 2}),
    ("gephi_add_nodes", {"nodes": NODES}, "POST", "/graph/nodes/add", None, {"nodes": NODES}),
    ("gephi_set_node_label", {"id": "a", "label": "Ada L."}, "POST", "/graph/node/label", None,
     {"id": "a", "label": "Ada L."}),
    ("gephi_set_node_position", {"id": "a", "x": 1.5, "y": -2.0}, "POST", "/graph/node/position",
     None, {"id": "a", "x": 1.5, "y": -2.0}),
    ("gephi_batch_set_positions", {"positions": POSITIONS}, "POST", "/graph/nodes/positions", None,
     {"positions": POSITIONS}),
    ("gephi_remove_edge", {"source": "a", "target": "b"}, "POST", "/graph/edge/remove", None,
     {"source": "a", "target": "b"}),
    ("gephi_set_edge_weight", {"source": "a", "target": "b", "weight": 2.5}, "POST",
     "/graph/edge/weight", None, {"source": "a", "target": "b", "weight": 2.5}),
    ("gephi_set_edge_label", {"source": "a", "target": "b", "label": "cites"}, "POST",
     "/graph/edge/label", None, {"source": "a", "target": "b", "label": "cites"}),
    ("gephi_query_edges", {"limit": 25, "offset": 50}, "GET", "/graph/edges",
     {"limit": 25, "offset": 50}, None),
    ("gephi_query_edges", {}, "GET", "/graph/edges", {"limit": 100, "offset": 0}, None),
    ("gephi_get_graph_type", {}, "GET", "/graph/type", None, None),
    ("gephi_add_column", {"name": "team", "type": "string"}, "POST", "/graph/columns/add", None,
     {"name": "team", "type": "string", "target": "node"}),
    ("gephi_add_column", {"name": "kind", "type": "integer", "target": "edge"}, "POST",
     "/graph/columns/add", None, {"name": "kind", "type": "integer", "target": "edge"}),
    ("gephi_set_node_attributes", {"id": "a", "attributes": {"team": "red"}}, "POST",
     "/graph/node/attributes", None, {"id": "a", "attributes": {"team": "red"}}),
    ("gephi_batch_set_node_attributes", {"updates": UPDATES}, "POST", "/graph/nodes/attributes",
     None, {"updates": UPDATES}),
    ("gephi_set_edge_attributes", {"source": "a", "target": "b", "attributes": {"kind": "cites"}},
     "POST", "/graph/edge/attributes", None,
     {"source": "a", "target": "b", "attributes": {"kind": "cites"}}),
    ("gephi_set_edge_color", {"source": "a", "target": "b", "r": 10, "g": 20, "b": 30}, "POST",
     "/appearance/edge/color", None,
     {"source": "a", "target": "b", "r": 10, "g": 20, "b": 30, "a": 255}),
    ("gephi_set_edge_color", {"source": "a", "target": "b", "r": 10, "g": 20, "b": 30, "a": 128},
     "POST", "/appearance/edge/color", None,
     {"source": "a", "target": "b", "r": 10, "g": 20, "b": 30, "a": 128}),
    ("gephi_batch_set_node_colors", {"nodes": COLOURS}, "POST", "/appearance/nodes/color", None,
     {"nodes": COLOURS}),
    ("gephi_get_available_layouts", {}, "GET", "/layout/available", None, None),
    ("gephi_get_layout_properties", {"algorithm": "ForceAtlas 2"}, "GET", "/layout/properties",
     {"algorithm": "ForceAtlas 2"}, None),
    ("gephi_set_layout_properties", {"algorithm": "ForceAtlas 2", "properties": {"gravity": 0.01}},
     "POST", "/layout/properties", None,
     {"algorithm": "ForceAtlas 2", "properties": {"gravity": 0.01}, "iterations": 1000}),
    ("gephi_set_layout_properties",
     {"algorithm": "Noverlap", "properties": {"ratio": 1.2}, "iterations": 60},
     "POST", "/layout/properties", None,
     {"algorithm": "Noverlap", "properties": {"ratio": 1.2}, "iterations": 60}),
    ("gephi_compute_connected_components", {}, "POST", "/statistics/connected-components", None,
     None),
    ("gephi_compute_hits", {}, "POST", "/statistics/hits", None, None),
    ("gephi_compute_clustering_coefficient", {}, "POST", "/statistics/clustering-coefficient",
     None, None),
    ("gephi_compute_avg_path_length", {}, "POST", "/statistics/avg-path-length", None, None),
    ("gephi_reset_filters", {}, "POST", "/filter/reset", None, None),
    ("gephi_get_preview_settings", {}, "GET", "/preview/settings", None, None),
    ("gephi_get_selection", {}, "GET", "/selection?clear=false", None, None),
    ("gephi_get_selection", {"clear": True}, "GET", "/selection?clear=true", None, None),
    ("gephi_import_graphml", {"file": "/data/net.graphml"}, "POST", "/import/graphml", None,
     {"file": "/data/net.graphml"}),
    ("gephi_import_graphml", {"file": "/data/net.graphml", "mode": "append"}, "POST",
     "/import/graphml", None, {"file": "/data/net.graphml", "mode": "append"}),
]

_IDS = [f"{row[0]}{'-' + '-'.join(row[1]) if row[1] else ''}" for row in ONE_REQUEST]


@pytest.mark.parametrize("tool,arguments,method,endpoint,params,body", ONE_REQUEST, ids=_IDS)
async def test_the_tool_sends_the_request_the_plugin_expects(rec, tool, arguments, method,
                                                             endpoint, params, body):
    await getattr(gephi_mcp, tool)(**arguments)

    sent = rec.calls[0]
    assert (sent["method"], sent["endpoint"]) == (method, endpoint)
    assert sent["params"] == params
    assert sent["json"] == body


@pytest.mark.parametrize("tool,arguments", sorted({(row[0], json.dumps(row[1])) for row in ONE_REQUEST}))
async def test_a_refusal_from_gephi_comes_back_as_gephi_wrote_it(rec, tool, arguments):
    refusal = {"success": False, "error": "No project open"}
    rec.responses = [dict(refusal)]

    out = json.loads(await getattr(gephi_mcp, tool)(**json.loads(arguments)))

    assert out == refusal
    assert len(rec.calls) == 1, "a refused request was followed by another"


@pytest.mark.parametrize("tool,arguments,answer", [
    ("gephi_list_workspaces", {},
     {"success": True, "workspaces": [{"index": 0, "id": 7, "name": "Alpha", "current": True}]}),
    ("gephi_query_edges", {},
     {"success": True, "total": 1, "edges": [{"source": "a", "target": "b", "weight": 2.0}]}),
    ("gephi_get_graph_type", {}, {"success": True, "type": "directed"}),
    ("gephi_compute_hits", {}, {"success": True, "message": "HITS computed"}),
    ("gephi_get_selection", {}, {"success": True, "selected_now": ["a"], "selected_count": 1}),
])
async def test_the_answer_from_gephi_is_handed_back_whole(rec, tool, arguments, answer):
    rec.responses = [json.loads(json.dumps(answer))]

    assert json.loads(await getattr(gephi_mcp, tool)(**arguments)) == answer


async def test_average_path_length_is_given_the_long_timeout(rec):
    """All-pairs shortest paths outlast the ordinary request timeout on a large graph; cut off at
    that, the tool would report a timeout for a statistic Gephi goes on to finish."""
    await gephi_mcp.gephi_compute_avg_path_length()

    assert rec.calls[0]["timeout"] == gephi_mcp.SLOW_REQUEST_TIMEOUT
    assert gephi_mcp.SLOW_REQUEST_TIMEOUT > gephi_mcp.REQUEST_TIMEOUT


@pytest.mark.parametrize("tool,metric", [
    ("gephi_compute_clustering_coefficient", "clustering_coefficient"),
    ("gephi_compute_avg_path_length", "avg_path_length"),
])
async def test_a_statistic_that_ran_is_in_the_session_receipt(rec, tool, metric):
    await getattr(gephi_mcp, tool)()

    ran = [e for e in gephi_mcp.LEDGER.entries if e.get("operation") == "statistic"]
    assert [e.get("metric") for e in ran] == [metric]


@pytest.mark.parametrize("tool", ["gephi_compute_clustering_coefficient",
                                  "gephi_compute_avg_path_length"])
async def test_a_statistic_gephi_refused_is_not_in_the_session_receipt(rec, tool):
    rec.responses = [{"success": False, "error": "No project open"}]

    await getattr(gephi_mcp, tool)()

    assert not [e for e in gephi_mcp.LEDGER.entries if e.get("operation") == "statistic"]


async def test_resetting_appearance_keeps_sizes_unless_a_size_is_given(rec):
    await gephi_mcp.gephi_reset_appearance()
    assert rec.calls[0]["json"] == {"r": 153, "g": 153, "b": 153}

    await gephi_mcp.gephi_reset_appearance(r=0, g=0, b=0, size=10)
    assert rec.calls[1]["json"] == {"r": 0, "g": 0, "b": 0, "size": 10}


async def test_a_refused_appearance_reset_leaves_the_recorded_colouring_in_place(rec):
    """The legend is drawn from what this session recorded. A reset Gephi refused changed nothing
    on the canvas, so the colouring it would have cleared still has to be in the legend."""
    await gephi_mcp.gephi_color_by_partition(column="team")
    assert gephi_mcp.LEDGER.colour_partition() == "team"

    rec.responses = [{"success": False, "error": "No project open"}]
    out = json.loads(await gephi_mcp.gephi_reset_appearance())

    assert out == {"success": False, "error": "No project open"}
    assert gephi_mcp.LEDGER.colour_partition() == "team"

    await gephi_mcp.gephi_reset_appearance()
    assert gephi_mcp.LEDGER.colour_partition() is None
