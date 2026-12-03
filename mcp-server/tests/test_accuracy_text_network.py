"""What a text network's statistics say about the text, against a count made by hand."""

import pytest

import text_network


@pytest.fixture(autouse=True)
def plain_words(monkeypatch):
    """Words as written, so the counts below do not turn on the language data installed."""
    monkeypatch.setattr(text_network, "LEMMATIZATION_AVAILABLE", False, raising=False)


ONE_PASSAGE = "kin land debt kin gift market land ritual"


def test_one_document_flags_no_word_as_present_in_most_documents():
    """A word's share of documents needs documents to be a share of. With one passage every
    word is in 1 of 1, so every word was listed as a candidate hub at a ratio of 1.0."""
    built = text_network.build_cooccurrence_graph(ONE_PASSAGE)

    assert built["stats"]["document_count"] == 1
    assert built["stats"]["self_referential_candidates"] == []
    # The count of documents holding each word is still on the nodes.
    assert {n["attributes"]["document_frequency"] for n in built["nodes"]} == {1}


def test_one_document_is_not_emptied_by_dropping_words_present_in_most_documents():
    kept = text_network.build_cooccurrence_graph(ONE_PASSAGE)
    dropped = text_network.build_cooccurrence_graph(ONE_PASSAGE, exclude_self_referential=True)

    assert dropped["nodes"] == kept["nodes"] and dropped["edges"] == kept["edges"]
    assert len(dropped["nodes"]) == 6 and dropped["stats"]["kept_word_count"] == 8


def test_a_one_item_list_is_one_document_too():
    built = text_network.build_cooccurrence_graph([ONE_PASSAGE], exclude_self_referential=True)

    assert built["stats"]["self_referential_candidates"] == [] and len(built["nodes"]) == 6


TWO_PASSAGES = ["kin land debt gift", "market ritual kin trade"]


def test_two_documents_flag_no_word_as_present_in_most_documents():
    """With two documents every word is in at least 1 of 2, half of them, so the default
    threshold flagged the whole vocabulary, and exclude_self_referential emptied the graph."""
    built = text_network.build_cooccurrence_graph(TWO_PASSAGES)
    assert built["stats"]["document_count"] == 2
    assert built["stats"]["self_referential_candidates"] == []

    dropped = text_network.build_cooccurrence_graph(TWO_PASSAGES, exclude_self_referential=True)
    assert dropped["nodes"] == built["nodes"] and len(dropped["nodes"]) == 7


def test_three_documents_are_the_fewest_that_flag_a_word():
    documents = [*TWO_PASSAGES, "kin feast"]
    built = text_network.build_cooccurrence_graph(documents)
    assert [(c["word"], c["document_frequency"]) for c in
            built["stats"]["self_referential_candidates"]] == [("kin", 3)]


def test_several_documents_still_flag_the_words_most_of_them_hold():
    documents = ["kin land debt", "kin gift market", "kin ritual land", "debt market"]
    built = text_network.build_cooccurrence_graph(documents, self_referential_threshold=0.5)

    by_hand = {word: sum(word in d.split() for d in documents) / len(documents)
               for word in set(" ".join(documents).split())}
    assert {c["word"]: c["document_ratio"] for c in built["stats"]["self_referential_candidates"]
            } == {word: share for word, share in by_hand.items() if share >= 0.5}
    assert by_hand["kin"] == 0.75


# ── Words kept and words filtered, when phrases are merged ───────────────────

FILLER = ("archive basket canoe drum ember fern glacier harbor island jungle kettle lantern "
          "meadow needle orchard pebble quarry river")
WITH_A_PHRASE = ["machine learning alpha", "machine learning beta", "machine learning gamma",
                 FILLER]


def test_the_two_words_of_a_merged_phrase_are_kept_not_filtered(monkeypatch):
    """Nothing here is a stopword, so no word is filtered. "machine learning" is merged into
    one node three times; each merge was counted as one word kept and one filtered."""
    monkeypatch.setattr(text_network, "LEMMATIZATION_AVAILABLE", True, raising=False)
    monkeypatch.setattr(text_network, "_tag_and_lemmatize",
                        lambda tokens: [(t, "noun") for t in tokens])

    built = text_network.build_cooccurrence_graph(WITH_A_PHRASE, merge_phrases=True)

    stats = built["stats"]
    phrase = next(n for n in built["nodes"] if n["id"] == "machine_learning")
    assert stats["phrases_detected"] == 1 and phrase["attributes"]["frequency"] == 3
    assert stats["raw_word_count"] == 27
    assert stats["words_filtered"] == 0
    assert stats["kept_word_count"] == 27
    assert stats["raw_word_count"] == stats["kept_word_count"] + stats["words_filtered"]


def test_a_merged_phrase_dropped_for_being_rare_counts_both_its_words_as_filtered(monkeypatch):
    monkeypatch.setattr(text_network, "LEMMATIZATION_AVAILABLE", True, raising=False)
    monkeypatch.setattr(text_network, "_tag_and_lemmatize",
                        lambda tokens: [(t, "noun") for t in tokens])

    built = text_network.build_cooccurrence_graph(WITH_A_PHRASE, merge_phrases=True,
                                                  min_word_frequency=4)

    # No word or phrase occurs four times, so all 27 words are filtered.
    assert built["nodes"] == []
    assert (built["stats"]["kept_word_count"], built["stats"]["words_filtered"]) == (0, 27)


def test_without_phrases_the_counts_are_the_tokens_kept_and_dropped():
    built = text_network.build_cooccurrence_graph("the kin of the land and a debt")

    assert (built["stats"]["raw_word_count"], built["stats"]["kept_word_count"],
            built["stats"]["words_filtered"]) == (8, 3, 5)
