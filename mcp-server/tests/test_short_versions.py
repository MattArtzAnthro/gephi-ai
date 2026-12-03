"""Short version numbers in the update check: a missing part counts as 0."""

from __future__ import annotations

import pytest

import gephi_mcp


@pytest.mark.parametrize("installed,latest,behind", [
    ("1", "1.0.0", False),      # "1" is 1.0.0, not older than it
    ("1.2", "1.2.0", False),
    ("1", "1.0.1", True),
    ("2", "1.9.9", False),
    ("1.25.0", "1.25", False),
    ("1.24.9", "1.25", True),
])
def test_a_short_version_counts_its_missing_parts_as_zero(installed, latest, behind):
    assert gephi_mcp._is_behind(installed, latest) is behind
