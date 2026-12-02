"""Three small promises: a column of non-values is refused, a column named twice is shared once,
and a probe that confirms what the register already says reports no change."""

from __future__ import annotations

import json
import math

import pytest
from test_chance import graph, mix
from test_probe_recording import register_fixture
from test_web_map import EDGES, NODES, gexf

import chance
import web_map
from gephi_mcp_viewer import parse_gexf
from probe_verdicts import apply_verdicts


def test_a_numeric_column_holding_only_nan_and_infinity_is_refused_as_having_no_value():
    values = {"a": math.nan, "b": "inf", "c": "-inf", "d": "NaN"}

    with pytest.raises(chance.ChanceError) as err:
        mix(graph(), values, numeric=True)

    assert str(err.value) == ("No node has a value in the column. Check the column name with "
                              "gephi_get_columns.")


def test_a_column_named_twice_is_shared_once():
    parsed = parse_gexf(gexf(NODES, EDGES), max_nodes=10**9)

    payload = web_map.select(parsed, columns=["group", "notes", "group"], anonymous=False)

    assert payload["columns"] == ["group", "notes"]


def test_a_probe_that_confirms_the_recorded_status_reports_no_change_but_dates_the_check(tmp_path):
    path = register_fixture(tmp_path, status="not_reproduced")

    changes = apply_verdicts(path, {"probe_x": "not_reproduced"}, today="2026-02-03")

    assert not any("c1" in line for line in changes)
    verification = json.loads(path.read_text())["caveats"][0]["verification"]
    assert verification["status"] == "not_reproduced" and verification["checked_on"] == "2026-02-03"
    different = apply_verdicts(path, {"probe_x": "reproduced"}, today="2026-02-04")
    assert any("c1: not_reproduced -> reproduced" in line for line in different)
