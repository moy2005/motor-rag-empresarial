"""«¿Te sirvió?»: lo que la persona opina de una respuesta (ADR 0025)."""

from dataclasses import dataclass
from enum import StrEnum

MAX_COMMENT = 500


class Reason(StrEnum):
    """Por qué no sirvió."""

    OFF_TOPIC = "off_topic"  # no responde lo que se preguntó
    INCOMPLETE = "incomplete"
    WRONG = "wrong"  # el dato está mal o ya cambió
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Vote:
    helpful: bool
    reason: Reason | None = None
    comment: str = ""

    @property
    def explained(self) -> bool:
        return self.reason is not None or bool(self.comment)


def vote_of(*, helpful: bool, reason: Reason | None = None, comment: str = "") -> Vote:
    """El motivo solo cuenta si no sirvió. Un comentario sin motivo es «otra cosa»."""
    text = " ".join(comment.split())[:MAX_COMMENT]
    if helpful:
        return Vote(True)
    return Vote(False, reason or (Reason.OTHER if text else None), text)


def unanswerable(helpful: bool, reason: Reason | None) -> bool | None:
    """Lo que un voto enseña a la neurona de abstención (ADR 0031). «Sí» dice que había
    respuesta; «no responde lo que pregunté», que no la había. Los demás «no» no dicen nada:
    la respuesta existía, pero estaba incompleta o mal."""
    if helpful:
        return False
    return True if reason is Reason.OFF_TOPIC else None
