"""Mide cuánto tarda cada pantalla y sus consultas con la base de carga (infra/postgres/carga/).

Pide las páginas de verdad, con sesión, permisos y RLS, sin red ni navegador. Solo las abre: no
cambia nada más que la sesión de medir, que se borra al terminar.
"""

import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connection
from django.test import Client, override_settings

from motor_rag.evaluation.domain.metrics import percentile

UUID = r"[0-9a-f]{8}-[0-9a-f-]{27}"
READER, MANAGER, ADMIN = "carga-cinco@carga.test", "carga-sube@carga.test", "carga-admin@carga.test"
# (persona, dirección, de qué página sale el enlace: la dirección es entonces un patrón)
SCREENS = (
    (READER, "/biblioteca/", ""),
    (READER, "/biblioteca/?q=sint%C3%A9tico", ""),
    (READER, rf"/biblioteca/{UUID}/", "/biblioteca/"),
    (READER, "/buscar/?q=contrato+vacaciones", ""),
    (READER, "/preguntar/", ""),
    (READER, rf"/preguntar/{UUID}/", "/preguntar/"),
    (MANAGER, "/biblioteca/", ""),
    (MANAGER, rf"/biblioteca/{UUID}/", "/biblioteca/"),
    (ADMIN, "/gestion/personas/", ""),
    (ADMIN, "/gestion/departamentos/", ""),
    (ADMIN, rf"/gestion/departamentos/{UUID}/", "/gestion/departamentos/"),
    (ADMIN, "/gestion/bitacora/", ""),
    (ADMIN, "/gestion/uso/?dias=90", ""),
    (ADMIN, "/gestion/calidad/?dias=90", ""),
    (ADMIN, "/gestion/operacion/", ""),
)
GOAL_MS = 500
# Sin la lista de archivos con hash, que solo existe en la imagen de producción.
PLAIN_FILES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


class _Queries:
    def __init__(self) -> None:
        self.times: list[tuple[float, str]] = []

    def __call__(self, execute: Any, sql: Any, params: Any, many: bool, context: Any) -> Any:
        started = time.perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            self.times.append(((time.perf_counter() - started) * 1000, str(sql)))


@contextmanager
def _signed_in(email: str) -> Iterator[Client]:
    person = get_user_model().objects.filter(email=email).first()
    if person is None:
        raise CommandError(f"Falta {email}: ¿se ejecutaron generar.sql y actividad.sql?")
    client = Client(SERVER_NAME="localhost")
    client.force_login(person)
    try:
        yield client
    finally:
        client.logout()


class Command(BaseCommand):
    help = "Mide el p95 de cada pantalla en la base de carga, y su consulta más lenta."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--veces", type=int, default=8, help="Por pantalla.")
        parser.add_argument("--sql", action="store_true", help="Muestra la consulta más lenta.")

    def handle(self, *_args: Any, **options: Any) -> None:
        if connection.settings_dict["NAME"] != "motor_rag_carga":
            raise CommandError("Solo en la base de carga: ver docs/operacion/carga.md.")
        # Como en producción: con depuración, Django guarda cada consulta y tarda más.
        with override_settings(DEBUG=False, ALLOWED_HOSTS=["localhost"], STORAGES=PLAIN_FILES):
            self._measure(options["veces"], show_sql=options["sql"])

    def _measure(self, repeats: int, *, show_sql: bool) -> None:
        slow = 0
        self.stdout.write("  p50    p95  consultas  la más lenta   HTML   pantalla")
        for email, target, source in SCREENS:
            with _signed_in(email) as client:
                path = self._resolve(client, target, source)
                times: list[float] = []
                client.get(path)  # calienta la caché de la base
                for _ in range(repeats):
                    queries = _Queries()
                    started = time.perf_counter()
                    with connection.execute_wrapper(queries):
                        response = client.get(path)
                    times.append((time.perf_counter() - started) * 1000)
                if response.status_code != 200:
                    raise CommandError(f"{path} respondió {response.status_code}.")
            worst_ms, worst_sql = max(queries.times)
            p95 = percentile(times, 0.95)
            slow += p95 >= GOAL_MS
            line = (
                f"{percentile(times, 0.5):5.0f}  {p95:5.0f}  {len(queries.times):9}  "
                f"{worst_ms:9.0f} ms  {len(response.content) / 1024:4.0f} K  "
                f"{email.split('@')[0]} {re.sub(UUID, '…', path)}"
            )
            self.stdout.write(self.style.ERROR(line) if p95 >= GOAL_MS else line)
            if show_sql:
                self.stdout.write(f"       {worst_sql}")
        self.stdout.write(f"\nPantallas de {GOAL_MS} ms o más: {slow} de {len(SCREENS)}")

    def _resolve(self, client: Client, target: str, source: str) -> str:
        if not source:
            return target
        found = re.search(rf'"({target})"', client.get(source).content.decode())
        if found is None:
            raise CommandError(f"{source} no tiene ningún enlace a {target}.")
        return found[1]
