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


def test_several_documents_still_flag_the_words_most_of_them_hold():
    documents = ["kin land debt", "kin gift market", "kin ritual land", "debt market"]
    built = text_network.build_cooccurrence_graph(documents, self_referential_threshold=0.5)

    by_hand = {word: sum(word in d.split() for d in documents) / len(documents)
               for word in set(" ".join(documents).split())}
    assert {c["word"]: c["document_ratio"] for c in built["stats"]["self_referential_candidates"]
            } == {word: share for word, share in by_hand.items() if share >= 0.5}
    assert by_hand["kin"] == 0.75
