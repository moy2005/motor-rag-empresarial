"""Votos de la búsqueda (ADR 0025).

Las búsquedas no se guardan. Sus señales viajan firmadas en la página y solo llegan a la base
si la persona vota: así nadie puede inventarlas y quien no vota no deja rastro.
"""

from datetime import timedelta
from uuid import UUID

from django.core import signing

from motor_rag.retrieval.infrastructure.models import SearchFeedback
from motor_rag.shared.domain.ids import uuid7

SALT = "retrieval.search-feedback"
VALID_FOR = timedelta(days=1)


def ticket(user_id: UUID, signals: dict[str, float | int | bool], embedding_model: str) -> str:
    data = {"id": str(uuid7()), "user": str(user_id), "model": embedding_model, "signals": signals}
    return signing.dumps(data, salt=SALT, compress=True)


def redeem(user_id: UUID, signed: str, *, helpful: bool) -> bool:
    """Guarda el voto, o lo cambia si ya había uno de esa búsqueda. False si el comprobante
    venció, se alteró o es de otra persona."""
    try:
        data = signing.loads(signed, salt=SALT, max_age=VALID_FOR)
    except signing.BadSignature:
        return False
    if data["user"] != str(user_id):
        return False
    SearchFeedback.objects.update_or_create(
        id=UUID(data["id"]),
        defaults={"helpful": helpful},
        create_defaults={
            "helpful": helpful,
            "user_id": user_id,
            "embedding_model": data["model"],
            "signals": data["signals"],
        },
    )
    return True
