"""The Lean model in formal/GephiModel/Endpoints.lean proves its theorems about three lists of
endpoint prefixes. This holds stats_integrity's tuples to those lists, and the ledger's trimming
of earlier records to the cases Ledger.lean works out, so the proofs speak of the code that
ships. It needs no Lean."""

import re
from pathlib import Path

import pytest

import session_ledger
import stats_integrity

MODEL = Path(__file__).resolve().parents[2] / "formal" / "GephiModel" / "Endpoints.lean"


def lean_list(name: str) -> tuple[str, ...]:
    body = re.search(rf"def {name} : List String := \[(.*?)\]", MODEL.read_text(encoding="utf-8"),
                     re.S)
    assert body, f"{name} not found in {MODEL}"
    return tuple(re.findall(r'"([^"]*)"', body.group(1)))


def test_the_model_proves_over_the_prefixes_the_server_uses():
    assert lean_list("nonStructural") == stats_integrity._NON_STRUCTURAL
    assert lean_list("replacesPrefixes") == stats_integrity._REPLACES_GRAPH
    assert lean_list("keepsGraph") == stats_integrity._KEEPS_GRAPH


def test_a_changed_prefix_would_be_caught(monkeypatch):
    monkeypatch.setattr(stats_integrity, "_REPLACES_GRAPH",
                        stats_integrity._REPLACES_GRAPH + ("/layout/reset",))
    assert lean_list("replacesPrefixes") != stats_integrity._REPLACES_GRAPH


LEDGER = MODEL.with_name("Ledger.lean").read_text(encoding="utf-8")


def bools(text: str) -> list[bool]:
    return [word == "true" for word in re.findall(r"true|false", text)]


#: (room, which records hold a shared file, the places of those kept), oldest first.
KEPT = [(int(room), bools(shared), [int(i) for i in re.findall(r"\d+", places)])
        for room, shared, places in re.findall(
            r"^example : kept (\d+) \[(.*?)\] = \[(.*?)\] := by decide$", LEDGER, re.M)]


def places_kept(room: int, shared: list[bool], monkeypatch) -> list[int]:
    """The places left after the graph changes once for each record, the last one ending now."""
    monkeypatch.setattr(session_ledger, "EARLIER_KEPT", room)
    ledger = session_ledger.Ledger()
    ledger.earlier = [{"ended_by": str(i), "exports": [{"file": "m.html"}] if s else []}
                      for i, s in enumerate(shared[:-1])]
    ledger.record("statistic", metric="degree")
    if shared[-1]:
        ledger.record("web_map", file="m.html")
    ledger.start_new_graph(str(len(shared) - 1))
    return [int(section["ended_by"]) for section in ledger.earlier]


def test_the_model_keeps_as_many_records_as_the_server():
    assert re.search(r"def earlierKept : Nat := (\d+)", LEDGER)[1] == str(session_ledger.EARLIER_KEPT)
    assert len(KEPT) == 10 == LEDGER.count("\nexample : kept")


@pytest.mark.parametrize("room,shared,places", KEPT)
def test_the_ledger_keeps_the_records_the_model_keeps(room, shared, places, monkeypatch):
    assert places_kept(room, shared, monkeypatch) == places


def test_a_ledger_that_dropped_the_oldest_whatever_it_holds_would_be_caught():
    oldest_dropped = [list(range(len(shared)))[-room:] for room, shared, _ in KEPT]
    assert oldest_dropped != [places for *_, places in KEPT]
