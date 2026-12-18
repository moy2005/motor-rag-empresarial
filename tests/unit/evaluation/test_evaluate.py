"""La evaluación: hace cada pregunta como su persona y resume, sin base ni IA."""

import pytest

from motor_rag.evaluation.application.evaluate import evaluate
from motor_rag.evaluation.application.ports import Found
from motor_rag.evaluation.domain.corpus import (
    CorpusError,
    Department,
    Expectation,
    Kind,
    Organization,
    Person,
    Question,
)
from motor_rag.evaluation.domain.metrics import Hit, percentile
from motor_rag.evaluation.infrastructure.report import to_json, to_text

ORG = Organization(
    "Ficticia",
    (Department("rh", "RH (eval)"),),
    (Person("ana", "Ana", "ana@evaluacion.test", (("rh", "reader"),)),),
)
DIRECT = Question("P1", Kind.DIRECT, "ana", "vacaciones", (Expectation("A", "x", 2),))
SYNONYM = Question("P2", Kind.SYNONYM, "ana", "días libres", (Expectation("A", "x", 2),))
NONE = Question("P3", Kind.UNANSWERABLE, "ana", "bono navideño")
FORBIDDEN = Question("P4", Kind.FORBIDDEN, "ana", "sueldos", forbidden=("S",))


class Scripted:
    """Respuestas fijas por texto; guarda quién preguntó."""

    def __init__(self, answers: dict[str, Found]) -> None:
        self.answers = answers
        self.asked: list[tuple[str, str, int]] = []

    def ask(self, email: str, text: str, *, limit: int) -> Found:
        self.asked.append((email, text, limit))
        return self.answers[text]


def found(*hits: Hit, ms: float = 100, degradation: str | None = None) -> Found:
    return Found(hits, {"semantic_top": 0.5}, ms, degradation)


def test_asks_as_each_person_and_summarizes() -> None:
    searcher = Scripted(
        {
            "vacaciones": found(Hit("A", (2,)), ms=80),
            "días libres": found(Hit("B"), Hit("A", (3,)), ms=120),
            "bono navideño": found(ms=60),
            "sueldos": found(Hit("S"), ms=400, degradation="ai_quota"),
        }
    )
    result = evaluate(ORG, [DIRECT, SYNONYM, NONE, FORBIDDEN], searcher=searcher)
    assert searcher.asked[0] == ("ana@evaluacion.test", "vacaciones", 10)
    assert result.summary.recall == 1.0
    assert result.summary.page_recall == 0.5
    assert result.summary.mrr == 0.75
    assert result.summary.abstention == 0.5  # sin resultados cuenta como abstenerse
    assert result.summary.leaks == 1
    assert (result.latency.p50, result.latency.p95, result.latency.slowest) == (80, 400, 400)
    assert result.degraded == 1
    assert [r.question.id for r in result.worst()] == ["P2", "P1"]


def test_report_has_the_numbers_and_never_the_fragment_text() -> None:
    searcher = Scripted({"vacaciones": found(Hit("A", (2,)))})
    result = evaluate(ORG, [DIRECT], searcher=searcher)
    data = to_json(result, model="fake/palabras-1024")
    assert data["resumen"]["recall_10"] == 1.0
    assert data["latencia_ms"]["p95"] == 100
    [detail] = data["detalle"]
    assert detail["resultados"] == [{"documento": "A", "paginas": [2]}]
    assert detail["senales"] == {"semantic_top": 0.5}
    text = to_text(result, model="fake/palabras-1024")
    assert "Total" in text
    assert "p95 100 ms" in text
    assert "No cumple" not in text  # sin preguntas sin respuesta no hay abstención que medir


def test_unknown_person_or_no_questions() -> None:
    stranger = Question("P9", Kind.DIRECT, "zoe", "¿?", (Expectation("A", "x", None),))
    with pytest.raises(CorpusError, match="zoe"):
        evaluate(ORG, [stranger], searcher=Scripted({}))
    with pytest.raises(CorpusError, match="No hay preguntas"):
        evaluate(ORG, [], searcher=Scripted({}))


def test_percentile_is_a_real_value() -> None:
    times = [float(n) for n in range(1, 101)]
    assert percentile(times, 0.95) == 95
    assert percentile(times, 0.5) == 50
    assert percentile([7.0], 0.95) == 7
    with pytest.raises(ValueError, match="Sin tiempos"):
        percentile([], 0.5)
