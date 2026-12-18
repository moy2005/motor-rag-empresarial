"""Mide cuánto tarda la búsqueda con la base de carga (infra/postgres/carga/).

Usa la búsqueda real, con RLS y con el rol de la aplicación. Con la IA simulada mide solo la
aplicación y la base; el tiempo de Cloudflare se suma aparte.
"""

import random
import time
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connection

from motor_rag.evaluation.domain.metrics import percentile
from motor_rag.identity.api import user_id_by_email
from motor_rag.retrieval.api import search

PEOPLE = ("carga-uno@carga.test", "carga-cinco@carga.test", "carga-acceso@carga.test")
# Preguntas como las de una oficina: frases, palabras sueltas muy comunes y raras, y códigos.
WORDS = (
    "vacaciones",
    "antigüedad",
    "finiquito",
    "presupuesto",
    "auditoría",
    "contraseña",
    "servidor",
    "nómina",
    "viáticos",
    "factura",
    "proveedor",
    "contrato",
    "cláusula",
    "sanción",
    "capacitación",
    "desempeño",
    "respaldo",
    "incidente",
)
TEMPLATES = (
    "¿Cuántos días de {a} corresponden según la {b}?",
    "{a} {b}",
    "procedimiento para {a} y {b} del trimestre",
    "{a}",
    "¿Dónde está el formato de {a}?",
    "código INC-{n}",
    "{a} INC-{n}",
)
WARMUP = 5


def queries(count: int, seed: int) -> list[str]:
    chooser = random.Random(seed)  # noqa: S311 (no es criptografía: solo variar las preguntas)
    return [
        chooser.choice(TEMPLATES).format(
            a=chooser.choice(WORDS), b=chooser.choice(WORDS), n=chooser.randint(1000, 9999)
        )
        for _ in range(count)
    ]


class Command(BaseCommand):
    help = "Mide el p50 y el p95 de la búsqueda en la base de carga, por persona."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--preguntas", type=int, default=60, help="Por persona.")
        parser.add_argument("--semilla", type=int, default=7)

    def handle(self, *_args: Any, **options: Any) -> None:
        if connection.settings_dict["NAME"] != "motor_rag_carga":
            raise CommandError("Solo en la base de carga: ver docs/operacion/carga.md.")
        if settings.AI_PROVIDER != "fake":
            self.stderr.write(
                self.style.WARNING("Con Cloudflare: el tiempo incluye la red y gasta cuota.")
            )
        everyone: list[float] = []
        for email in PEOPLE:
            user_id = user_id_by_email(email)
            if user_id is None:
                raise CommandError(f"Falta {email}: ¿se ejecutó generar.sql?")
            times = []
            found = 0
            for position, text in enumerate(
                queries(options["preguntas"] + WARMUP, options["semilla"])
            ):
                started = time.perf_counter()
                result = search(user_id, text)
                elapsed = (time.perf_counter() - started) * 1000
                if position >= WARMUP:  # las primeras calientan la caché de la base
                    times.append(elapsed)
                    found += len(result.passages)
            everyone += times
            self.stdout.write(
                f"{email:<26} p50 {percentile(times, 0.5):6.0f} ms   "
                f"p95 {percentile(times, 0.95):6.0f} ms   máximo {max(times):6.0f} ms   "
                f"{found / len(times):4.1f} resultados por búsqueda"
            )
        p95 = percentile(everyone, 0.95)
        verdict = self.style.SUCCESS("cumple") if p95 < 500 else self.style.ERROR("NO cumple")
        self.stdout.write(
            f"\nTodas: p50 {percentile(everyone, 0.5):.0f} ms · p95 {p95:.0f} ms · "
            f"meta < 500 ms: {verdict}"
        )
