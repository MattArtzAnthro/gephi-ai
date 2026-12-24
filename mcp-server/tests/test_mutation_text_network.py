"""Hand-worked cases for the text network's arithmetic, which mutation testing found unchecked.

The disparity filter's formula could be changed five ways, the phrase score's inputs two ways,
and the window's weights and the snippet rules several more, with every test still passing:
the existing tests check that something is pruned or merged, not that the right thing is. Each
case here is small enough to work by hand, and the working is in the test.

The tagger is stood in for where a test is about what is done with the tags, so these run the
same with or without the NLTK data.
"""

from __future__ import annotations

import math

import pytest

import text_network as tn


@pytest.fixture
def no_tagger(monkeypatch):
    """Tokens pass through as written, tagged "other"."""
    monkeypatch.setattr(tn, "LEMMATIZATION_AVAILABLE", False, raising=False)


@pytest.fixture
def tagged_by_suffix(monkeypatch):
    """A stand-in tagger: a word ending in -n is a noun, in -j an adjective, anything else other."""
    def tag(tokens):
        kind = {"n": "noun", "j": "adj"}
        return [(t, kind.get(t[-1], "other")) for t in tokens]

    monkeypatch.setattr(tn, "LEMMATIZATION_AVAILABLE", True, raising=False)
    monkeypatch.setattr(tn, "_tag_and_lemmatize", tag)


def weights(result):
    return {frozenset((e["source"], e["target"])): e["weight"] for e in result["edges"]}


# ── the disparity filter ──────────────────────────────────────────────────

def k4():
    """Four nodes, every pair tied; a-b carries 10, the other five ties 1 each.

    For a (and b): strength 12 over 3 ties. a-b: p = 10/12, alpha = (1 - 10/12)^2 = 1/36 = 0.0278.
    a-c: p = 1/12, alpha = (11/12)^2 = 0.84. For c (and d): strength 3 over 3 ties, each
    p = 1/3, alpha = (2/3)^2 = 0.44. So a-b is the only tie under 0.44, and it is kept exactly
    when the threshold is at least 1/36.
    """
    pairs = [("a", "b", 10.0), ("a", "c", 1.0), ("a", "d", 1.0),
             ("b", "c", 1.0), ("b", "d", 1.0), ("c", "d", 1.0)]
    return [{"source": s, "target": t, "weight": w} for s, t, w in pairs]


def test_the_backbone_keeps_a_tie_exactly_when_its_alpha_clears_the_threshold():
    just_above = tn.extract_backbone(k4(), alpha=0.03)
    assert [(e["source"], e["target"]) for e in just_above["edges"]] == [("a", "b")]
    assert just_above["stats"] == {"edges_kept": 1, "edges_removed": 5, "alpha": 0.03,
                                   "nodes_without_ties": 2}

    just_below = tn.extract_backbone(k4(), alpha=0.027)
    assert just_below["edges"] == []
    assert just_below["stats"] == {"edges_kept": 0, "edges_removed": 6, "alpha": 0.027,
                                   "nodes_without_ties": 4}


def test_the_backbone_threshold_is_five_percent_unless_stated():
    out = tn.extract_backbone(k4())
    assert out["stats"]["alpha"] == 0.05
    assert [(e["source"], e["target"]) for e in out["edges"]] == [("a", "b")]


def test_a_tie_whose_alpha_equals_the_threshold_is_kept():
    # A ring of four equal ties: every node has two, each half its strength, so every alpha is
    # (1 - 1/2)^1 = 0.5 exactly.
    ring = [{"source": s, "target": t, "weight": 2.0}
            for s, t in (("a", "b"), ("b", "c"), ("c", "d"), ("d", "a"))]
    assert len(tn.extract_backbone(ring, alpha=0.5)["edges"]) == 4
    assert tn.extract_backbone(ring, alpha=0.499)["edges"] == []


def test_a_tie_significant_to_either_end_is_kept_and_a_nodes_only_tie_always_is():
    # hub-x carries 97 of the hub's 100 over four ties: alpha = 0.03^3 for the hub. The three
    # weak ties are each their leaf's only tie, so they stay whatever the hub makes of them.
    star = [{"source": "hub", "target": "x", "weight": 97.0}] + [
        {"source": "hub", "target": leaf, "weight": 1.0} for leaf in ("p", "q", "r")]
    assert len(tn.extract_backbone(star, alpha=0.0)["edges"]) == 4


# ── phrases ───────────────────────────────────────────────────────────────

def phrase_corpus(fillers):
    """"machine learning" three times, apart, among `fillers` other words used once each.

    With N tokens in all, PMI = log2(3 * N / (3 * 3)).
    """
    doc = []
    for i in range(3):
        doc += [("machine", "noun"), ("learning", "noun"), (f"gap{i}", "other")]
    doc += [(f"filler{i}", "other") for i in range(fillers - 3)]
    return [doc]


def test_a_phrase_is_scored_by_how_far_it_beats_chance():
    # 16 tokens: PMI = log2(48 / 9) = 2.415.
    corpus = phrase_corpus(10)
    assert sum(len(d) for d in corpus) == 16
    assert math.log2(48 / 9) == pytest.approx(2.415, abs=1e-3)
    assert tn.extract_phrases(corpus, min_pmi=2.40) == {("machine", "learning"): "machine_learning"}
    assert tn.extract_phrases(corpus, min_pmi=2.45) == {}


def test_a_phrase_scoring_exactly_the_minimum_is_kept_and_the_minimum_is_three():
    # 24 tokens: 3 * 24 / 9 = 8, and log2(8) is 3 exactly.
    corpus = phrase_corpus(18)
    assert sum(len(d) for d in corpus) == 24
    assert tn.extract_phrases(corpus) == {("machine", "learning"): "machine_learning"}
    assert tn.extract_phrases(corpus, min_pmi=3.0001) == {}


def test_a_phrase_needs_three_sightings_unless_told_otherwise():
    twice = [[("machine", "noun"), ("learning", "noun"), ("gap", "other")] * 2
             + [(f"filler{i}", "other") for i in range(40)]]
    assert tn.extract_phrases(twice) == {}
    assert tn.extract_phrases(twice, min_count=2) == {("machine", "learning"): "machine_learning"}


def test_only_adjective_noun_and_noun_noun_pairs_are_phrases():
    def corpus(first, second):
        doc = []
        for i in range(3):
            doc += [("alpha", first), ("beta", second), (f"gap{i}", "other")]
        return [doc + [(f"filler{i}", "other") for i in range(40)]]

    assert tn.extract_phrases(corpus("adj", "noun")) == {("alpha", "beta"): "alpha_beta"}
    assert tn.extract_phrases(corpus("noun", "noun")) == {("alpha", "beta"): "alpha_beta"}
    for first, second in (("other", "other"), ("noun", "adj"), ("verb", "noun"), ("noun", "verb"),
                          ("adv", "adj")):
        assert tn.extract_phrases(corpus(first, second)) == {}, (first, second)


def test_a_word_repeated_is_not_a_phrase():
    doc = [("very", "noun"), ("very", "noun"), ("gap", "other")] * 3
    assert tn.extract_phrases([doc + [(f"filler{i}", "other") for i in range(40)]]) == {}


def test_a_rare_pair_met_first_does_not_stop_the_search():
    doc = [("rare", "noun"), ("pair", "noun"), ("gap", "other")]
    for i in range(3):
        doc += [("machine", "noun"), ("learning", "noun"), (f"gap{i}", "other")]
    doc += [(f"filler{i}", "other") for i in range(40)]
    assert tn.extract_phrases([doc]) == {("machine", "learning"): "machine_learning"}


def test_when_capped_the_phrases_that_beat_chance_furthest_are_the_ones_kept():
    # "common term" has each word five times and the pair three; "zebra unit" has each word
    # three times, always together, so it beats chance further. It is also later in the text
    # and later in the alphabet, so neither order nor spelling can stand in for the score.
    doc = []
    for i in range(3):
        doc += [("common", "noun"), ("term", "noun"), (f"gap{i}", "other")]
    for i in range(2):
        doc += [("common", "noun"), (f"sep{i}", "other"), ("term", "noun"), (f"sepb{i}", "other")]
    for i in range(3):
        doc += [("zebra", "noun"), ("unit", "noun"), (f"gapz{i}", "other")]
    doc += [(f"filler{i}", "other") for i in range(60)]

    both = tn.extract_phrases([doc])
    assert list(both) == [("zebra", "unit"), ("common", "term")], "highest score first"
    assert tn.extract_phrases([doc], max_phrases=1) == {("zebra", "unit"): "zebra_unit"}


def test_no_more_than_a_thousand_phrases_are_merged_unless_asked():
    doc = []
    for i in range(1001):
        for rep in range(3):
            doc += [(f"left{i}", "noun"), (f"right{i}", "noun"), (f"gap{i}x{rep}", "other")]
    found = tn.extract_phrases([doc])
    assert len(found) == 1000
    assert len(tn.extract_phrases([doc], max_phrases=2000)) == 1001


def test_no_tokens_means_no_phrases():
    assert tn.extract_phrases([]) == {}
    assert tn.extract_phrases([[]]) == {}


def test_merging_rewrites_each_phrase_wherever_it_falls_and_leaves_the_rest_in_order():
    phrases = {("machine", "learning"): "machine_learning"}
    tagged = [("we", "other"), ("machine", "noun"), ("learning", "noun"), ("use", "verb"),
              ("study", "verb"), ("machine", "adj"), ("learning", "noun")]
    assert tn._merge_phrases(tagged, phrases) == [
        ("we", "other"), ("machine_learning", "noun"), ("use", "verb"), ("study", "verb"),
        ("machine_learning", "noun")]
    assert tn._merge_phrases([("machine", "noun")], phrases) == [("machine", "noun")]
    assert tn._merge_phrases([], phrases) == []


# ── tags ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tag, coarse", [
    ("NN", "noun"), ("NNS", "noun"), ("NNP", "noun"), ("VB", "verb"), ("VBD", "verb"),
    ("VBZ", "verb"), ("JJ", "adj"), ("JJR", "adj"), ("RB", "adv"), ("RBS", "adv"),
    ("IN", "other"), ("DT", "other"), ("vb", "other"), ("jj", "other"), ("rb", "other"),
    ("J", "other"), ("R", "other"), ("V", "other"), ("", "other")])
def test_treebank_tags_collapse_to_five_classes(tag, coarse):
    assert tn._coarse_pos(tag) == coarse


def test_wordnet_is_told_the_part_of_speech_so_verbs_and_adjectives_lemmatize():
    # The constants live in nltk's code, not its data, so this runs without WordNet installed.
    from nltk.corpus.reader.wordnet import ADJ, ADV, NOUN, VERB

    assert tn._wordnet_pos("JJR") == ADJ
    assert tn._wordnet_pos("VBD") == VERB
    assert tn._wordnet_pos("RBR") == ADV
    assert tn._wordnet_pos("NNS") == NOUN
    assert tn._wordnet_pos("jj") == NOUN and tn._wordnet_pos("rb") == NOUN
    assert len({ADJ, VERB, ADV, NOUN}) == 4


def test_without_a_tagger_tokens_come_back_as_written(no_tagger, monkeypatch):
    assert tn._tag_and_lemmatize(["running", "mice"]) == [("running", "other"), ("mice", "other")]
    assert tn._tag_and_lemmatize([]) == []

    def never(tokens):
        raise AssertionError("the tagger was asked although it is not there")

    monkeypatch.setattr(tn, "_tag_and_lemmatize", never)
    assert tn.lemmatize(["running", "mice"]) == ["running", "mice"]


def test_with_a_tagger_nothing_to_lemmatize_is_nothing(tagged_by_suffix, monkeypatch):
    def never(tokens):
        raise AssertionError("the tagger was asked about no tokens")

    monkeypatch.setattr(tn, "_tag_and_lemmatize", never)
    assert tn.lemmatize([]) == []


def test_a_stated_availability_wins_over_the_probe(monkeypatch):
    monkeypatch.setattr(tn, "_LEMMA_STATE", {"value": False})
    monkeypatch.setattr(tn, "LEMMATIZATION_AVAILABLE", True, raising=False)
    assert tn._lemmatization_available() is True
    monkeypatch.setattr(tn, "LEMMATIZATION_AVAILABLE", 1, raising=False)
    assert tn._lemmatization_available() is True
    monkeypatch.setattr(tn, "_LEMMA_STATE", {"value": True})
    monkeypatch.setattr(tn, "LEMMATIZATION_AVAILABLE", False, raising=False)
    assert tn._lemmatization_available() is False


def test_an_attribute_the_module_does_not_have_is_named_in_the_error():
    with pytest.raises(AttributeError) as exc:
        tn.no_such_setting  # noqa: B018
    assert str(exc.value) == "no_such_setting"


# ── context snippets ──────────────────────────────────────────────────────

def test_two_snippets_by_default_from_the_documents_that_use_the_word_most():
    docs = ["grant once", "grant grant grant thrice", "nothing here", "grant grant twice"]
    assert tn._context_snippets("grant", docs) == [
        "[3x in this document] grant grant grant thrice", "[2x in this document] grant grant twice"]
    assert tn._context_snippets("grant", docs, max_snippets=3)[2] == "grant once"
    assert tn._context_snippets("absent", docs) == []


def test_a_snippet_reaches_sixty_characters_either_side_and_marks_that_it_was_cut():
    before, after = "b" * 100 + " ", " " + "a" * 100
    (snippet,) = tn._context_snippets("grant", [before + "grant" + after])
    assert snippet == "..." + "b" * 59 + " grant " + "a" * 59 + "..."
    (short,) = tn._context_snippets("grant", ["x" * 100 + " grant y"], radius_chars=3)
    assert short == "...xx grant y..."


@pytest.mark.parametrize("doc, snippet", [
    ("grant at the start " + "z" * 100, "...grant at the start " + "z" * 46 + "..."),
    ("z" * 100 + " ends with grant", "..." + "z" * 49 + " ends with grant..."),
    ("z" * 60 + " grant", "..." + "z" * 59 + " grant..."),
    ("the whole of a short grant note", "the whole of a short grant note"),
])
def test_a_snippet_is_marked_as_cut_only_when_text_was_left_out(doc, snippet):
    assert tn._context_snippets("grant", [doc]) == [snippet]


def test_a_snippet_is_one_line():
    assert tn._context_snippets("grant", ["first line\nthe grant\nlast line"]) == [
        "first line the grant last line"]


# ── the co-occurrence window ──────────────────────────────────────────────

def test_the_window_is_four_words_and_nearer_words_weigh_more(no_tagger):
    out = tn.build_cooccurrence_graph("alpha beta gamma delta epsilon")
    assert weights(out) == {
        frozenset(("alpha", "beta")): 3.0, frozenset(("alpha", "gamma")): 2.0,
        frozenset(("alpha", "delta")): 1.0,
        frozenset(("beta", "gamma")): 3.0, frozenset(("beta", "delta")): 2.0,
        frozenset(("beta", "epsilon")): 1.0,
        frozenset(("gamma", "delta")): 3.0, frozenset(("gamma", "epsilon")): 2.0,
        frozenset(("delta", "epsilon")): 3.0}
    assert all(e["directed"] is False for e in out["edges"])
    assert {n["id"]: n for n in out["nodes"]}["alpha"] == {
        "id": "alpha", "label": "alpha", "attributes": {"frequency": 1, "document_frequency": 1}}


def test_a_word_beside_itself_makes_no_tie_and_does_not_end_its_window(no_tagger):
    # alpha(0) alpha(1) beta(2): the first alpha reaches beta at distance 2 (weight 2), the
    # second at distance 1 (weight 3).
    out = tn.build_cooccurrence_graph("alpha alpha beta")
    assert weights(out) == {frozenset(("alpha", "beta")): 5.0}


def test_min_edge_weight_keeps_a_tie_of_exactly_that_weight(no_tagger):
    out = tn.build_cooccurrence_graph("alpha beta gamma delta", min_edge_weight=2)
    assert sorted(weights(out).values()) == [2.0, 2.0, 3.0, 3.0, 3.0]
    assert out["stats"]["edge_count"] == 5


def test_word_counts_are_totals_over_every_document(no_tagger):
    out = tn.build_cooccurrence_graph(["alpha beta the", "gamma delta epsilon of", "x ox"])
    stats = out["stats"]
    assert stats["raw_word_count"] == 9
    assert stats["kept_word_count"] == 6, "stopwords and one-letter tokens are not kept"
    assert stats["words_filtered"] == 3
    assert stats["document_count"] == 3 and stats["unique_words"] == 6
    assert {n["id"] for n in out["nodes"]} == {"alpha", "beta", "gamma", "delta", "epsilon", "ox"}


@pytest.mark.parametrize("kwargs, message", [
    ({"window_size": 1}, "window_size must be at least 2 (need at least one neighbor to connect)"),
    ({"pos_filter": "verbs"}, 'pos_filter must be None or "nouns"'),
])
def test_a_setting_that_cannot_be_used_is_refused_with_what_is_allowed(kwargs, message):
    with pytest.raises(ValueError) as exc:
        tn.build_cooccurrence_graph("alpha beta", **kwargs)
    assert str(exc.value) == message


PHRASE_TEXT = " ".join(["machinen learnn gap"] * 3 + [f"filler{c}" for c in "abcdefghijklmnopqrstuvwxyz"])


def test_phrases_are_merged_only_when_asked(tagged_by_suffix):
    plain = tn.build_cooccurrence_graph(PHRASE_TEXT)
    assert plain["stats"]["phrases_detected"] == 0
    assert {"machinen", "learnn"} <= {n["id"] for n in plain["nodes"]}

    merged = tn.build_cooccurrence_graph(PHRASE_TEXT, merge_phrases=True)
    assert merged["stats"]["phrases_detected"] == 1
    ids = {n["id"] for n in merged["nodes"]}
    assert "machinen_learnn" in ids and not {"machinen", "learnn"} & ids


def test_phrases_are_not_merged_without_a_tagger_to_find_them(no_tagger):
    out = tn.build_cooccurrence_graph(PHRASE_TEXT, merge_phrases=True)
    assert out["stats"]["phrases_detected"] == 0 and out["stats"]["lemmatization"] == "unavailable"


@pytest.mark.parametrize("stopword", ["machinen", "learnn"])
def test_a_stopword_cannot_hide_inside_a_merged_phrase(tagged_by_suffix, monkeypatch, stopword):
    monkeypatch.setattr(tn, "lemmatize", lambda tokens: tokens)
    out = tn.build_cooccurrence_graph(PHRASE_TEXT, merge_phrases=True, extra_stopwords=[stopword])
    ids = {n["id"] for n in out["nodes"]}
    assert out["stats"]["phrases_detected"] == 0
    assert stopword not in ids and "machinen_learnn" not in ids
    assert ({"machinen", "learnn"} - {stopword}) <= ids


def test_words_in_most_documents_are_listed_most_widespread_first(no_tagger):
    docs = ["grant panel", "grant panel review", "grant review", "grant"]
    out = tn.build_cooccurrence_graph(docs, self_referential_threshold=0.5, context_snippets=1)
    found = out["stats"]["self_referential_candidates"]
    assert [(c["word"], c["document_frequency"], c["document_ratio"]) for c in found] == [
        ("grant", 4, 1.0), ("panel", 2, 0.5), ("review", 2, 0.5)]
    assert all(c["peak_document_count"] == 1 and len(c["context"]) == 1 for c in found)

    thirds = tn.build_cooccurrence_graph(["grant panel", "grant", "grant review panel"],
                                         self_referential_threshold=0.6)
    assert [(c["word"], c["document_ratio"]) for c in thirds["stats"]["self_referential_candidates"]] == [
        ("grant", 1.0), ("panel", 0.667)]
    assert "context" not in thirds["stats"]["self_referential_candidates"][0]
