"""Corre las preguntas de referencia contra la búsqueda real y la califica (PLAN, fase 6).

Cada pregunta se hace como la persona que la escribe: con su alcance, sus departamentos
y sus accesos compartidos. Así se miden a la vez la calidad y las fugas.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from motor_rag.evaluation.application.ports import Found, Searcher
from motor_rag.evaluation.domain.corpus import CorpusError, Kind, Organization, Question
from motor_rag.evaluation.domain.metrics import (
    Outcome,
    Score,
    Summary,
    by_kind,
    percentile,
    score,
    summarize,
)

TOP_K = 10


def no_results(found: Found) -> bool:
    """Línea base: la búsqueda solo «se abstiene» si no devuelve nada."""
    return not found.hits


def search_says(found: Found) -> bool:
    """Lo que muestra la pantalla: no hay resultados o la neurona de abstención lo indica."""
    return not found.hits or found.no_clear_answer


@dataclass(frozen=True, slots=True)
class Record:
    question: Question
    found: Found
    abstained: bool
    score: Score


@dataclass(frozen=True, slots=True)
class Latency:
    p50: float
    p95: float
    slowest: float


@dataclass(frozen=True, slots=True)
class Evaluation:
    records: tuple[Record, ...]
    summary: Summary
    kinds: dict[Kind, Summary]
    latency: Latency
    degraded: int  # preguntas en las que faltó la IA: sus números no valen como medida

    def worst(self, count: int = 10) -> list[Record]:
        """Las preguntas con respuesta donde peor le fue, para ver qué falla."""
        answerable = [r for r in self.records if r.score.reciprocal_rank is not None]
        return sorted(answerable, key=lambda r: (r.score.reciprocal_rank, r.question.id))[:count]


def evaluate(
    organization: Organization,
    questions: Sequence[Question],
    *,
    searcher: Searcher,
    abstains: Callable[[Found], bool] = search_says,
    limit: int = TOP_K,
) -> Evaluation:
    if not questions:
        raise CorpusError("No hay preguntas que evaluar.")
    records = []
    for question in questions:
        person = organization.person(question.asker)
        if person is None:
            raise CorpusError(f"{question.id}: «{question.asker}» no está en la organización")
        found = searcher.ask(person.email, question.text, limit=limit)
        abstained = abstains(found)
        result = score(Outcome(question, found.hits, abstained), k=limit)
        records.append(Record(question, found, abstained, result))
    scores = [record.score for record in records]
    times = [record.found.milliseconds for record in records]
    return Evaluation(
        records=tuple(records),
        summary=summarize(scores),
        kinds=by_kind(scores),
        latency=Latency(percentile(times, 0.5), percentile(times, 0.95), max(times)),
        degraded=sum(1 for record in records if record.found.degradation),
    )
