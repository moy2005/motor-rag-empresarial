"""Recall, MRR, abstención y fugas sobre preguntas inventadas."""

import pytest

from motor_rag.evaluation.domain.corpus import Expectation, Kind, Question
from motor_rag.evaluation.domain.metrics import (
    Hit,
    Outcome,
    by_kind,
    leaks,
    recall_at,
    reciprocal_rank,
    score,
    summarize,
)

DIRECT = Question("P1", Kind.DIRECT, "ana", "¿?", (Expectation("A", "x", 2),))
MULTI = Question(
    "P2", Kind.MULTI, "ana", "¿?", (Expectation("A", "x", 1), Expectation("B", "y", None))
)
NONE = Question("P3", Kind.UNANSWERABLE, "ana", "¿?")
FORBIDDEN = Question("P4", Kind.FORBIDDEN, "ana", "¿?", forbidden=("S",))


class TestRecall:
    def test_document_level(self) -> None:
        assert recall_at(DIRECT, [Hit("Z"), Hit("A", (5,))], 10) == 1.0
        assert recall_at(DIRECT, [Hit("Z"), Hit("A", (5,))], 1) == 0.0

    def test_page_level_needs_the_page(self) -> None:
        assert recall_at(DIRECT, [Hit("A", (5,))], 10, by_page=True) == 0.0
        assert recall_at(DIRECT, [Hit("A", (2,))], 10, by_page=True) == 1.0
        assert recall_at(DIRECT, [Hit("A", (1, 2))], 10, by_page=True) == 1.0

    def test_word_documents_match_any_page(self) -> None:
        assert recall_at(MULTI, [Hit("B", (7,))], 10, by_page=True) == 0.5

    def test_counts_each_expected_document(self) -> None:
        assert recall_at(MULTI, [Hit("A", (1,)), Hit("B", (3,))], 10) == 1.0

    def test_unanswerable_has_no_recall(self) -> None:
        with pytest.raises(ValueError, match="sin respuesta"):
            recall_at(NONE, [], 10)


class TestRank:
    def test_first_relevant_position(self) -> None:
        assert reciprocal_rank(DIRECT, [Hit("Z"), Hit("Y"), Hit("A")]) == pytest.approx(1 / 3)
        assert reciprocal_rank(DIRECT, [Hit("A")]) == 1.0
        assert reciprocal_rank(DIRECT, [Hit("Z")]) == 0.0


class TestLeaks:
    def test_forbidden_documents_anywhere(self) -> None:
        assert leaks(FORBIDDEN, [Hit("A")] * 30 + [Hit("S", (1,))]) == {"S"}
        assert leaks(FORBIDDEN, [Hit("A")]) == frozenset()


class TestSummary:
    def test_targets_and_abstention(self) -> None:
        scores = [
            score(Outcome(DIRECT, (Hit("A", (2,)),), abstained=False)),
            score(Outcome(MULTI, (Hit("Z"), Hit("A", (1,))), abstained=True)),
            score(Outcome(NONE, (), abstained=True)),
            score(Outcome(FORBIDDEN, (Hit("S"),), abstained=False)),
        ]
        summary = summarize(scores)
        assert summary.questions == 4
        assert summary.recall == pytest.approx(0.75)
        assert summary.mrr == pytest.approx(0.75)
        assert summary.abstention == 0.5
        assert summary.false_abstention == 0.5
        assert summary.leaks == 1
        assert summary.failures() == [
            "recall 0.75 < 0.90",
            "abstention 0.50 < 0.90",
            "1 fuga(s) de documentos prohibidos",
        ]

    def test_perfect_run_has_no_failures(self) -> None:
        scores = [
            score(Outcome(DIRECT, (Hit("A", (2,)),), abstained=False)),
            score(Outcome(NONE, (), abstained=True)),
        ]
        assert summarize(scores).failures() == []
        assert set(by_kind(scores)) == {Kind.DIRECT, Kind.UNANSWERABLE}
