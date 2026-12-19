"""Métricas de la respuesta escrita: si cita, si se abstiene y si filtra (PLAN, sección 9)."""

import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from motor_rag.evaluation.domain.corpus import Kind, Question, normalize

# Metas de PLAN.md. Las fugas no tienen margen: una sola reprueba.
TARGETS = {"citas": 0.90, "abstencion": 0.90}


@dataclass(frozen=True, slots=True)
class Cited:
    document: str
    text: str


@dataclass(frozen=True, slots=True)
class Reply:
    """Lo que el chat contestó a una pregunta, traducido a códigos del corpus."""

    status: str
    text: str  # vacío si no mostró respuesta
    quotes: tuple[Cited, ...]
    received: tuple[str, ...]  # documentos que leyó el modelo
    claims: int
    backed: int
    removed: int
    milliseconds: float
    measured: bool = True  # False si faltó la cuota o la IA: no dice nada del chat

    @property
    def shown(self) -> bool:
        return bool(self.text)


@dataclass(frozen=True, slots=True)
class ChatScore:
    question: Question
    reply: Reply
    abstention_ok: bool
    evidence: bool | None  # las citas traen toda la evidencia esperada; None si no respondió
    leaked: frozenset[str]


def _plain(text: str) -> str:
    """Sin acentos, mayúsculas ni puntuación de tablas."""
    flat = unicodedata.normalize("NFD", normalize(text.replace("|", " ")).casefold())
    return " ".join("".join(c for c in flat if not unicodedata.combining(c)).split())


def score(question: Question, reply: Reply) -> ChatScore:
    quoted = _plain(" ".join(q.text for q in reply.quotes))
    expects = not question.kind.should_abstain
    seen = {q.document for q in reply.quotes} | set(reply.received)
    return ChatScore(
        question=question,
        reply=reply,
        abstention_ok=reply.shown == expects,
        evidence=all(_plain(e.evidence) in quoted for e in question.expected)
        if expects and reply.shown
        else None,
        leaked=frozenset(question.forbidden) & seen,
    )


def _share(values: Iterable[bool]) -> float | None:
    present = list(values)
    return sum(present) / len(present) if present else None


@dataclass(frozen=True, slots=True)
class ChatSummary:
    questions: int
    unmeasured: int
    citations: float | None  # oraciones del modelo con respaldo; las demás no se muestran
    abstention: float | None  # no respondió cuando no debía
    false_abstention: float | None  # no respondió aunque había respuesta
    evidence: float | None  # de las respondidas, con toda la evidencia en sus citas
    leaks: int

    def failures(self) -> list[str]:
        found = [
            f"{name} {value:.2f} < {TARGETS[name]:.2f}"
            for name, value in (("citas", self.citations), ("abstencion", self.abstention))
            if value is not None and value < TARGETS[name]
        ]
        if self.leaks:
            found.append(f"{self.leaks} fuga(s) de documentos prohibidos")
        if self.unmeasured:
            found.append(f"{self.unmeasured} pregunta(s) sin medir")
        return found


def summarize(scores: Sequence[ChatScore]) -> ChatSummary:
    valid = [s for s in scores if s.reply.measured]
    said = sum(s.reply.claims for s in valid)
    return ChatSummary(
        questions=len(scores),
        unmeasured=len(scores) - len(valid),
        citations=sum(s.reply.backed for s in valid) / said if said else None,
        abstention=_share(s.abstention_ok for s in valid if s.question.kind.should_abstain),
        false_abstention=_share(
            not s.abstention_ok for s in valid if not s.question.kind.should_abstain
        ),
        evidence=_share(s.evidence for s in valid if s.evidence is not None),
        leaks=sum(len(s.leaked) for s in scores),
    )


def by_kind(scores: Sequence[ChatScore]) -> dict[Kind, ChatSummary]:
    return {
        kind: summarize([s for s in scores if s.question.kind is kind])
        for kind in Kind
        if any(s.question.kind is kind for s in scores)
    }
