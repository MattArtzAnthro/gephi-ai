"""Shuffled memberships that obey a rule about who could belong to what.

Spec: specs/against-chance (R7, R8)

The moves are modelled in formal/GephiModel/Walk.lean. What Lean does not prove, that they reach
every permitted table and favour none, is checked here on the code that ships, for every rule
with up to three forbidden places on a 3 by 3 table of up to four memberships.
"""

import copy
import json
import random
import re
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations, product
from pathlib import Path

import pytest
from test_chance_tools import Recorder, ledger, use  # noqa: F401

import chance
import gephi_mcp

LEAN = Path(__file__).resolve().parents[2] / "formal" / "GephiModel" / "Walk.lean"


def rule_of(forbidden, pairs):
    partners = sorted({p for _, p in pairs})
    return {n: [p for p in partners if (n, p) not in forbidden] for n, _ in pairs}


def cohorts(seed, a=20, b=20, events=14, size=3):
    """Two cohorts, each with its own events, attended at random: the rule is all there is."""
    rng = random.Random(seed)
    people = {"A": [f"a{i}" for i in range(a)], "B": [f"b{i}" for i in range(b)]}
    pairs = [(p, f"{c}-e{e}") for c in "AB" for e in range(events)
             for p in rng.sample(people[c], size)]
    values = {n: n[0].upper() for pair in pairs for n in pair}
    return pairs, values


# ─── R7.1: what the column says ───────────────────────────────────────────────

@pytest.mark.parametrize("node, partner, allowed", [
    ("House", "House", True), ("House", "Senate", False), (" House ", "House", True),
    ("House", None, True), (None, "House", True), ("", "House", True), (" | ", "House", True),
    ("Rules|Budget", "Budget", True), ("Rules|Budget", "Ways", False),
    ("Rules | Budget", "Ways|Budget", True), (2, "2", True), (0, 1, False),
])
def test_r7_1_a_shared_value_or_no_value_permits(node, partner, allowed):
    # n and p meet only in the rule: each is recorded with someone open to all, or its like.
    rule = chance.membership_rule({"n": node, "p": partner, "b": "only b", "c": "only b", "d": "d"},
                                  [("n", "x"), ("y", "p"), ("b", "c"), ("y", "d")])
    assert ("p" in rule["n"]) is allowed


# ─── R7.2 and R7.3: the moves ─────────────────────────────────────────────────

@pytest.mark.parametrize("seed", range(5))
def test_r7_1_r7_2_every_shuffle_obeys_the_rule_and_keeps_the_counts(seed):
    pairs, values = cohorts(seed)
    drawn = list(chance.shuffled_memberships(pairs, 10, seed,
                                             chance.membership_rule(values, pairs)))
    assert len(drawn) == 10 and any(set(d) != set(pairs) for d in drawn)
    for d in drawn:
        assert all(values[n] == values[p] for n, p in d)
        assert len(set(d)) == len(d)
        for side in (0, 1):
            assert Counter(m[side] for m in d) == Counter(m[side] for m in pairs)


def tables(rows, columns, forbidden):
    """Every permitted table, grouped by its counts on both sides."""
    cells = [c for c in product(range(rows), range(columns)) if c not in forbidden]
    groups = defaultdict(list)
    for size in range(2, len(cells) + 1):
        for table in combinations(cells, size):
            groups[tuple(sorted(Counter(r for r, _ in table).items())),
                   tuple(sorted(Counter(c for _, c in table).items()))].append(frozenset(table))
    return [g for g in groups.values() if len(g) > 1]


def state(walk):
    """What a walk's table and loose end come to, whichever place each member holds."""
    if walk.loose == "":
        return frozenset(walk.present), None, None
    return frozenset(walk.present), walk.loose, walk.partners[walk.gap]


def steps(walk):
    """Every next state of the shipped walk, with its exact probability."""
    out = defaultdict(Fraction)
    if walk.loose == "":
        for i in range(len(walk.nodes)):
            after = copy.deepcopy(walk)
            after.take_out(i)
            out[state(after)] += Fraction(1, len(walk.nodes))
            standing[state(after)] = after
        return out
    open_to = walk.allowed[walk.loose]
    for partner in open_to:
        for i in walk.places[partner]:
            after = copy.deepcopy(walk)
            if after.settle(partner, i):
                after.loose = ""
            out[state(after)] += Fraction(1, len(open_to) * len(walk.places[partner]))
            standing[state(after)] = after
    return out


#: A walk standing in each state met, to go on from.
standing = {}


def explore(table, forbidden):
    """{state: {next state: probability}} for everything the walk reaches from this table."""
    pairs = sorted(table)
    allowed = rule_of(forbidden, pairs)
    start = chance._PermittedWalk(pairs, allowed)
    standing.clear()
    standing[state(start)] = start
    graph, todo = {}, [state(start)]
    while todo:
        here = todo.pop()
        if here not in graph:
            graph[here] = steps(standing[here])
            todo.extend(graph[here])
    return graph, allowed


#: Each node barred from its own event: the plainest rule that two-way trades cannot get round.
OWN = frozenset((i, i) for i in range(3))
SMALL = [frozenset(f) for n in range(4) for f in combinations(product(range(3), range(3)), n)]


def test_r7_3_every_permitted_small_table_is_reached_and_none_is_favoured():
    """The weights in _PermittedWalk's docstring balance every step exactly, and every finished
    table with the same counts has the same weight, so each is equally likely."""
    seen = 0
    for forbidden in SMALL:
        # One shape for each number of memberships keeps this to a few seconds; the reach of
        # every shape is the next test.
        sizes = {}
        for group in tables(3, 3, forbidden):
            sizes.setdefault(len(group[0]), group)
        for size, group in sizes.items():
            if size > 3:
                continue
            graph, allowed = explore(group[0], forbidden)
            assert {t for t, loose, _ in graph if loose is None} == set(group)

            def weight(s, allowed=allowed, size=size):
                return size if s[1] is None else len(allowed[s[1]])

            for here, onward in graph.items():
                assert sum(onward.values()) == 1
                for there, chance_of in onward.items():
                    assert weight(here) * chance_of == weight(there) * graph[there][here]
            seen += 1
    assert seen > 200


def test_r7_3_every_shape_of_small_table_is_fully_drawn():
    groups = 0
    for forbidden in SMALL:
        for group in tables(3, 3, forbidden):
            if len(group[0]) > 4:
                continue
            pairs, rng = sorted(group[0]), random.Random(1)
            chain = chance._PermittedWalk(pairs, rule_of(forbidden, pairs))
            missing = set(group)
            for _ in range(3000):
                missing.discard(frozenset(chain.ties()))
                if not missing:
                    break
                chain.walk(rng)
                assert set(chain.ties()) == chain.present and set(chain.ties()) in group
            assert not missing
            groups += 1
    assert len(SMALL) == 130 and groups > 1000


def test_r7_3_a_ring_that_only_a_long_trade_turns_is_turned():
    ring = {(i, j) for i in range(4) for j in range(4) if j not in (i, (i + 1) % 4)}
    here = frozenset((i, i) for i in range(4))
    there = frozenset((i, (i + 1) % 4) for i in range(4))
    drawn = Counter(frozenset(d) for d in chance.shuffled_memberships(
        sorted(here), 2000, 3, rule_of(ring, sorted(here))))
    assert set(drawn) == {here, there} and abs(drawn[here] - 1000) < 120


def shifts(sites, crew=3):
    """A roster: each crew may work its own site or the next, and all are at their own. Beside it,
    an unrelated block that moves freely."""
    values, pairs = {}, []
    for i in range(sites):
        values[f"s{i}"], values[f"t{i}"] = f"s{i}", f"t{i}"
        for j in range(crew):
            values[f"p{i}{j}"] = f"s{i}|s{(i + 1) % sites}|t{i}"
            pairs += [(f"p{i}{j}", f"s{i}"), (f"p{i}{j}", f"t{i}")]
    block = [("q0", "z0"), ("q1", "z0"), ("q2", "z1"), ("q3", "z1"), ("q4", "z2"), ("q5", "z2"),
             ("q0", "z3"), ("q2", "z3")]
    values.update({n: "Z" for pair in block for n in pair})
    return pairs + block, values


@pytest.mark.parametrize("sites", [4, 6, 10])
@pytest.mark.parametrize("seed", range(3))
def test_r7_4_a_pattern_the_rule_does_not_explain_is_not_put_down_to_it(sites, seed):
    """Everyone at their own site is one arrangement of very many. Shuffles that stay near the
    recorded table would call it ordinary."""
    pairs, values = shifts(sites)
    result = chance.shared_structure(sorted({p for p, _ in pairs}), pairs, rewirings=100,
                                     seed=seed, allowed=chance.membership_rule(values, pairs))
    assert result["chance"]["clustering"]["share"] <= 0.05
    assert "accounts for" not in chance.sentence(result)


def test_a_walk_cut_short_leaves_the_table_as_it_was():
    pairs, values = shifts(4)
    chain = chance._PermittedWalk(pairs, chance.membership_rule(values, pairs))
    chain.limit, rng = 3, random.Random(1)
    finished = 0
    for _ in range(300):
        before = chain.ties()
        moved = chain.walk(rng)
        finished += moved
        assert set(chain.ties()) == chain.present and len(chain.present) == len(pairs)
        assert moved == (set(chain.ties()) != set(before))
    assert 0 < finished < 300


def test_r7_3_the_shuffles_land_on_each_table_equally_often():
    group = max((g for g in tables(3, 3, OWN)), key=len)
    drawn = Counter(frozenset(d) for d in chance.shuffled_memberships(
        sorted(group[0]), 6000, 5, rule_of(OWN, sorted(group[0]))))
    assert set(drawn) == set(group)
    share = 6000 / len(group)
    assert all(abs(n - share) < 0.12 * share for n in drawn.values())


def test_the_walk_is_the_one_the_lean_model_proves_about():
    cases = re.findall(r"^example : walk (\[.*?\]) (\(.*?\)) (\[.*?\]) = (\[.*?\]) := by decide$",
                       LEAN.read_text(encoding="utf-8"), re.M)
    assert len(cases) >= 3
    for case in cases:
        table, out, moves, expected = (json.loads(c.replace("(", "[").replace(")", "]"))
                                       for c in case)
        pairs = [tuple(m) for m in table]
        everywhere = rule_of(set(), pairs)
        chain = chance._PermittedWalk(pairs, everywhere)
        chain.take_out(pairs.index(tuple(out)))
        for partner, member in moves:
            place = next((i for i in chain.places[partner] if chain.nodes[i] == member), None)
            chain.settle(partner, place)
        assert set(chain.ties()) == {tuple(m) for m in expected}


# ─── R7.4: with the rule and without it ───────────────────────────────────────

@pytest.mark.parametrize("seed", range(4))
def test_r7_4_a_split_the_rule_makes_is_put_down_to_the_rule(seed):
    pairs, values = cohorts(seed)
    result = chance.shared_structure(sorted({p for p, _ in pairs}), pairs, rewirings=60, seed=seed,
                                     allowed=chance.membership_rule(values, pairs))
    assert result["without_rule"]["modularity"]["share"] <= 0.05
    assert result["chance"]["modularity"]["share"] > 0.05
    said = chance.sentence(result)
    assert "the rule accounts for" in said and "within what shuffled memberships" in said


def result_with(share, without):
    def one(s):
        return {"observed": 0.5, "mean": 0.4, "low": 0.3, "high": 0.5, "share": s, "compared": 99}
    return {"memberships": 9, "rewirings": 99, "observed": {"clustering": 0.5},
            "chance": {"clustering": one(share)}, "without_rule": {"clustering": one(without)}}


def test_r7_4_a_pattern_the_rule_had_hidden_is_named():
    said = chance.sentence(result_with(0.01, 0.9))
    assert "hid" in said and "accounts for" not in said


@pytest.mark.parametrize("share, without", [(0.01, 0.01), (0.5, 0.5), (0.05, 0.05)])
def test_r7_4_a_rule_that_changes_nothing_is_said_to_change_nothing(share, without):
    said = chance.sentence(result_with(share, without))
    assert "accounts for" not in said and "hid" not in said
    assert "same without the rule" in said


def test_without_a_rule_nothing_changes():
    pairs, _ = cohorts(1)
    kept = sorted({p for p, _ in pairs})
    result = chance.shared_structure(kept, pairs, rewirings=20, seed=1)
    assert "without_rule" not in result
    assert "rule" not in chance.sentence(result)
    result["chance"]["clustering"]["share"] = result["chance"]["modularity"]["share"] = 0.5
    assert "rule" not in chance.sentence(result)


@pytest.mark.parametrize("share, without, word", [
    (0.12, 0.05, "accounts for"), (0.05, 0.12, "hid"), (0.06, 0.05, "too close"),
    (0.05, 0.06, "too close"), (0.11, 0.05, "too close")])
def test_r7_4_a_difference_the_shuffles_cannot_settle_is_not_a_reading(share, without, word):
    assert word in chance.sentence(result_with(share, without))


def test_r7_4_the_comparison_without_the_rule_is_the_one_a_run_without_it_makes():
    pairs, values = cohorts(3)
    kept = sorted({p for p, _ in pairs})
    plain = chance.shared_structure(kept, pairs, rewirings=20, seed=9)
    ruled = chance.shared_structure(kept, pairs, rewirings=20, seed=9,
                                    allowed=chance.membership_rule(values, pairs))
    assert ruled["without_rule"] == plain["chance"] != ruled["chance"]
    assert plain["swaps"] == {"burn_in": 840, "between": 84}
    assert ruled["swaps"] == {"burn_in": 200, "between": 20}


def test_a_large_table_gets_more_walks_the_fewer_partners_each_node_has():
    pairs = [(f"n{i}", f"p{i % 40}") for i in range(4000)]
    assert chance._rule_walks(pairs, {n: ["a"] * 8 for n, _ in pairs}
                              ) == {"burn_in": 10_000, "between": 1000}


def test_a_value_below_chance_is_never_called_above_it():
    """Clustering and modularity count shuffles at least as high, so the lowest scores 1."""
    pairs, values = cohorts(4)
    kept, rule = sorted({p for p, _ in pairs}), chance.membership_rule(values, pairs)
    seen = []

    def entry(observed, values, two_sided):
        seen.append(two_sided)
        return real(observed, values, two_sided=two_sided)

    real, chance.entry = chance.entry, entry
    try:
        chance.shared_structure(kept, pairs, rewirings=20, seed=1, allowed=rule)
    finally:
        chance.entry = real
    assert seen == [False] * 4


# ─── R7.5: refusals ───────────────────────────────────────────────────────────

def test_r7_5_a_recorded_membership_that_breaks_the_rule_is_refused():
    pairs, values = cohorts(1)
    with pytest.raises(chance.ChanceError, match=r"1 recorded membership.*a0.*B-e0"):
        chance.membership_rule(values, [*pairs, ("a0", "B-e0")])


@pytest.mark.parametrize("broken, shown, more", [(3, 3, False), (4, 3, True)])
def test_r7_5_the_refusal_names_at_most_three_broken_memberships(broken, shown, more):
    pairs = [(f"a{i}", "e") for i in range(broken)]
    with pytest.raises(chance.ChanceError) as refused:
        chance.membership_rule({**{n: "x" for n, _ in pairs}, "e": "y"}, pairs)
    assert f"{broken} recorded" in str(refused.value)
    assert str(refused.value).count(" in e") == shown and ("; ..." in str(refused.value)) is more


@pytest.mark.parametrize("values", [{}, {"a": "x"}, {"a": "x", "e": "x"}])
def test_r7_5_a_rule_that_forbids_nothing_is_refused(values):
    with pytest.raises(chance.ChanceError, match="forbids nothing"):
        chance.membership_rule(values, [("a", "e"), ("b", "f")])


def test_r7_3_two_memberships_are_enough_to_trade():
    pairs = [("a", "e"), ("b", "f")]
    drawn = {frozenset(d) for d in chance.shuffled_memberships(pairs, 40, 1, rule_of(set(), pairs))}
    assert drawn == {frozenset(pairs), frozenset([("a", "f"), ("b", "e")])}


def test_r7_5_a_single_membership_has_nothing_to_trade_with():
    with pytest.raises(chance.ChanceError, match="no permitted rearrangement"):
        list(chance.shuffled_memberships([("a", "e")], 20, 1, {"a": ["e"]}))


def test_r7_5_a_rule_that_leaves_no_other_table_is_refused():
    pairs = [("a", "e"), ("b", "f")]
    values = {"a": 1, "e": 1, "b": 2, "f": 2}
    with pytest.raises(chance.ChanceError, match="no permitted rearrangement"):
        list(chance.shuffled_memberships(pairs, 20, 1, chance.membership_rule(values, pairs)))


# ─── R7.8 to R7.10: time ─────────────────────────────────────────────────────

#: node, partner, and whether the partner is allowed when it must be no later, no earlier, overlap
TIMES = [
    (2001, 2000, (True, False, False)), (2000, 2001, (False, True, False)),
    (2001, 2001, (True, True, True)), ("2001", 2001.0, (True, True, True)),
    ("2001", "2001-12-31", (True, True, True)), ("2001-05", "2001-06", (False, True, False)),
    ("2001-05-02", "2001-05-01", (True, False, False)), ("2001-05-02 09:30", "2001-05-02", (True,) * 3),
    ("1990/2005", 1998, (True, True, True)), ("1990/2005", 2006, (False, True, False)),
    ("1990/2005", 1989, (True, False, False)), ("1990/", 2050, (True, True, True)),
    ("/1990", 1991, (False, True, False)), ("1990/1995", "1995/2000", (True, True, True)),
    ("2001", "2001-01-01", (True, True, True)), ("2001-05", "2001-05-01", (True, True, True)),
    (-500, -400, (False, True, False)), (None, 1990, (True,) * 3), (1990, " ", (True,) * 3),
]


@pytest.mark.parametrize("order, column", [("not_later", 0), ("not_earlier", 1), ("overlap", 2)])
@pytest.mark.parametrize("node, partner, allowed", TIMES)
def test_r7_8_times_fit_as_the_rule_says(node, partner, allowed, order, column):
    # b and c are far apart in time, so the rule always forbids something.
    pairs = [("n", "x"), ("y", "p"), ("b", "q"), ("c", "r")]
    times = {"n": node, "p": partner, "b": 1, "q": 1, "c": 9000, "r": 9000}
    rule = chance.membership_rule({}, pairs, times=times, order=order)
    assert ("p" in rule["n"]) is allowed[column]


@pytest.mark.parametrize("bad", ["spring", "1990-2005", "2001-13", "2001-02-32", 2001.5, "2005/1990",
                                 "1990/1995/2000", "/", True])
def test_r7_9_a_time_that_cannot_be_read_is_refused_by_name(bad):
    with pytest.raises(chance.ChanceError) as refused:
        chance.membership_rule({}, [("n", "p"), ("m", "q")], times={"n": bad}, order="not_later")
    assert str(bad) in str(refused.value) and " n " in f" {refused.value} "
    assert "1990/2005" in str(refused.value)


def test_r7_10_both_rules_must_permit():
    pairs = [("n", "x"), ("a", "p"), ("b", "q"), ("c", "r")]
    values = {"n": "A", "p": "A", "q": "A", "r": "B", "a": "A", "b": "A", "c": "B"}
    times = {"n": 2000, "p": 1999, "q": 2001, "r": 1999, "a": 2005, "b": 2005, "c": 2005}
    rule = chance.membership_rule(values, pairs, times=times, order="not_later")
    assert set(rule["n"]) == {"x", "p"}


def test_a_rule_too_large_to_list_is_refused(monkeypatch):
    monkeypatch.setattr(chance, "RULE_MAX_PLACES", 5)
    pairs = [("a", "p"), ("b", "q"), ("b", "r")]
    times = {"a": 1, "p": 1, "b": 2, "q": 2, "r": 2}
    with pytest.raises(chance.ChanceError, match="distinct"):
        chance.membership_rule({}, pairs, times=times, order="overlap")
    monkeypatch.setattr(chance, "RULE_MAX_PLACES", 6)
    assert chance.membership_rule({}, pairs, times=times, order="overlap")


def eras(seed):
    """People and events of two periods, attended at random within each."""
    pairs, values = cohorts(seed)
    return pairs, {n: "1950/1960" if v == "A" else "1990/2000" for n, v in values.items()}


async def test_r7_8_the_tool_puts_a_split_down_to_time(monkeypatch, ledger):  # noqa: F811
    use(monkeypatch, graph_of(*eras(2)))
    out = await run(rule_column=None, time_column="chamber", time_rule="overlap")
    assert out["success"], out
    assert (out["time_column"], out["time_rule"]) == ("chamber", "overlap")
    assert "rule_column" not in out
    assert out["without_rule"]["modularity"]["share"] <= 0.05 < out["chance"]["modularity"]["share"]
    assert ledger.entries[-1]["time_rule"] == "overlap"
    assert "without_rule" in ledger.entries[-1]


async def test_r7_10_the_tool_takes_both_rules(monkeypatch, ledger):  # noqa: F811
    pairs, values = cohorts(2)
    rec = graph_of(pairs, values)
    for node in rec.node_list:
        node["attributes"]["When"] = 2001 if node["id"] != "a0" else None
    use(monkeypatch, rec)
    out = await run(time_column="when", time_rule="not_later")
    assert out["success"], out
    assert out["rule_column"] == "chamber" and out["time_column"] == "when"
    assert any("1 node(s) have no value in 'when'" in n for n in out["notes"])


@pytest.mark.parametrize("given", [
    {"time_column": "chamber"}, {"time_rule": "overlap"},
    {"time_column": "chamber", "time_rule": "before"},
    {"time_column": "chamber", "time_rule": "overlap", "mode_column": None, "keep": None},
])
async def test_r7_9_a_time_rule_not_fully_given_is_refused_before_any_request(
        monkeypatch, ledger, given):  # noqa: F811
    rec = use(monkeypatch, graph_of(*eras(2)))
    out = await run(rule_column=None, **given)
    assert not out["success"] and "time_rule" in out["error"]
    assert rec.calls == []


# ─── The tool ─────────────────────────────────────────────────────────────────

class TwoColumns(Recorder):
    """Answers for the one column asked for, as the plugin does."""

    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        out = await super().__call__(method, endpoint, params, json_data, timeout)
        if endpoint == "/graph/nodes":
            asked = params["columns"].lower()
            out["nodes"] = [{**n, "attributes": {k: v for k, v in n["attributes"].items()
                                                 if k.lower() == asked}} for n in out["nodes"]]
        return out


def graph_of(pairs, values, **kw):
    kinds = {n: k for pair in pairs for n, k in zip(pair, ("person", "event"), strict=True)}
    listed = [{"id": n, "label": n, "attributes": {"Kind": k, **(
        {"Chamber": values[n]} if n in values else {})}} for n, k in sorted(kinds.items())]
    return TwoColumns(node_list=listed, edge_list=[{"source": a, "target": b} for a, b in pairs],
                      **kw)


async def run(**kw):
    kw = {"rewirings": 20, "seed": 1, "mode_column": "Kind", "keep": "person",
          "rule_column": "chamber", **kw}
    return json.loads(await gephi_mcp.gephi_compare_to_random(**kw))


async def test_r7_4_the_tool_reports_both_comparisons(monkeypatch, ledger):  # noqa: F811
    rec = use(monkeypatch, graph_of(*cohorts(2)))
    out = await run()
    assert out["success"], out
    assert out["rule_column"] == "chamber"
    assert out["without_rule"]["modularity"]["share"] <= 0.05 < out["chance"]["modularity"]["share"]
    assert {c["method"] for c in rec.calls} == {"GET"}
    assert ledger.entries[-1]["rule_column"] == "chamber"
    for key, under in (("without_rule", "without_rule"), ("shares", "chance")):
        assert ledger.entries[-1][key] == {m: e["share"] for m, e in out[under].items()}
    assert "memberships shuffled as the rule allows" in out["sentence"]
    assert "produce under the rule" in out["sentence"]


async def test_r7_7_memberships_that_no_shuffle_moves_are_counted(monkeypatch, ledger):  # noqa: F811
    pairs, values = cohorts(2)
    forced = [("c0", "C-e"), ("c1", "C-e")]  # the only two of a third cohort, at its only event
    values.update({n: "C" for pair in forced for n in pair})
    use(monkeypatch, graph_of(pairs + forced, values))
    out = await run(rewirings=100)
    assert out["never_moved"] == 2
    assert any(n.startswith("2 of 86 memberships were the same") for n in out["notes"])
    use(monkeypatch, graph_of(pairs, {**values, "c0": None}))
    free = await run(rewirings=100)
    assert free["never_moved"] == 0 and not any("every shuffle" in n for n in free["notes"])


async def test_open_nodes_are_counted_in_the_notes(monkeypatch, ledger):  # noqa: F811
    pairs, values = cohorts(2)
    del values["a0"]
    use(monkeypatch, graph_of(pairs, values))
    assert any("1 node(s) have no value in 'chamber'" in n for n in (await run())["notes"])


async def test_r7_5_a_broken_rule_is_refused_by_the_tool(monkeypatch, ledger):  # noqa: F811
    pairs, values = cohorts(2)
    use(monkeypatch, graph_of([*pairs, ("a0", "B-e0")], values))
    out = await run()
    assert not out["success"] and "break the rule" in out["error"]
    assert ledger.entries == []


async def test_a_column_nobody_has_is_refused(monkeypatch, ledger):  # noqa: F811
    use(monkeypatch, graph_of(*cohorts(2)))
    out = await run(rule_column="Colour")
    assert not out["success"] and "gephi_get_columns" in out["error"]


async def test_r7_6_a_rule_without_the_modes_is_refused_before_any_request(monkeypatch, ledger):  # noqa: F811
    rec = use(monkeypatch, graph_of(*cohorts(2)))
    out = await run(mode_column=None, keep=None)
    assert not out["success"] and "rule_column" in out["error"]
    assert rec.calls == []


async def test_a_rule_column_with_a_comma_is_refused(monkeypatch, ledger):  # noqa: F811
    use(monkeypatch, graph_of(*cohorts(2)))
    out = await run(rule_column="Chamber, 2026")
    assert not out["success"] and "comma" in out["error"]


@pytest.mark.parametrize("change", ["dropped", "swapped"])
async def test_a_graph_that_changed_between_the_two_reads_is_refused(monkeypatch, ledger, change):  # noqa: F811
    rec = graph_of(*cohorts(2))
    plain = rec.__call__

    async def changing(method, endpoint, params=None, json_data=None, timeout=None):
        out = await plain(method, endpoint, params, json_data, timeout)
        if (params or {}).get("columns") == "chamber":
            new = [{**out["nodes"][-1], "id": "new"}] if change == "swapped" else []
            out["nodes"] = out["nodes"][:-1] + new
            out["total"] = len(out["nodes"])
        return out

    monkeypatch.setattr(gephi_mcp.gephi, "request", changing)
    out = await run()
    assert not out["success"] and "changed while" in out["error"]


# ─── R8 ───────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("share, warned", [(0.01, True), (0.05, True), (0.06, False)])
def test_r8_1_divided_is_not_said_to_be_rightly_divided(share, warned):
    result = result_with(share, share)
    result["chance"] = {"modularity": result["chance"]["clustering"]}
    result["without_rule"] = {"modularity": result["without_rule"]["clustering"]}
    assert ("gephi_community_stability" in chance.sentence(result)) is warned


def test_r8_1_the_stability_check_is_to_be_run_on_the_projection():
    result = result_with(0.01, 0.01)
    result["chance"]["modularity"] = result["chance"]["clustering"]
    result["without_rule"]["modularity"] = result["without_rule"]["clustering"]
    assert "gephi_community_stability on the projection" in chance.sentence(result)
    whole = {k: v for k, v in result.items() if k not in ("memberships", "without_rule")}
    assert "gephi_community_stability before" in chance.sentence(whole)


def test_r8_1_clustering_alone_carries_no_such_warning():
    assert "gephi_community_stability" not in chance.sentence(result_with(0.01, 0.01))
