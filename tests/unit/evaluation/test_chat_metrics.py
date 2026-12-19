"""Citas, abstención, evidencia y fugas de la respuesta escrita, con respuestas inventadas."""

from dataclasses import replace

import pytest

from motor_rag.evaluation.domain.chat_metrics import Cited, Reply, score, summarize
from motor_rag.evaluation.domain.corpus import Expectation, Kind, Question

DIRECT = Question("P1", Kind.DIRECT, "ana", "¿?", (Expectation("A", "Son 16 días", 2),))
NONE = Question("P3", Kind.UNANSWERABLE, "ana", "¿?")
FORBIDDEN = Question("P4", Kind.FORBIDDEN, "ana", "¿?", forbidden=("S",))

GOOD = Reply("answered", "Tienes 16.[1]", (Cited("A", "| son 16  DIAS |"),), ("A", "B"), 1, 1, 0, 9)
SILENT = Reply("no_evidence", "", (), ("A",), 0, 0, 0, 9)


def test_a_perfect_run_meets_the_targets() -> None:
    summary = summarize([score(DIRECT, GOOD), score(NONE, SILENT), score(FORBIDDEN, SILENT)])
    assert (summary.citations, summary.abstention, summary.evidence) == (1.0, 1.0, 1.0)
    assert (summary.false_abstention, summary.leaks, summary.failures()) == (0.0, 0, [])


def test_each_failure_is_named() -> None:
    weak = replace(GOOD, claims=4, backed=2, removed=2, quotes=(Cited("B", "otra"),))
    summary = summarize([score(DIRECT, weak), score(NONE, GOOD), score(DIRECT, SILENT)])
    assert summary.citations == pytest.approx(3 / 5)
    assert (summary.abstention, summary.false_abstention, summary.evidence) == (0.0, 0.5, 0.0)
    assert len(summary.failures()) == 2


def test_a_forbidden_document_is_a_leak_even_if_only_the_model_read_it() -> None:
    read = replace(SILENT, received=("A", "S"))
    assert score(FORBIDDEN, read).leaked == {"S"}
    assert summarize([score(FORBIDDEN, read)]).failures() == ["1 fuga(s) de documentos prohibidos"]


def test_without_quota_nothing_is_measured() -> None:
    limited = replace(SILENT, status="limited", measured=False)
    summary = summarize([score(NONE, limited), score(DIRECT, GOOD)])
    assert (summary.unmeasured, summary.abstention) == (1, None)
    assert summary.failures() == ["1 pregunta(s) sin medir"]
