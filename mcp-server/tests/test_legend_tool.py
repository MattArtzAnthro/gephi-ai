"""The ledger wired into the styling tools, and the legend tool that draws on it.

The legend can only describe mappings that came through these tools. Styling done by hand in the
Gephi window is invisible here, so the tool refuses to draw a legend it cannot stand behind rather
than emitting a confident and wrong one, which would be worse than no legend at all.
"""

import json
import textwrap

import pytest

import gephi_mcp


class Recorder:
    def __init__(self):
        self.calls = []
        self.responses = []

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        self.calls.append({"method": method, "endpoint": endpoint, "json": json_data})
        if self.responses:
            return self.responses.pop(0)
        return {"success": True}

    def endpoints(self):
        return [c["endpoint"] for c in self.calls]


@pytest.fixture
def rec(monkeypatch, tmp_path):
    r = Recorder()
    monkeypatch.setattr(gephi_mcp.gephi, "request", r)
    gephi_mcp.LEDGER.reset()
    return r


def coloured_gexf(assignments):
    """A Gephi-shaped export where each node carries a partition value and a colour."""
    nodes = "\n".join(
        f'<node id="{n}" label="{n}"><attvalues><attvalue for="0" value="{group}"/></attvalues>'
        f'<viz:color r="{r}" g="{g}" b="{b}"/></node>'
        for n, (group, (r, g, b)) in assignments.items())
    return textwrap.dedent("""\
        <?xml version="1.0" encoding="UTF-8"?>
        <gexf xmlns="http://gexf.net/1.3" xmlns:viz="http://gexf.net/1.3/viz" version="1.3">
        <graph defaultedgetype="undirected">
        <attributes class="node"><attribute id="0" title="Modularity Class" type="integer"/></attributes>
        <nodes>%s</nodes><edges/></graph></gexf>
        """) % nodes


# ── The styling tools feed the ledger ──

async def test_colouring_by_a_partition_is_recorded(rec):
    await gephi_mcp.gephi_color_by_partition(column="Modularity Class")

    assert gephi_mcp.LEDGER.legend_items() == [
        {"channel": "node colour", "column": "Modularity Class"}]


async def test_sizing_by_a_ranking_records_its_range(rec):
    await gephi_mcp.gephi_size_by_ranking(column="Degree", min_size=8, max_size=44)

    item = gephi_mcp.LEDGER.legend_items()[0]
    assert item["channel"] == "node size"
    assert item["range"] == [8, 44]


async def test_sizing_by_a_ranking_records_the_values_gephi_ranked(rec):
    """The legend keys a size to the column's values, which only Gephi's reply knows."""
    rec.responses.append({"success": True, "min_value": 1.0, "max_value": 34.0})
    await gephi_mcp.gephi_size_by_ranking(column="Degree", min_size=8, max_size=44)

    assert gephi_mcp.LEDGER.legend_items()[0]["values"] == [1.0, 34.0]


async def test_a_layout_is_recorded_for_the_methods_note(rec):
    await gephi_mcp.gephi_run_layout(algorithm="ForceAtlas2", iterations=300)

    assert gephi_mcp.LEDGER.receipt()["layout"]["algorithm"] == "ForceAtlas2"


async def test_a_statistic_is_recorded_with_the_settings_it_ran_under(rec):
    rec.responses = [{"success": True, "modularity": 0.4}]

    await gephi_mcp.gephi_compute_modularity(resolution=1.5)

    assert gephi_mcp.LEDGER.receipt()["statistics"] == [
        {"metric": "modularity", "params": {"resolution": 1.5}}]


async def test_a_failed_styling_call_is_not_recorded(rec):
    """The ledger describes the map. A call Gephi refused changed nothing."""
    rec.responses = [{"success": False, "error": "no such column"}]

    await gephi_mcp.gephi_color_by_partition(column="Nonexistent")

    assert gephi_mcp.LEDGER.legend_items() == []


# The ledger reset lives inside the real client, so these are written as a pure predicate plus
# one test that drives the genuine client. Patching gephi.request away would test a seam that is
# never deployed.

@pytest.mark.parametrize("method,endpoint", [
    ("POST", "/graph/clear"),
    ("POST", "/workspace/new"),
    ("DELETE", "/workspace/delete"),
    ("POST", "/project/open"),
    ("POST", "/import/gexf"),
    ("POST", "/graph/generate"),
])
def test_these_calls_replace_the_graph_the_record_describes(method, endpoint):
    from stats_integrity import replaces_graph

    assert replaces_graph(method, endpoint) is True


@pytest.mark.parametrize("method,endpoint", [
    ("POST", "/graph/node/add"),
    ("POST", "/appearance/node/color"),
    ("POST", "/statistics/modularity"),
    ("POST", "/layout/run"),
    ("GET", "/graph/stats"),
])
def test_these_calls_leave_the_styling_record_meaningful(method, endpoint):
    """Adding a node does not invalidate a colour mapping. Only a different graph does."""
    from stats_integrity import replaces_graph

    assert replaces_graph(method, endpoint) is False


async def test_the_real_client_empties_the_ledger_when_the_graph_is_replaced(monkeypatch):
    class FakeResponse:
        def raise_for_status(self): pass
        def json(self): return {"success": True}

    class FakeAsyncClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def request(self, **kwargs): return FakeResponse()

    monkeypatch.setattr(gephi_mcp.httpx, "AsyncClient", FakeAsyncClient)
    gephi_mcp.LEDGER.reset()
    gephi_mcp.LEDGER.record("color_by_partition", column="Modularity Class")

    await gephi_mcp.gephi.request("POST", "/graph/node/add")
    assert gephi_mcp.LEDGER.legend_items(), "an ordinary edit must not discard the record"

    await gephi_mcp.gephi.request("POST", "/graph/clear")
    assert gephi_mcp.LEDGER.legend_items() == []


# ── The legend tool ──

async def test_the_legend_refuses_when_nothing_was_mapped_through_these_tools(rec, tmp_path):
    """Silence is the honest answer. A guessed legend is worse than none."""
    out = json.loads(await gephi_mcp.gephi_export_legend(file=str(tmp_path / "legend.svg")))

    assert out["success"] is False
    assert "by hand" in out["error"].lower()
    assert rec.endpoints() == [], "it must not touch the graph before refusing"


async def test_the_legend_takes_its_swatch_colours_from_the_live_graph(rec, tmp_path):
    """Gephi assigns the palette when none is given, so the colours must be read, not assumed."""
    await gephi_mcp.gephi_color_by_partition(column="Modularity Class")
    rec.responses = [{"success": True, "content": coloured_gexf({
        "a": ("1", (78, 121, 167)),
        "b": ("1", (78, 121, 167)),
        "c": ("2", (225, 87, 89)),
    })}]

    path = tmp_path / "legend.svg"
    out = json.loads(await gephi_mcp.gephi_export_legend(file=str(path)))

    svg = path.read_text()
    assert out["success"] is True
    assert "Modularity Class" in svg
    assert "#4e79a7" in svg and "#e15759" in svg, "swatches must match the graph's actual colours"


async def test_the_legend_names_every_group_it_found(rec, tmp_path):
    await gephi_mcp.gephi_color_by_partition(column="Modularity Class")
    rec.responses = [{"success": True, "content": coloured_gexf({
        "a": ("1", (78, 121, 167)),
        "c": ("2", (225, 87, 89)),
    })}]

    path = tmp_path / "legend.svg"
    await gephi_mcp.gephi_export_legend(file=str(path))

    svg = path.read_text()
    assert ">1<" in svg and ">2<" in svg


async def test_a_size_mapping_needs_no_graph_read(rec, tmp_path):
    """The range was given to the tool, so nothing has to be looked up to describe it."""
    await gephi_mcp.gephi_size_by_ranking(column="Degree", min_size=8, max_size=44)

    path = tmp_path / "legend.svg"
    out = json.loads(await gephi_mcp.gephi_export_legend(file=str(path)))

    assert out["success"] is True
    assert "/export/gexf" not in rec.endpoints()
    assert "Degree" in path.read_text()


# ── The receipt ──

async def test_the_receipt_reports_the_layout_and_statistics_that_produced_the_figure(rec):
    rec.responses = [{"success": True}, {"success": True, "modularity": 0.4}]
    await gephi_mcp.gephi_run_layout(algorithm="ForceAtlas2", iterations=300)
    await gephi_mcp.gephi_compute_modularity(resolution=1.5)

    out = json.loads(await gephi_mcp.gephi_session_receipt())

    assert out["layout"]["algorithm"] == "ForceAtlas2"
    assert out["statistics"][0]["metric"] == "modularity"
    assert out["versions"]["server"]


async def test_the_receipt_states_its_own_limits(rec):
    out = json.loads(await gephi_mcp.gephi_session_receipt())

    assert "by hand" in out["scope"].lower()


async def test_the_receipt_can_be_written_to_a_file(rec, tmp_path):
    await gephi_mcp.gephi_run_layout(algorithm="ForceAtlas2", iterations=300)
    path = tmp_path / "methods.json"

    await gephi_mcp.gephi_session_receipt(file=str(path))

    assert json.loads(path.read_text())["layout"]["algorithm"] == "ForceAtlas2"


async def test_a_colour_reset_keeps_sizes_unless_a_size_is_asked_for(rec):
    # Found live: gephi_reset_appearance always set every node to size 10, so a colour reset
    # silently undid a degree sizing and the next export lost it.
    await gephi_mcp.gephi_reset_appearance()
    await gephi_mcp.gephi_reset_appearance(size=7)

    assert "size" not in rec.calls[0]["json"]
    assert rec.calls[1]["json"]["size"] == 7


async def test_a_reset_drops_the_mappings_it_undid_from_the_legend(rec):
    await gephi_mcp.gephi_color_by_partition(column="Modularity Class")
    await gephi_mcp.gephi_size_by_ranking(column="Degree", min_size=8, max_size=44)

    rec.responses.append({"success": True, "message": "Colour reset for all nodes; sizes kept"})
    await gephi_mcp.gephi_reset_appearance()
    assert [i["channel"] for i in gephi_mcp.LEDGER.legend_items()] == ["node size"]
    await gephi_mcp.gephi_reset_appearance(size=10)
    assert gephi_mcp.LEDGER.legend_items() == []


async def test_a_reset_on_an_older_plugin_drops_the_size_mapping_too(rec):
    # Plugins up to 1.5.2 set every size to 10 even when no size is sent, so the legend must not
    # go on saying that size encodes a column.
    await gephi_mcp.gephi_size_by_ranking(column="Degree", min_size=8, max_size=44)

    rec.responses.append({"success": True, "message": "Appearance reset for all nodes"})
    await gephi_mcp.gephi_reset_appearance()

    assert gephi_mcp.LEDGER.legend_items() == []


# ── Ranking colour, edge colour and edge width reach the legend too ──

def edge_coloured_gexf(edges):
    """Nodes and edges each carry a column titled "type": the nodes a kind of person, the
    edges a kind of tie with its own colour. An edge legend must read the edges'."""
    return textwrap.dedent("""\
        <?xml version="1.0" encoding="UTF-8"?>
        <gexf xmlns="http://gexf.net/1.3" xmlns:viz="http://gexf.net/1.3/viz" version="1.3">
        <graph defaultedgetype="undirected">
        <attributes class="node"><attribute id="0" title="type" type="string"/></attributes>
        <attributes class="edge"><attribute id="e0" title="type" type="string"/></attributes>
        <nodes>
        <node id="a" label="a"><attvalues><attvalue for="0" value="person"/></attvalues><viz:color r="1" g="2" b="3"/></node>
        <node id="b" label="b"><attvalues><attvalue for="0" value="person"/></attvalues><viz:color r="1" g="2" b="3"/></node>
        <node id="c" label="c"><attvalues><attvalue for="0" value="person"/></attvalues><viz:color r="1" g="2" b="3"/></node>
        </nodes>
        <edges>%s</edges></graph></gexf>
        """) % "".join(
        f'<edge id="{i}" source="{s}" target="{t}"><attvalues><attvalue for="e0" value="{kind}"/>'
        f'</attvalues><viz:color r="{r}" g="{g}" b="{b}"/></edge>'
        for i, (s, t, kind, (r, g, b)) in enumerate(edges))


#: Gephi's export draws each edge in its own colour only with edge.color "original"; its default,
#: "mixed", blends the two end nodes' colours, so an edge colour key would describe nothing drawn.
DRAWN_AS_THEIR_OWN = {"success": True, "settings": {"edge.color": "original"}}
BLENDED = {"success": True, "settings": {"edge.color": "mixed"}}


async def test_colouring_by_a_ranking_records_its_gradient(rec):
    await gephi_mcp.gephi_color_by_ranking(column="Degree", r_min=255, g_min=255, b_min=200,
                                           r_max=255, g_max=0, b_max=0)

    assert gephi_mcp.LEDGER.legend_items() == [
        {"channel": "node colour", "column": "Degree", "palette": ["#ffffc8", "#ff0000"]}]


async def test_a_ranking_colour_legend_draws_its_gradient_without_reading_groups(rec, tmp_path):
    """A ranking has no groups: one swatch per value would be a legend of every number."""
    await gephi_mcp.gephi_color_by_ranking(column="Degree")

    path = tmp_path / "legend.svg"
    out = json.loads(await gephi_mcp.gephi_export_legend(file=str(path)))

    svg = path.read_text()
    assert out["success"] is True
    assert "linearGradient" in svg and "#ffffc8" in svg and "#ff0000" in svg
    assert "/export/gexf" not in rec.endpoints()


async def test_colouring_edges_by_a_partition_is_recorded(rec):
    await gephi_mcp.gephi_color_edges_by_partition(column="type")

    assert gephi_mcp.LEDGER.legend_items() == [{"channel": "edge colour", "column": "type"}]


async def test_the_edge_colour_legend_reads_its_swatches_from_the_edges(rec, tmp_path):
    await gephi_mcp.gephi_color_edges_by_partition(column="type")
    rec.responses = [DRAWN_AS_THEIR_OWN, {"success": True, "content": edge_coloured_gexf([
        ("a", "b", "kin", (78, 121, 167)),
        ("b", "c", "work", (225, 87, 89)),
        ("a", "c", "kin", (78, 121, 167)),
    ])}]

    path = tmp_path / "legend.svg"
    out = json.loads(await gephi_mcp.gephi_export_legend(file=str(path)))

    assert out["items"] == [{"channel": "edge colour", "column": "type",
                             "groups": {"kin": "#4e79a7", "work": "#e15759"}}]
    svg = path.read_text()
    assert ">kin<" in svg and ">work<" in svg and ">person<" not in svg


async def test_edge_thickness_is_recorded_as_edge_width_on_the_weights(rec):
    await gephi_mcp.gephi_edge_thickness_by_weight(min_thickness=1, max_thickness=6)

    assert gephi_mcp.LEDGER.legend_items() == [
        {"channel": "edge width", "column": "weight", "range": [1, 6]}]


async def test_an_edge_width_legend_draws_lines_and_needs_no_graph_read(rec, tmp_path):
    await gephi_mcp.gephi_edge_thickness_by_weight(min_thickness=1, max_thickness=6)

    path = tmp_path / "legend.svg"
    out = json.loads(await gephi_mcp.gephi_export_legend(file=str(path)))

    svg = path.read_text()
    assert out["success"] is True
    assert 'stroke-width="1"' in svg and 'stroke-width="6"' in svg and "<circle" not in svg
    assert "/export/gexf" not in rec.endpoints()


@pytest.mark.parametrize("call", [
    lambda: gephi_mcp.gephi_color_by_ranking(column="Degree"),
    lambda: gephi_mcp.gephi_color_edges_by_partition(column="type"),
    lambda: gephi_mcp.gephi_edge_thickness_by_weight(),
])
async def test_a_refused_mapping_is_not_recorded(rec, call):
    rec.responses = [{"success": False, "error": "no such column"}]

    await call()

    assert gephi_mcp.LEDGER.legend_items() == []


async def test_resetting_node_colour_forgets_a_ranking_colour(rec):
    await gephi_mcp.gephi_color_by_ranking(column="Degree")
    rec.responses = [{"success": True, "message": "Reset colours; sizes kept"}]

    await gephi_mcp.gephi_reset_appearance()

    assert gephi_mcp.LEDGER.legend_items() == []


async def test_colouring_edges_makes_the_export_draw_each_edge_in_its_own_colour(rec):
    rec.responses = [{"success": True}, BLENDED, {"success": True, "properties_set": 1}]

    out = json.loads(await gephi_mcp.gephi_color_edges_by_partition(column="type"))

    assert {"method": "POST", "endpoint": "/preview/settings",
            "json": {"edge.color": "original"}} in rec.calls
    assert "mixed" in out["preview_note"] and "original" in out["preview_note"]


async def test_colouring_edges_leaves_an_export_already_drawing_their_own_colour(rec):
    rec.responses = [{"success": True}, DRAWN_AS_THEIR_OWN]

    out = json.loads(await gephi_mcp.gephi_color_edges_by_partition(column="type"))

    assert [c["method"] for c in rec.calls if c["endpoint"] == "/preview/settings"] == ["GET"]
    assert "preview_note" not in out


async def test_a_refused_edge_colouring_touches_no_export_setting(rec):
    rec.responses = [{"success": False, "error": "no such column"}]

    await gephi_mcp.gephi_color_edges_by_partition(column="type")

    assert "/preview/settings" not in rec.endpoints()


async def test_the_legend_leaves_edge_colour_out_while_the_export_blends_it(rec, tmp_path):
    gephi_mcp.LEDGER.record("color_edges_by_partition", column="type")
    gephi_mcp.LEDGER.record("size_by_ranking", column="Degree", min_size=8, max_size=44)
    rec.responses = [BLENDED]

    path = tmp_path / "legend.svg"
    out = json.loads(await gephi_mcp.gephi_export_legend(file=str(path)))

    assert out["success"] is True
    assert [i["channel"] for i in out["items"]] == ["node size"]
    assert "edge.color" in out["left_out"] and "mixed" in out["left_out"]
    assert "/export/gexf" not in rec.endpoints()


async def test_the_legend_refuses_when_blended_edge_colour_is_all_it_has(rec, tmp_path):
    gephi_mcp.LEDGER.record("color_edges_by_partition", column="type")
    rec.responses = [BLENDED]

    path = tmp_path / "legend.svg"
    out = json.loads(await gephi_mcp.gephi_export_legend(file=str(path)))

    assert out["success"] is False and "edge.color" in out["error"]
    assert not path.exists()


async def test_the_legend_leaves_edge_colour_out_when_the_setting_cannot_be_read(rec, tmp_path):
    gephi_mcp.LEDGER.record("color_edges_by_partition", column="type")
    gephi_mcp.LEDGER.record("size_by_ranking", column="Degree", min_size=8, max_size=44)
    rec.responses = [{"success": False, "error": "no preview"}]

    out = json.loads(await gephi_mcp.gephi_export_legend(file=str(tmp_path / "legend.svg")))

    assert [i["channel"] for i in out["items"]] == ["node size"] and out["left_out"]


async def test_colouring_edges_says_so_when_the_export_setting_could_not_be_changed(rec):
    rec.responses = [{"success": True}, BLENDED, {"success": False, "error": "busy"}]

    out = json.loads(await gephi_mcp.gephi_color_edges_by_partition(column="type"))

    assert "failed" in out["preview_note"] and "gephi_set_preview_settings" in out["preview_note"]


async def test_overriding_edge_colour_after_colouring_edges_by_a_column_is_flagged(rec):
    """Grey edges are the usual export advice; after edges are coloured by a column, that
    setting hides the colours and the legend drops their key, so the reply says so."""
    gephi_mcp.LEDGER.record("color_edges_by_partition", column="type")
    rec.responses = [{"success": True, "properties_set": 1}]

    out = json.loads(await gephi_mcp.gephi_set_preview_settings(
        settings={"edge.color": "#D0D0D0"}))

    assert "type" in out["edge_colour_note"] and "original" in out["edge_colour_note"]


@pytest.mark.parametrize("settings, mapped", [
    ({"edge.color": "#D0D0D0"}, False),
    ({"edge.color": "original"}, True),
    ({"edge.opacity": 90}, True),
])
async def test_edge_colour_settings_that_hide_nothing_are_not_flagged(rec, settings, mapped):
    if mapped:
        gephi_mcp.LEDGER.record("color_edges_by_partition", column="type")
    rec.responses = [{"success": True, "properties_set": 1}]

    out = json.loads(await gephi_mcp.gephi_set_preview_settings(settings=settings))

    assert "edge_colour_note" not in out
