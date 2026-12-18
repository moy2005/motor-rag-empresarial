"""Segunda barrera (ADR 0010): fija la persona en la transacción para Row-Level Security."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from django.db import connection, transaction

SETTING = "app.user_id"


def _set(value: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, true)", [SETTING, value])


def _jit(enabled: bool) -> None:
    """Sin JIT mientras se actúa como una persona (ADR 0019).

    Las políticas de RLS agregan cientos de subconsultas. PostgreSQL sobreestima su costo y
    decide compilarlas con JIT: con 100,000 fragmentos, compilar tomaba 7.5 s de una búsqueda
    de 7.8 s. Sin JIT, la misma consulta tarda unos 300 ms.
    """
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL jit TO " + ("DEFAULT" if enabled else "off"))


@contextmanager
def acting_as(user_id: UUID) -> Iterator[None]:
    """Abre una transacción en la que la base solo deja ver lo que `user_id` puede leer.

    El valor dura hasta el final de la transacción (`SET LOCAL`); al salir se borra,
    para que una transacción externa no lo herede.
    """
    with transaction.atomic():
        _set(str(user_id))
        _jit(enabled=False)
        try:
            yield
        finally:
            _set("")
            _jit(enabled=True)


def current_user_id() -> UUID | None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT app_current_user()")
        row = cursor.fetchone()
    return row[0] if row else None
