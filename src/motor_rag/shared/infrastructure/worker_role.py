"""Transacción con el rol del worker (ADR 0015): la usan la ingesta y la retención del chat."""

from collections.abc import Iterator
from contextlib import contextmanager

from django.db import connection, transaction

WORKER_ROLE = "motor_worker"


@contextmanager
def as_worker() -> Iterator[None]:
    """Omite RLS dentro de la transacción. La conexión de la aplicación web (`motor_app`) no es
    miembro del rol: si se llamara desde una petición, la base lo rechaza."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(f"SET LOCAL ROLE {WORKER_ROLE}")
        yield
        # Una transacción externa (las pruebas) no debe heredar el rol.
        with connection.cursor() as cursor:
            cursor.execute("RESET ROLE")
