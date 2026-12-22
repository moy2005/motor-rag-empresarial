"""Escribir una respuesta con el modelo, en tres pasos (ADR 0023).

`start` y `finish` usan la base; `read`, que tarda segundos, no. Así la pantalla puede mostrar
el avance mientras `read` corre en otro hilo, sin ocupar una conexión.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from motor_rag.access.api import acting_as
from motor_rag.ai.api import (
    AIError,
    AIQuotaExceededError,
    CallLedger,
    ChatProvider,
    ChatRequest,
    DailyLimitError,
    FinishReason,
    Purpose,
    Usage,
    worst_case,
)
from motor_rag.chat.application.ask import section_of
from motor_rag.chat.application.ground import Grounded, ground
from motor_rag.chat.application.ports import (
    Embedder,
    NewRun,
    SourceGoneError,
    WritingJob,
    WritingStore,
)
from motor_rag.chat.domain.conversation import (
    STALE_AFTER,
    AlreadyWritingError,
    DailyAnswersSpentError,
    Status,
)
from motor_rag.chat.domain.prompts import ANSWER, Source, answer_request, gives_orders
from motor_rag.chat.domain.written import Block, blocks, is_not_found, normalize, preview
from motor_rag.retrieval.api import Passage
from motor_rag.shared.domain.errors import NotFoundError

MAX_TOKENS = 1024  # la respuesta usa unos 60; el resto es para que el modelo razone
TEMPERATURE = 0.2
# Otra versión con la misma temperatura saldría casi igual.
TEMPERATURE_AGAIN = 0.7
DEADLINE_SECONDS = 60


@dataclass(frozen=True, slots=True)
class Tools:
    store: WritingStore
    ledger: CallLedger
    provider: ChatProvider
    embedder: Embedder
    # Los pasajes que esa persona puede leer sobre una pregunta, en esos departamentos.
    find: Callable[[UUID, str, frozenset[UUID]], tuple[Passage, ...]]
    # Departamentos cuyo texto no va al modelo (ADR 0030). Se consulta en cada respuesta.
    blocked: Callable[[], frozenset[UUID]] = frozenset


def request_writing(tools: Tools, user_id: UUID, question_id: UUID, now: datetime) -> UUID:
    """Aparta el lugar de la respuesta. Si ya se está escribiendo la de esa pregunta, es esa."""
    with acting_as(user_id):
        current = tools.store.writing_now(user_id, now - STALE_AFTER)
        if current is not None:
            if current[1] == question_id:
                return current[0]
            raise AlreadyWritingError
        if tools.ledger.answers_left(user_id) <= 0:
            raise DailyAnswersSpentError
        message_id = tools.store.request_written(question_id)
    if message_id is None:
        raise NotFoundError
    return message_id


class Writer:
    """Escribe una respuesta pedida. Cada paso se llama una vez y en orden."""

    def __init__(self, tools: Tools, user_id: UUID, message_id: UUID) -> None:
        self._tools = tools
        self._user_id = user_id
        self._message_id = message_id
        self._job: WritingJob | None = None
        self._passages: tuple[Passage, ...] = ()
        self._request: ChatRequest | None = None
        self._call: UUID | None = None
        self._usage = Usage()
        self._raw = ""
        self._stopped = False
        self._error: AIError | None = None
        self._finish: FinishReason | None = None
        self._first_ms: int | None = None
        self._duration_ms = 0
        self.removed = 0  # oraciones sin respaldo que no se muestran

    def start(self, now: datetime) -> bool:
        """Busca los pasajes y aparta la cuota. False si no hay nada que escribir: ya la
        escribe alguien más, no hay pasajes o se acabó el límite."""
        with acting_as(self._user_id):
            self._job = self._tools.store.claim_written(self._message_id, now - STALE_AFTER)
        if self._job is None:
            return False
        try:
            found = self._tools.find(self._user_id, self._job.question, self._job.department_ids)
            blocked = self._tools.blocked()
            allowed = [p for p in found if p.department_id not in blocked]
            if found and not allowed:
                self._save(Status.BLOCKED)
                return False
            self._passages = tuple(
                p for p in allowed if not gives_orders(p.title, *p.heading_path, p.content)
            )
            if not self._passages:
                self._save(Status.NO_EVIDENCE)
                return False
            sources = [Source(p.title, section_of(p), p.content) for p in self._passages]
            self._request = ChatRequest(
                ANSWER.system,
                answer_request(self._job.question, sources),
                max_tokens=MAX_TOKENS,
                temperature=TEMPERATURE_AGAIN if self._job.again else TEMPERATURE,
            )
            model = self._tools.provider.model
            self._call = self._tools.ledger.reserve(
                self._user_id, Purpose.ANSWER, model, worst_case(model, self._request)
            )
        except DailyLimitError:
            self._save(Status.LIMITED)
            return False
        except Exception:
            self._save(Status.FAILED)
            raise
        return True

    def read(self, stop: threading.Event) -> None:
        """Recibe el texto hasta que termine, falle o `stop` se active. No usa la base."""
        if self._request is None:
            return
        began = time.monotonic()
        try:
            stream = self._tools.provider.stream(self._request)
            try:
                for piece in stream:
                    if piece and self._first_ms is None:
                        self._first_ms = round((time.monotonic() - began) * 1000)
                    self._raw += piece
                    if stop.is_set() or time.monotonic() - began > DEADLINE_SECONDS:
                        self._stopped = True
                        break
            finally:
                stream.close()
                self._usage = stream.usage
                self._finish = stream.finish_reason
        except AIError as error:
            self._error = error
        finally:
            self._duration_ms = round((time.monotonic() - began) * 1000)

    @property
    def first_ms(self) -> int | None:
        """Lo que tardó el modelo en mandar el primer texto."""
        return self._first_ms

    def so_far(self) -> tuple[Block, ...]:
        """Lo que ya se puede mostrar, todavía sin comprobar y por eso sin citas."""
        return blocks(preview(self._raw))

    def finish(self) -> None:
        """Comprueba el texto, lo guarda y anota el gasto real."""
        if self._call is not None:
            self._tools.ledger.settle(self._call, self._usage)
        try:
            status, grounded = self._outcome()
        except Exception:
            self._save(Status.FAILED)
            raise
        try:
            self._save(status, grounded)
        except SourceGoneError:
            # Perdió el acceso a una fuente mientras se escribía.
            self._save(Status.UNVERIFIED)

    def _outcome(self) -> tuple[Status, Grounded | None]:
        if self._error is not None:
            spent = isinstance(self._error, AIQuotaExceededError)
            return Status.LIMITED if spent else Status.FAILED, None
        cut = self._stopped or self._finish is not FinishReason.STOP
        if not cut and is_not_found(self._raw):
            return Status.NO_EVIDENCE, None
        question = self._job.question if self._job else ""
        grounded = ground(normalize(self._raw), question, self._passages, self._tools.embedder)
        self.removed = grounded.removed if grounded else 0
        if cut:
            return Status.INTERRUPTED, grounded
        return (Status.ANSWERED if grounded else Status.UNVERIFIED), grounded

    def _save(self, status: Status, grounded: Grounded | None = None) -> None:
        run = (
            NewRun(
                call_id=self._call,
                prompt=ANSWER.name,
                finish_reason=self._finish.value if self._finish else "",
                first_text_ms=self._first_ms,
                duration_ms=self._duration_ms,
            )
            if self._call is not None
            else None
        )
        # Sin citas comprobadas no se guarda el texto: no habría con qué volver a comprobar
        # el acceso al abrir la conversación.
        with acting_as(self._user_id):
            self._tools.store.finish_written(
                self._message_id,
                status,
                grounded.text if grounded else "",
                grounded.citations if grounded else (),
                run,
            )
