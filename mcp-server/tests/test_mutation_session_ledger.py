"""Pins on session_ledger behaviour that mutation testing showed nothing else checked."""

import logging

from session_ledger import Ledger


def test_colour_partition_is_the_column_of_the_latest_node_colouring_when_categorical():
    """The latest node-colour operation decides: a partition gives its column, a ranking gives None."""
    ledger = Ledger()
    assert ledger.colour_partition() is None
    ledger.record("color_by_partition", column="modularity_class")
    assert ledger.colour_partition() == "modularity_class"
    ledger.record("color_by_ranking", column="Degree")
    assert ledger.colour_partition() is None
    ledger.record("color_by_partition", column="region")
    assert ledger.colour_partition() == "region"


def test_colour_partition_ignores_other_operations_after_the_colouring():
    """Layout, size and edge operations after the colouring do not hide it."""
    ledger = Ledger()
    ledger.record("color_by_partition", column="group")
    ledger.record("size_by_ranking", column="Degree")
    ledger.record("color_edges_by_partition", column="other")
    ledger.record("run_layout", name="x")
    assert ledger.colour_partition() == "group"


def test_legend_item_carries_every_detail_of_its_mapping():
    """A mapping's groups, palette, size range and cap are all reported for the legend."""
    ledger = Ledger()
    ledger.record("size_by_ranking", column="Degree", min_size=5, max_size=40, cap=0)
    ledger.record("color_by_partition", column="grp", groups=3, palette="Set2")
    assert ledger.legend_items() == [
        {"channel": "node size", "column": "Degree", "range": [5, 40], "cap": 0},
        {"channel": "node colour", "column": "grp", "groups": 3, "palette": "Set2"},
    ]


def test_legend_range_appears_when_only_one_bound_is_given():
    """A size range with just a minimum or just a maximum is still reported, the other side None."""
    ledger = Ledger()
    ledger.record("size_by_ranking", column="Degree", min_size=5)
    assert ledger.legend_items()[0]["range"] == [5, None]
    other = Ledger()
    other.record("size_by_ranking", column="Degree", max_size=9)
    assert other.legend_items()[0]["range"] == [None, 9]


def test_legend_omits_details_that_were_not_given():
    """Without groups, palette, range or cap the item is just channel and column."""
    ledger = Ledger()
    ledger.record("color_by_ranking", column="Degree")
    assert ledger.legend_items() == [{"channel": "node colour", "column": "Degree"}]


def test_legend_items_uses_the_entries_it_is_given_and_skips_non_legend_ones():
    """Explicit entries replace the live ones, and a non-legend entry does not end the scan."""
    ledger = Ledger()
    ledger.record("color_by_partition", column="live")
    given = [{"operation": "run_layout"},
             {"operation": "color_by_partition", "column": "given"},
             {"operation": "statistic", "metric": "degree"},
             {"operation": "size_by_ranking", "column": "Degree"}]
    assert ledger.legend_items(given) == [
        {"channel": "node colour", "column": "given"},
        {"channel": "node size", "column": "Degree"},
    ]
    assert ledger.legend_items([]) == []


def test_summary_defaults_statistic_params_to_an_empty_dict_and_keeps_the_legend():
    """A statistic run without parameters reports {} and the summary names its legend."""
    ledger = Ledger()
    ledger.record("statistic", metric="degree")
    ledger.record("color_by_partition", column="grp")
    summary = ledger._summary(ledger.entries)
    assert summary["statistics"] == [{"metric": "degree", "params": {}}]
    assert summary["legend"] == [{"channel": "node colour", "column": "grp"}]
    assert ledger.receipt()["legend"] == summary["legend"]


def test_summary_builds_its_legend_from_the_entries_it_is_given():
    """A summary of other entries describes those entries, not the live ones."""
    ledger = Ledger()
    ledger.record("color_by_partition", column="live")
    other = [{"operation": "size_by_ranking", "column": "Degree"}]
    assert ledger._summary(other)["legend"] == [{"channel": "node size", "column": "Degree"}]


def test_a_failed_record_is_logged_with_the_operation_name(caplog):
    """When recording fails the warning names the operation and nothing is raised."""
    ledger = Ledger()
    ledger.entries = None  # appending now fails
    with caplog.at_level(logging.WARNING, logger="gephi_mcp.ledger"):
        ledger.record("run_layout", name="x")
    assert len(caplog.records) == 1
    assert "run_layout" in caplog.records[0].getMessage()


# ── A layout stopped before it finished ───────────────────────────────────

def test_a_stopped_layout_reports_its_iterations_as_requested_not_run():
    """The count recorded for a stopped run is what was asked for, so it moves to
    iterations_requested and the entry says the run was stopped."""
    ledger = Ledger()
    ledger.record("run_layout", algorithm="ForceAtlas 2", iterations=1000)

    ledger.mark_layout_stopped()

    assert ledger.receipt()["layout"] == {
        "algorithm": "ForceAtlas 2", "iterations_requested": 1000, "stopped_before_finishing": True}


def test_only_the_last_layout_is_marked_when_no_run_is_named():
    ledger = Ledger()
    ledger.record("run_layout", algorithm="first", iterations=10)
    ledger.record("statistic", metric="degree")
    ledger.record("run_layout", algorithm="second", iterations=20)
    ledger.record("size_by_ranking", column="Degree")

    ledger.mark_layout_stopped()

    layouts = [e for e in ledger.entries if e["operation"] == "run_layout"]
    assert layouts[0] == {"operation": "run_layout", "algorithm": "first", "iterations": 10}
    assert layouts[1] == {"operation": "run_layout", "algorithm": "second",
                          "iterations_requested": 20, "stopped_before_finishing": True}
    assert [e for e in ledger.entries if e["operation"] != "run_layout"] == [
        {"operation": "statistic", "metric": "degree"},
        {"operation": "size_by_ranking", "column": "Degree"}], "other entries are untouched"


def test_a_named_run_is_the_one_marked_even_when_a_later_run_looks_the_same():
    """Runs are told apart by which entry they are, not by what they hold."""
    ledger = Ledger()
    ledger.record("run_layout", algorithm="ForceAtlas 2", iterations=50)
    ledger.record("run_layout", algorithm="ForceAtlas 2", iterations=50)
    first, second = ledger.entries

    ledger.mark_layout_stopped(first)

    assert first == {"operation": "run_layout", "algorithm": "ForceAtlas 2",
                     "iterations_requested": 50, "stopped_before_finishing": True}
    assert second == {"operation": "run_layout", "algorithm": "ForceAtlas 2", "iterations": 50}


def test_a_run_from_an_earlier_graph_is_left_alone():
    """The graph changed since that run, so its entry is no longer in this record and the run
    now on record is not the one that was stopped."""
    ledger = Ledger()
    ledger.record("run_layout", algorithm="old", iterations=5)
    old = ledger.entries[0]
    ledger.start_new_graph("import")
    ledger.record("run_layout", algorithm="new", iterations=7)

    ledger.mark_layout_stopped(dict(old))
    ledger.mark_layout_stopped(old)

    assert ledger.entries == [{"operation": "run_layout", "algorithm": "new", "iterations": 7}]
    assert "stopped_before_finishing" not in old


def test_a_stopped_layout_with_no_iteration_count_is_still_marked():
    ledger = Ledger()
    ledger.record("run_layout", algorithm="Yifan Hu")

    ledger.mark_layout_stopped()

    assert ledger.entries == [{"operation": "run_layout", "algorithm": "Yifan Hu",
                               "stopped_before_finishing": True}]


def test_stopping_when_no_layout_ran_changes_nothing():
    ledger = Ledger()
    ledger.record("statistic", metric="degree", iterations=3)

    ledger.mark_layout_stopped()

    assert ledger.entries == [{"operation": "statistic", "metric": "degree", "iterations": 3}]


# ── Edge width range, earlier sections, and what the log says ─────────────

def test_an_edge_width_mapping_with_one_bound_still_reports_its_range():
    """Either bound alone is a range worth keying; the missing one is None."""
    ledger = Ledger()
    ledger.record("edge_thickness_by_weight", column="weight", min_thickness=0.5)
    assert ledger.legend_items() == [
        {"channel": "edge width", "column": "weight", "range": [0.5, None]}]
    ledger.record("edge_thickness_by_weight", column="weight", max_thickness=6)
    assert ledger.legend_items() == [
        {"channel": "edge width", "column": "weight", "range": [None, 6]}]
    ledger.record("edge_thickness_by_weight", column="weight")
    assert ledger.legend_items() == [{"channel": "edge width", "column": "weight"}]


def test_every_section_past_the_limit_is_dropped_oldest_first_unless_it_shared_a_file():
    """However far over the limit the list is, one graph change brings it back: the oldest
    sections go, and a section that recorded an export stays."""
    import session_ledger

    ledger = Ledger()
    plain = [{"ended_by": f"p{i}", "exports": []} for i in range(session_ledger.EARLIER_KEPT + 4)]
    shared = {"ended_by": "shared", "exports": [{"operation": "web_map", "file": "/tmp/m.html"}]}
    ledger.earlier = [shared, *plain]
    ledger.record("statistic", metric="degree")

    ledger.start_new_graph("import")

    kept = [s["ended_by"] for s in ledger.earlier]
    assert len(kept) == session_ledger.EARLIER_KEPT
    assert kept[0] == "shared"
    assert kept[1:] == [f"p{i}" for i in range(6, session_ledger.EARLIER_KEPT + 4)] + ["import"]


def test_the_log_says_which_step_failed(caplog, monkeypatch):
    """A swallowed failure is only findable if the log names what was being done."""

    class Broken(list):
        def append(self, item):
            raise RuntimeError("boom")

    caplog.set_level(logging.WARNING)
    ledger = Ledger()
    ledger.entries = Broken()
    ledger.record("run_layout", algorithm="ForceAtlas 2")
    assert [r.getMessage() for r in caplog.records] == [
        "could not record run_layout in the session receipt"]

    caplog.clear()
    ledger = Ledger()
    ledger.record("run_layout", algorithm="ForceAtlas 2")
    monkeypatch.setattr(ledger, "_summary", lambda entries: 1 / 0)
    ledger.start_new_graph("import")
    assert [r.getMessage() for r in caplog.records] == [
        "could not keep the record of the previous graph"]
    assert all(r.exc_info for r in caplog.records)
