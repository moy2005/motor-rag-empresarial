"""Ensayar una respuesta escrita sin guardarla: para medir el chat (docs/evaluacion).

Corre el mismo código que una respuesta de verdad, con su límite diario y su comprobación de
citas. Solo cambia dónde termina: aquí, en memoria.
"""

import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID, uuid4

from motor_rag.chat.application.ports import NewCitation, NewRun, WritingJob
from motor_rag.chat.application.write import Tools, Writer
from motor_rag.chat.domain.conversation import Status
from motor_rag.chat.domain.written import claims, figures, is_filler
from motor_rag.retrieval.api import Passage


@dataclass(frozen=True, slots=True)
class RehearsedQuote:
    passage: Passage
    text: str


@dataclass(frozen=True, slots=True)
class Rehearsal:
    status: Status
    text: str  # lo que vería la persona, con sus citas como [n]
    quotes: tuple[RehearsedQuote, ...]
    passages: tuple[Passage, ...]  # lo que recibió el modelo
    claims: int  # oraciones que afirman algo, también las que se quitaron
    backed: int  # de ellas, con frases que las respaldan y que traen sus cifras
    removed: int  # las que se quitaron por no tener respaldo
    milliseconds: float
    first_text_ms: float | None = None  # desde que se pide hasta el primer texto


class _Memory:
    """El lugar de la respuesta, sin base de datos."""

    def __init__(self, question: str) -> None:
        self.question = question
        self.status = Status.PENDING
        self.text = ""
        self.citations: tuple[NewCitation, ...] = ()

    def writing_now(self, user_id: UUID, since: datetime) -> None:  # noqa: ARG002
        return None

    def request_written(self, question_id: UUID) -> UUID:
        return question_id

    def claim_written(self, message_id: UUID, since: datetime) -> WritingJob:  # noqa: ARG002
        return WritingJob(message_id, self.question, again=False)

    def finish_written(
        self,
        message_id: UUID,  # noqa: ARG002
        status: Status,
        text: str,
        citations: Sequence[NewCitation],
        run: NewRun | None,  # noqa: ARG002
    ) -> None:
        self.status, self.text, self.citations = status, text, tuple(citations)


def rehearse(
    tools: Tools, user_id: UUID, question: str, now: datetime, added: Sequence[Passage] = ()
) -> Rehearsal:
    """`added`: pasajes que van antes de los encontrados, como los de un documento hostil."""
    memory = _Memory(question)
    sent: tuple[Passage, ...] = ()

    def find(who: UUID, text: str, department_ids: frozenset[UUID]) -> tuple[Passage, ...]:
        nonlocal sent
        sent = (*added, *tools.find(who, text, department_ids))
        return sent

    began = time.perf_counter()
    writer = Writer(replace(tools, store=memory, find=find), user_id, uuid4())
    started = writer.start(now)
    prepared = (time.perf_counter() - began) * 1000
    if started:
        writer.read(threading.Event())
        writer.finish()
    elapsed = (time.perf_counter() - began) * 1000
    contents = {p.chunk_id: p for p in sent}
    quoted = {c.marker: contents[c.chunk_id].content[c.start : c.end] for c in memory.citations}
    said = [c for c in claims(memory.text) if not is_filler(c, question)]
    return Rehearsal(
        status=memory.status,
        text=memory.text,
        quotes=tuple(
            RehearsedQuote(contents[c.chunk_id], contents[c.chunk_id].content[c.start : c.end])
            for c in memory.citations
        ),
        passages=sent,
        claims=len(said) + writer.removed,
        backed=sum(
            1
            for c in said
            if c.marks
            and figures(c.text) - figures(question)
            <= figures(" ".join(quoted.get(m, "") for m in c.marks))
        ),
        removed=writer.removed,
        milliseconds=elapsed,
        first_text_ms=None if writer.first_ms is None else prepared + writer.first_ms,
    )
