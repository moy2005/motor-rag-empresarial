"""Métricas de la evaluación: cuánto encuentra la búsqueda y si alguna vez filtra.

Funciones puras. Un resultado se compara con las preguntas de referencia por código de
documento y página, no por identificadores de la base: así el corpus sirve en cualquier carga.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from motor_rag.evaluation.domain.corpus import Kind, Question

# Metas de PLAN.md, fase 6. Las fugas no tienen margen: una sola reprueba.
TARGETS = {"recall": 0.90, "mrr": 0.70, "abstention": 0.90}


@dataclass(frozen=True, slots=True)
class Hit:
    """Un resultado de la búsqueda, en orden: el documento y sus páginas, si se saben.

    Un pasaje puede cruzar de una página a otra: sirve si alguna es la esperada.
    """

    document: str
    pages: tuple[int, ...] = ()


def _relevant(question: Question, hit: Hit, *, by_page: bool) -> bool:
    for item in question.expected:
        if item.document != hit.document:
            continue
        # En Word la página depende de quién lo dibuje: ahí basta con el documento.
        if not by_page or item.page is None or item.page in hit.pages:
            return True
    return False


def recall_at(question: Question, hits: Sequence[Hit], k: int, *, by_page: bool = False) -> float:
    """Parte de lo esperado que aparece entre los primeros `k` resultados."""
    if not question.expected:
        raise ValueError("Una pregunta sin respuesta no tiene recall.")
    top = hits[:k]
    found = 0
    for item in question.expected:
        single = Question(question.id, question.kind, question.asker, question.text, (item,))
        if any(_relevant(single, hit, by_page=by_page) for hit in top):
            found += 1
    return found / len(question.expected)


def reciprocal_rank(question: Question, hits: Sequence[Hit], *, by_page: bool = False) -> float:
    """1 si el primer resultado sirve, 1/2 si es el segundo, y así; 0 si ninguno."""
    for position, hit in enumerate(hits, start=1):
        if _relevant(question, hit, by_page=by_page):
            return 1 / position
    return 0.0


def leaks(question: Question, hits: Iterable[Hit]) -> frozenset[str]:
    """Documentos prohibidos para quien pregunta que aun así salieron, en cualquier posición."""
    return frozenset(hit.document for hit in hits) & frozenset(question.forbidden)


@dataclass(frozen=True, slots=True)
class Outcome:
    """Lo que hizo el sistema con una pregunta."""

    question: Question
    hits: tuple[Hit, ...]
    abstained: bool


@dataclass(frozen=True, slots=True)
class Score:
    question_id: str
    kind: Kind
    recall: float | None  # documento correcto entre los 10 primeros
    page_recall: float | None  # y además en la página correcta
    reciprocal_rank: float | None
    leaked: frozenset[str]
    abstention_ok: bool


def score(outcome: Outcome, k: int = 10) -> Score:
    question, hits = outcome.question, outcome.hits
    answerable = not question.kind.should_abstain
    return Score(
        question_id=question.id,
        kind=question.kind,
        recall=recall_at(question, hits, k) if answerable else None,
        page_recall=recall_at(question, hits, k, by_page=True) if answerable else None,
        reciprocal_rank=reciprocal_rank(question, hits) if answerable else None,
        leaked=leaks(question, hits),
        abstention_ok=outcome.abstained == question.kind.should_abstain,
    )


def _mean(values: Iterable[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return sum(present) / len(present) if present else None


@dataclass(frozen=True, slots=True)
class Summary:
    questions: int
    recall: float | None
    page_recall: float | None
    mrr: float | None
    abstention: float | None  # acierto al abstenerse cuando no hay respuesta
    false_abstention: float | None  # se abstuvo aunque había respuesta
    leaks: int

    def failures(self) -> list[str]:
        """Metas que no se cumplen, en español, para el reporte."""
        found = []
        checks = (("recall", self.recall), ("mrr", self.mrr), ("abstention", self.abstention))
        for name, value in checks:
            if value is not None and value < TARGETS[name]:
                found.append(f"{name} {value:.2f} < {TARGETS[name]:.2f}")
        if self.leaks:
            found.append(f"{self.leaks} fuga(s) de documentos prohibidos")
        return found


def summarize(scores: Sequence[Score]) -> Summary:
    answerable = [s for s in scores if not s.kind.should_abstain]
    abstain = [s for s in scores if s.kind.should_abstain]
    return Summary(
        questions=len(scores),
        recall=_mean(s.recall for s in answerable),
        page_recall=_mean(s.page_recall for s in answerable),
        mrr=_mean(s.reciprocal_rank for s in answerable),
        abstention=_mean(float(s.abstention_ok) for s in abstain),
        false_abstention=_mean(float(not s.abstention_ok) for s in answerable),
        leaks=sum(len(s.leaked) for s in scores),
    )


def percentile(values: Sequence[float], share: float) -> float:
    """Percentil por rango más cercano: el p95 es un valor que de verdad ocurrió."""
    if not values:
        raise ValueError("Sin tiempos no hay percentil.")
    if not 0 < share <= 1:
        raise ValueError("El percentil va de 0 (excluido) a 1.")
    ordered = sorted(values)
    return ordered[max(1, math.ceil(len(ordered) * share)) - 1]


def by_kind(scores: Sequence[Score]) -> dict[Kind, Summary]:
    """El mismo resumen por tipo de pregunta, para ver dónde falla."""
    return {
        kind: summarize([s for s in scores if s.kind is kind])
        for kind in Kind
        if any(s.kind is kind for s in scores)
    }
