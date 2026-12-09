"""Properties the keyword-overlap RAG metrics must satisfy (deterministic, no LLM)."""
import pytest

from app.evaluation import metrics as m

CTX = "The refund window is thirty days from delivery. Refunds are issued to the original payment method."


@pytest.mark.parametrize("fn,args", [
    (m.compute_faithfulness, ("", CTX)),
    (m.compute_faithfulness, ("answer", "")),
    (m.compute_answer_relevance, ("", "a")),
    (m.compute_answer_relevance, ("q", "")),
    (m.compute_context_recall, ("", CTX)),
    (m.compute_context_precision, ("", CTX)),
])
def test_empty_inputs_score_zero(fn, args):
    assert fn(*args) == 0.0


def test_scores_stay_in_unit_interval():
    for fn, a in [
        (m.compute_faithfulness, ("Refunds go to the original payment method.", CTX)),
        (m.compute_answer_relevance, ("What is the refund window?", "The refund window is thirty days.")),
        (m.compute_context_recall, ("thirty days from delivery", CTX)),
        (m.compute_context_precision, ("refund window", CTX)),
    ]:
        assert 0.0 <= fn(*a) <= 1.0


def test_grounded_answer_beats_ungrounded():
    grounded = m.compute_faithfulness("The refund window is thirty days from delivery.", CTX)
    ungrounded = m.compute_faithfulness("Shipping takes five weeks via camel caravan.", CTX)
    assert grounded > ungrounded
    assert grounded >= 0.8


def test_relevant_answer_beats_irrelevant():
    q = "What is the refund window?"
    assert m.compute_answer_relevance(q, "The refund window is thirty days.") > m.compute_answer_relevance(
        q, "Our headquarters are painted blue."
    )


def test_recall_full_when_ground_truth_in_context():
    assert m.compute_context_recall("refund window thirty days", CTX) >= 0.5
    assert m.compute_context_recall("quantum entanglement spectroscopy", CTX) < 0.2


def test_content_words_drop_stop_words():
    words = m._extract_content_words("The refund is for the customer")
    assert "refund" in words and "customer" in words
    assert "the" not in words and "is" not in words
