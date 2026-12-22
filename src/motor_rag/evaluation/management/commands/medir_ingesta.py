"""Mide cuánto tarda en procesarse un PDF largo, en la base de carga (infra/postgres/carga/).

Usa el extractor y la IA que estén configurados. Con Cloudflare, 100 páginas gastan unas 100
neuronas. El documento se queda en la base de carga; el archivo, no.
"""

import random
import tempfile
import time
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connection
from django.test import override_settings

from motor_rag.access.api import Visibility, acting_as, ensure_department
from motor_rag.evaluation.domain.corpus import Block, Format, SourceDocument, SourcePage
from motor_rag.evaluation.infrastructure.render import text_pdf
from motor_rag.evaluation.management.commands.medir_busqueda import WORDS
from motor_rag.identity.api import user_id_by_email
from motor_rag.library.api import add_document

GOAL_SECONDS = 120
PARAGRAPHS, WORDS_EACH = 7, 45  # unas 320 palabras: una página llena
STAGES = """
SELECT r.stage, extract(epoch FROM r.finished_at - r.started_at), v.status,
       (SELECT count(*) FROM chunk c WHERE c.version_id = v.id)
FROM ingestion_stage_run r
JOIN ingestion_job j ON j.id = r.job_id
JOIN document_version v ON v.id = j.version_id
WHERE v.document_id = %s ORDER BY r.started_at
"""


def long_pdf(pages: int) -> bytes:
    """Texto distinto en cada corrida: uno repetido reutilizaría sus vectores."""
    chooser = random.Random()  # noqa: S311 (no es criptografía: solo variar el texto)
    content = tuple(
        SourcePage(
            tuple(
                Block("p", " ".join(chooser.choices(WORDS, k=WORDS_EACH)) + f" {number}.")
                for _ in range(PARAGRAPHS)
            )
        )
        for number in range(1, pages + 1)
    )
    return text_pdf(
        SourceDocument("CARGA", "Manual largo", "", "", Format.PDF, "", (), content, "")
    )


class Command(BaseCommand):
    help = "Sube un PDF con texto y mide cuánto tarda en quedar listo para buscar."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--paginas", type=int, default=100)

    def handle(self, *_args: Any, **options: Any) -> None:
        if connection.settings_dict["NAME"] != "motor_rag_carga":
            raise CommandError("Solo en la base de carga: ver docs/operacion/carga.md.")
        user_id = user_id_by_email("carga-sube@carga.test")
        if user_id is None:
            raise CommandError("Falta carga-sube@carga.test: ¿se ejecutó generar.sql?")
        department_id, _ = ensure_department("Departamento 1", "carga-1")
        data = long_pdf(options["paginas"])
        with (
            tempfile.TemporaryDirectory(prefix="docta-") as folder,
            override_settings(INGESTION_DISPATCHER="inline", LIBRARY_STORAGE_DIR=Path(folder)),
        ):
            started = time.perf_counter()
            document_id = add_document(
                user_id,
                department_id=department_id,
                title="Manual largo",
                visibility=Visibility.DEPARTMENT,
                filename="manual.pdf",
                data=data,
            )
            elapsed = time.perf_counter() - started
        with acting_as(user_id), connection.cursor() as cursor:
            cursor.execute(STAGES, [document_id])
            rows = cursor.fetchall()
        if not rows or rows[0][2] != "ready":
            raise CommandError("El documento no quedó listo: revisa el extractor y la cuota.")
        for stage, seconds, _status, _chunks in rows:
            self.stdout.write(f"  {stage:<12} {seconds or 0:6.1f} s")
        verdict = (
            self.style.SUCCESS("cumple")
            if elapsed < GOAL_SECONDS
            else self.style.ERROR("NO cumple")
        )
        self.stdout.write(
            f"{options['paginas']} páginas, {rows[0][3]} fragmentos, IA {settings.AI_PROVIDER}: "
            f"{elapsed:.1f} s · meta < {GOAL_SECONDS} s: {verdict}"
        )
