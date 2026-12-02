"""Text networks on a machine without the language data, and the phrase and excerpt edges.

Lemmatization needs nltk plus three data sets. When any of them is missing the tool has to say
"unavailable" and carry on with the plain words; it must never claim to lemmatize and then fail
on the first text.
"""

from __future__ import annotations

import sys
import types

import pytest

import text_network

WORDNET, OMW = "corpora/wordnet", "corpora/omw-1.4"
TAGGER, OLD_TAGGER = "taggers/averaged_perceptron_tagger_eng", "taggers/averaged_perceptron_tagger"


def _nltk_holding(*present):
    def find(name):
        if name not in present:
            raise LookupError(name)
        return name

    return types.SimpleNamespace(data=types.SimpleNamespace(find=find))


@pytest.fixture
def unprobed(monkeypatch):
    """The module as a fresh process has it: nothing decided about lemmatization yet."""
    monkeypatch.setattr(text_network, "LEMMATIZATION_AVAILABLE", None)
    monkeypatch.setattr(text_network, "_LEMMA_STATE", {})


def test_without_nltk_the_words_are_used_as_written(unprobed, monkeypatch):
    monkeypatch.setitem(sys.modules, "nltk", None)  # makes `import nltk` raise ImportError

    assert text_network.lemmatize(["running", "mice"]) == ["running", "mice"]
    graph = text_network.build_cooccurrence_graph("running mice chase running cats", pos_filter="nouns")
    assert graph["stats"]["lemmatization"] == "unavailable"
    assert graph["stats"]["pos_filter_applied"] is False
    assert {n["id"] for n in graph["nodes"]} == {"running", "mice", "chase", "cats"}


@pytest.mark.parametrize("present,available", [
    ((WORDNET, OMW, TAGGER), True),
    ((WORDNET + ".zip", OMW + ".zip", TAGGER), True),  # as `nltk.downloader` leaves them
    ((WORDNET, OMW, OLD_TAGGER), True),      # older nltk ships the tagger under the old name
    ((WORDNET, OMW), False),                 # no tagger of either name
    ((OMW, TAGGER, OLD_TAGGER), False),      # no wordnet: nothing to lemmatize with
    ((WORDNET, TAGGER, OLD_TAGGER), False),  # no multilingual wordnet
], ids=["all", "zipped-corpora", "old-tagger", "no-tagger", "no-wordnet", "no-omw"])
def test_lemmatization_is_available_only_with_wordnet_and_a_tagger(unprobed, monkeypatch,
                                                                    present, available):
    monkeypatch.setitem(sys.modules, "nltk", _nltk_holding(*present))

    assert text_network._lemmatization_available() is available


def test_missing_wordnet_leaves_the_words_as_written_and_does_not_raise(unprobed, monkeypatch):
    monkeypatch.setitem(sys.modules, "nltk", _nltk_holding(OMW, OLD_TAGGER))

    assert text_network.lemmatize(["running"]) == ["running"]


def test_the_language_data_is_looked_for_once(unprobed, monkeypatch):
    asked = []
    fake = _nltk_holding(WORDNET, OMW)
    find = fake.data.find
    fake.data.find = lambda name: (asked.append(name), find(name))[1]
    monkeypatch.setitem(sys.modules, "nltk", fake)

    assert text_network._lemmatization_available() is False
    first = len(asked)
    assert text_network._lemmatization_available() is False
    assert first > 0 and len(asked) == first


def test_no_tokens_lemmatize_to_no_tokens():
    assert text_network.lemmatize([]) == []


def test_no_documents_give_no_phrases():
    assert text_network.extract_phrases([]) == {}
    assert text_network.extract_phrases([[], []]) == {}


def test_a_repeated_pair_of_common_words_is_not_a_phrase_but_a_repeated_rare_pair_is():
    """"new work" and "climate change" each occur twice. "new" and "work" are everywhere, so
    their meeting twice is chance; "climate" and "change" occur nowhere else."""
    together = [("climate", "noun"), ("change", "noun"), ("new", "adj"), ("work", "noun")]
    apart = [("work", "noun"), ("new", "adj")]

    phrases = text_network.extract_phrases([together] * 2 + [apart] * 8, min_count=2, min_pmi=3.0)

    assert phrases == {("climate", "change"): "climate_change"}


def test_excerpts_for_a_word_come_from_every_document_that_has_it_fullest_first(monkeypatch):
    monkeypatch.setattr(text_network, "LEMMATIZATION_AVAILABLE", False)
    documents = ["The budget was late.",
                 "Budget talks: the budget grew and the budget shrank.",
                 "Nobody read the budget."]

    graph = text_network.build_cooccurrence_graph(documents, context_snippets=5)

    budget = next(c for c in graph["stats"]["self_referential_candidates"] if c["word"] == "budget")
    assert budget["document_ratio"] == 1.0 and budget["peak_document_count"] == 3
    assert budget["context"] == ["[3x in this document] Budget talks: the budget grew and the budget shrank.",
                                 "The budget was late.",
                                 "Nobody read the budget."]
