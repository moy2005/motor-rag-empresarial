"""Vuelve a procesar lo ya publicado, para que aproveche una mejora de la lectura (ADR 0024)."""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import DatabaseError

from motor_rag.ingestion.application.pipeline import reprocess
from motor_rag.ingestion.infrastructure.versions import LibraryVersions
from motor_rag.ingestion.infrastructure.wiring import dispatcher, jobs
from motor_rag.ingestion.infrastructure.worker_role import as_worker
from motor_rag.library.api import FileKind


class Command(BaseCommand):
    help = (
        "Vuelve a procesar los documentos publicados. Siguen disponibles mientras tanto. "
        "Se corre en el contenedor `worker`: la web no tiene permiso."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--tipo",
            nargs="+",
            choices=[kind.value for kind in FileKind],
            default=[FileKind.PDF.value, FileKind.DOCX.value],
            help="Qué archivos (por defecto, PDF y Word).",
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        kinds = {FileKind(value) for value in options["tipo"]}
        try:
            queued = reprocess(
                kinds,
                jobs=jobs,
                versions=LibraryVersions(),
                dispatcher=dispatcher(),
                worker=as_worker,
            )
        except DatabaseError as error:
            raise CommandError("Se corre con el rol del worker: usa su contenedor.") from error
        self.stdout.write(self.style.SUCCESS(f"{len(queued)} documentos en cola."))
