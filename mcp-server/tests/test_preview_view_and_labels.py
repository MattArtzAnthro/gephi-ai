"""Preview settings, the in-chat view, cluster captions and the filter dry run: the paths where
Gephi answers something other than a plain yes.

Gephi ignores a preview property whose name it does not know and still answers success, so the
tool compares how many it set with how many were sent. The view and the caption tools read the
graph through a GEXF export; when that fails or holds nothing to caption, nothing is written.
"""

import json

import pytest
from test_viewer import GEXF, QA_GEXF

import gephi_mcp


class Host:
    """Gephi at its HTTP boundary: serves `document` as the GEXF export, answers the rest from
    `answers` by endpoint, and records every call."""

    def __init__(self, document=None, answers=None, export=None):
        self.document = document
        self.answers = answers or {}
        self.export = export or {"success": True}
        self.calls = []

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        self.calls.append({"method": method, "endpoint": endpoint, "json": json_data})
        if endpoint == "/export/gexf":
            if self.export.get("success") and self.document is not None:
                with open(json_data["file"], "w", encoding="utf-8") as handle:
                    handle.write(self.document)
            return dict(self.export)
        return dict(self.answers.get(endpoint, {"success": True}))

    def sent_to(self, endpoint):
        return [c["json"] for c in self.calls if c["endpoint"] == endpoint]


def host(monkeypatch, *args, **kwargs):
    fake = Host(*args, **kwargs)
    monkeypatch.setattr(gephi_mcp.gephi, "request", fake)
    gephi_mcp.LEDGER.reset()
    return fake


# ── gephi_set_preview_settings ───────────────────────────────────────────

SETTINGS = {"background.color": "#ffffff", "node.label.show": True, "edge.thicknes": 2}


async def test_preview_settings_go_to_gephi_as_the_map_itself(monkeypatch):
    fake = host(monkeypatch, answers={"/preview/settings": {"success": True, "properties_set": 3}})

    out = json.loads(await gephi_mcp.gephi_set_preview_settings(settings=SETTINGS))

    assert fake.calls == [{"method": "POST", "endpoint": "/preview/settings", "json": SETTINGS}]
    assert out == {"success": True, "properties_set": 3}


async def test_a_property_name_gephi_did_not_know_is_warned_about_with_the_counts(monkeypatch):
    host(monkeypatch, answers={"/preview/settings": {"success": True, "properties_set": 2}})

    out = json.loads(await gephi_mcp.gephi_set_preview_settings(settings=SETTINGS))

    assert out["success"] is True
    assert "only 2 of 3 properties matched" in out["warning"]
    assert "gephi_get_preview_settings" in out["warning"]


async def test_an_answer_without_a_count_carries_no_warning(monkeypatch):
    host(monkeypatch, answers={"/preview/settings": {"success": True}})

    out = json.loads(await gephi_mcp.gephi_set_preview_settings(settings=SETTINGS))

    assert out == {"success": True}


async def test_a_refused_preview_change_is_passed_on_without_a_name_warning(monkeypatch):
    refusal = {"success": False, "error": "No project open", "properties_set": 0}
    host(monkeypatch, answers={"/preview/settings": refusal})

    out = json.loads(await gephi_mcp.gephi_set_preview_settings(settings=SETTINGS))

    assert out == refusal


# ── gephi_apply_filter, dry run ──────────────────────────────────────────

async def test_a_dry_run_of_a_filter_with_no_properties_sends_no_params(monkeypatch):
    """`params: null` is not an empty map to the plugin's JSON reader; a filter with nothing to
    set is sent with the key left out."""
    fake = host(monkeypatch, answers={"/filter/combine": {"success": True, "nodes_kept": 4,
                                                           "nodes_removed": 2}})

    out = json.loads(await gephi_mcp.gephi_apply_filter(name="Giant Component", dry_run=True))

    assert fake.calls == [{"method": "POST", "endpoint": "/filter/combine",
                           "json": {"filters": [{"name": "Giant Component"}], "dry_run": True}}]
    assert (out["nodes_kept"], out["nodes_removed"]) == (4, 2)


async def test_a_dry_run_carries_the_properties_given(monkeypatch):
    fake = host(monkeypatch)

    await gephi_mcp.gephi_apply_filter(name="Degree Range", params={"range": [2, 10]},
                                       dry_run=True)

    assert fake.sent_to("/filter/combine") == [
        {"filters": [{"name": "Degree Range", "params": {"range": [2, 10]}}], "dry_run": True}]
    assert fake.sent_to("/filter/apply") == [], "a dry run applied the filter"


# ── gephi_view_graph ─────────────────────────────────────────────────────

async def test_a_trimmed_view_says_how_many_of_how_many_nodes_it_shows(monkeypatch):
    host(monkeypatch, GEXF, answers={"/preview/settings": {"success": False}})

    result = await gephi_mcp.gephi_view_graph(max_nodes=2)

    text = result.content[0].text
    assert "the 2 highest-degree of 3 nodes" in text
    assert "Raise max_nodes" in text
    assert len(result.structured_content["nodes"]) == 2
    assert result.structured_content["truncated"] is True


async def test_a_whole_view_does_not_claim_to_be_trimmed(monkeypatch):
    host(monkeypatch, GEXF, answers={"/preview/settings": {"success": False}})

    result = await gephi_mcp.gephi_view_graph()

    assert "3 nodes and 2 edges" in result.content[0].text
    assert "highest-degree" not in result.content[0].text


async def test_preview_settings_that_hold_no_edge_values_are_not_passed_to_the_view(monkeypatch):
    """An answer without the edge settings is not a preview read: handing the view defaults
    dressed as Gephi's values would draw a map Gephi's own export does not."""
    host(monkeypatch, GEXF, answers={"/preview/settings": {"success": True, "settings": {}}})

    result = await gephi_mcp.gephi_view_graph()

    assert result.is_error is False
    assert "preview" not in result.structured_content


async def test_preview_settings_given_flat_are_read_too(monkeypatch):
    host(monkeypatch, GEXF, answers={"/preview/settings": {
        "success": True, "edge.opacity": 50.0, "edge.curved": True, "node.label.show": True}})

    result = await gephi_mcp.gephi_view_graph()

    preview = result.structured_content["preview"]
    assert preview["edge_opacity"] == 0.5
    assert preview["edge_curved"] is True and preview["label_show"] is True


# ── gephi_label_clusters ─────────────────────────────────────────────────

async def test_captions_are_not_written_when_the_graph_cannot_be_read(monkeypatch):
    refusal = {"success": False, "error": "No project open"}
    fake = host(monkeypatch, export=refusal)

    out = json.loads(await gephi_mcp.gephi_label_clusters(partition_column="team"))

    assert out == refusal
    assert [c["endpoint"] for c in fake.calls] == ["/export/gexf"]


async def test_captions_for_a_column_no_node_carries_are_refused_and_no_label_is_blanked(
        monkeypatch):
    fake = host(monkeypatch, QA_GEXF)

    out = json.loads(await gephi_mcp.gephi_label_clusters(partition_column="department"))

    assert out == {"success": False, "error": "no nodes carry the attribute 'department'"}
    assert fake.sent_to("/graph/nodes/attributes") == [], "labels were blanked with no captions"
    assert fake.sent_to("/preview/settings") == []


async def test_restoring_labels_when_none_were_saved_writes_no_labels_and_hides_them(monkeypatch):
    fake = host(monkeypatch, QA_GEXF)

    out = json.loads(await gephi_mcp.gephi_label_clusters(partition_column="team", restore=True))

    assert out == {"success": True, "restored": 0}
    assert fake.sent_to("/graph/nodes/attributes") == []
    assert fake.sent_to("/preview/settings") == [{"node.label.show": False}]


@pytest.mark.parametrize("scale,font", [(1.0, 12), (40.0, 22)])
async def test_caption_size_follows_the_layout_extent_and_the_scale_asked_for(monkeypatch, scale,
                                                                              font):
    """The fixture spans 110 units: 110 / 200 * scale, never below 12."""
    fake = host(monkeypatch, QA_GEXF)

    out = json.loads(await gephi_mcp.gephi_label_clusters(partition_column="team",
                                                          caption_scale=scale))

    assert out["caption_font"] == font
    assert fake.sent_to("/preview/settings")[0]["node.label.font"] == f"Arial {font} Bold"
