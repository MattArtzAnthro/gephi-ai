"""Cases in the against-chance measures that mutation testing changed without a test failing."""

from __future__ import annotations

import math
import random

import networkx as nx
import numpy as np
import pytest

import chance


def test_a_numeric_column_with_no_finite_number_in_it_is_refused_like_an_empty_one():
    g = nx.path_graph(["a", "b", "c"])
    values = {"a": math.nan, "b": "inf", "c": "-inf"}
    with pytest.raises(chance.ChanceError) as refused:
        chance.mixing(g, values, numeric=True, permutations=100, seed=1)
    assert str(refused.value) == ("No node has a value in the column. Check the column name with "
                                  "gephi_get_columns.")


def test_a_chance_value_within_rounding_of_a_large_observed_value_counts_as_reaching_it():
    # Rounding error grows with the size of the number: a millionth of a millionth of it.
    samples = np.array([1e6 - 1e-7, 0.0, 0.0])
    assert chance.entry(1e6, samples, two_sided=False)["share"] == 2 / 4


def test_a_chance_value_short_of_a_small_observed_value_by_more_than_rounding_does_not_count():
    assert chance.entry(1.0, np.array([1.0 - 1.5e-12, 0.0, 0.0]), two_sided=False)["share"] == 1 / 4
    assert chance.entry(1.0, np.array([1.0 - 0.5e-12, 0.0, 0.0]), two_sided=False)["share"] == 2 / 4


def test_the_chain_reports_every_swap_it_made_and_no_other():
    ring = nx.cycle_graph(30)
    one_by_one, at_once = chance._Chain(ring), chance._Chain(ring)
    rng = random.Random(7)
    singly = sum(one_by_one.attempt(1, rng) for _ in range(200))
    assert at_once.attempt(200, random.Random(7)) == singly
    assert 1 < singly < 200, "some attempts are refused, and more than one is made"
    assert sorted(map(sorted, at_once.ties)) == sorted(map(sorted, one_by_one.ties))
