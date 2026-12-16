"""Segunda barrera (ADR 0010): fija la persona en la transacción para Row-Level Security."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from django.db import connection, transaction

SETTING = "app.user_id"


def _set(value: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, true)", [SETTING, value])


@contextmanager
def acting_as(user_id: UUID) -> Iterator[None]:
    """Abre una transacción en la que la base solo deja ver lo que `user_id` puede leer.

    El valor dura hasta el final de la transacción (`SET LOCAL`); al salir se borra,
    para que una transacción externa no lo herede.
    """
    with transaction.atomic():
        _set(str(user_id))
        try:
            yield
        finally:
            _set("")


def current_user_id() -> UUID | None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT app_current_user()")
        row = cursor.fetchone()
    return row[0] if row else None
