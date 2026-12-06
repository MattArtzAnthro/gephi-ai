"""Text networks on a machine without the language data, and the phrase and excerpt edges.

Lemmatization needs nltk plus three data sets. When any of them is missing the tool has to say
"unavailable" and carry on with the plain words; it must never claim to lemmatize and then fail
on the first text.
"""

from __future__ import annotations

import pathlib
import sys
import types

import conftest
import pytest

import text_network

LEMMAS = {("mice", "n"): "mouse", ("were", "v"): "be", ("running", "v"): "run"}
TAGS = {"mice": "NNS", "were": "VBD", "running": "VBG"}


def _nltk(tagger=True, wordnet=True, calls=None):
    """A stand-in nltk whose tagger and lemmatizer work, or raise as nltk does when data is missing."""
    def pos_tag(tokens):
        if calls is not None:
            calls.append("pos_tag")
        if not tagger:
            raise LookupError("Resource averaged_perceptron_tagger_eng not found.")
        return [(t, TAGS.get(t, "NN")) for t in tokens]

    class WordNetLemmatizer:
        def lemmatize(self, word, pos="n"):
            if not wordnet:
                raise LookupError("Resource wordnet not found.")
            return LEMMAS.get((word, pos), word)

    return types.SimpleNamespace(pos_tag=pos_tag, stem=types.SimpleNamespace(WordNetLemmatizer=WordNetLemmatizer))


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


@pytest.mark.parametrize("tagger,wordnet,available", [
    (True, True, True),
    (False, True, False),  # the tagger this nltk looks for is missing, even if the other name is there
    (True, False, False),  # no wordnet: nothing to lemmatize with
], ids=["both", "no-usable-tagger", "no-wordnet"])
def test_lemmatization_is_available_only_when_tagging_and_lemmatizing_work(unprobed, monkeypatch,
                                                                         tagger, wordnet, available):
    monkeypatch.setitem(sys.modules, "nltk", _nltk(tagger=tagger, wordnet=wordnet))

    assert text_network._lemmatization_available() is available


def test_a_lemmatizer_that_answers_wrongly_is_not_trusted(unprobed, monkeypatch):
    fake = _nltk()
    fake.stem.WordNetLemmatizer.lemmatize = lambda self, word, pos="n": word
    monkeypatch.setitem(sys.modules, "nltk", fake)

    assert text_network._lemmatization_available() is False


def test_missing_wordnet_leaves_the_words_as_written_and_does_not_raise(unprobed, monkeypatch):
    monkeypatch.setitem(sys.modules, "nltk", _nltk(wordnet=False))

    assert text_network.lemmatize(["running"]) == ["running"]


def test_the_language_data_is_looked_for_once(unprobed, monkeypatch):
    calls: list[str] = []
    monkeypatch.setitem(sys.modules, "nltk", _nltk(tagger=False, calls=calls))

    assert text_network._lemmatization_available() is False
    first = len(calls)
    assert text_network._lemmatization_available() is False
    assert first > 0 and len(calls) == first


def _installed(resource):
    """Where this machine keeps an nltk resource. conftest hides the data from the suite; these
    tests copy what they need into a folder of their own, so they look where nltk looked before."""
    nltk = pytest.importorskip("nltk")
    try:
        return pathlib.Path(str(nltk.data.find(resource, paths=conftest.NLTK_DATA_HIDDEN_FROM)))
    except LookupError:
        pytest.skip(f"{resource} is not installed on this machine")


_REAL_PROBE = """
import json, sys
import nltk
nltk.data.path[:] = [sys.argv[1]]
import text_network
try:
    nltk.pos_tag(["mice", "were", "running"])
    works = True
except LookupError:
    works = False
claimed = text_network._lemmatization_available()
graph = text_network.build_cooccurrence_graph("The mice were running. Mice keep running.")
print(json.dumps({"works": works, "claimed": claimed, "mode": graph["stats"]["lemmatization"],
                  "nodes": sorted(n["id"] for n in graph["nodes"])}))
"""


@pytest.mark.parametrize("with_omw", [False, True], ids=["no-omw", "omw"])
@pytest.mark.parametrize("tagger", ["averaged_perceptron_tagger_eng", "averaged_perceptron_tagger"])
def test_real_nltk_never_claims_to_lemmatize_and_then_fails(tmp_path, tagger, with_omw):
    """With wordnet and one tagger name installed, the answer must match what nltk can really do.

    nltk 3.9 and later read only the `_eng` tagger; the older name alone used to be reported as
    available and then failed on the first text. omw-1.4 makes no difference: English needs none.
    Runs in a fresh process, since nltk keeps loaded data for the life of the process.
    """
    import json
    import shutil
    import subprocess

    wordnet = _installed("corpora/wordnet.zip")
    source = _installed(f"taggers/{tagger}")
    (tmp_path / "corpora").mkdir()
    shutil.copy(wordnet, tmp_path / "corpora" / "wordnet.zip")
    if with_omw:
        shutil.copy(_installed("corpora/omw-1.4.zip"), tmp_path / "corpora" / "omw-1.4.zip")
    shutil.copytree(source, tmp_path / "taggers" / tagger)

    done = subprocess.run([sys.executable, "-c", _REAL_PROBE, str(tmp_path)], capture_output=True,
                          text=True, cwd=pathlib.Path(text_network.__file__).parent, timeout=120)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])

    assert result["claimed"] is result["works"]
    if result["works"]:
        assert result["mode"] != "unavailable" and "mouse" in result["nodes"]
    else:
        assert result["mode"] == "unavailable" and "mice" in result["nodes"]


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


def test_the_suite_sees_no_nltk_data_as_ci_sees_none():
    """conftest hides this machine's nltk data, so a test that needs WordNet without saying so
    fails here as it fails in CI, which installs none."""
    nltk = pytest.importorskip("nltk")
    assert all(pathlib.Path(p).name == "no-nltk-data" for p in nltk.data.path), nltk.data.path
    with pytest.raises(LookupError):
        nltk.data.find("corpora/wordnet.zip")
