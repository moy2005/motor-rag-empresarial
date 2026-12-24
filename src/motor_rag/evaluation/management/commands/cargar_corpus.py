"""Carga la empresa ficticia de `evals/`: para evaluar la búsqueda, solo en desarrollo; o para la
demo abierta (ADR 0042), con `--demo`, donde esté encendida."""

from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from motor_rag.evaluation.application.load import load_corpus
from motor_rag.evaluation.domain.corpus import CorpusError, check
from motor_rag.evaluation.infrastructure.files import read_corpus
from motor_rag.evaluation.infrastructure.render import render
from motor_rag.evaluation.infrastructure.target import ModulesTarget
from motor_rag.shared.domain.errors import DomainError


class Command(BaseCommand):
    help = "Crea los departamentos, personas y 40 documentos ficticios de la evaluación."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--exportar",
            metavar="CARPETA",
            type=Path,
            help="Solo escribe los PDF, Word y Markdown en esa carpeta, sin tocar la base.",
        )

        parser.add_argument(
            "--demo",
            action="store_true",
            help="Nombres de departamento sin «(eval)». Con DEMO_ENABLED, también en producción.",
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        demo = options["demo"]
        allowed = settings.EVALUATION_CORPUS_ALLOWED or (demo and settings.DEMO_ENABLED)
        if not allowed and options["exportar"] is None:
            raise CommandError(
                "Crea personas y documentos ficticios: solo en desarrollo, o con --demo si "
                "DEMO_ENABLED está encendido."
            )
        try:
            corpus = read_corpus()
            problems = check(corpus.organization, corpus.documents, corpus.questions)
            if problems:
                raise CorpusError("\n".join(problems))
            folder: Path | None = options["exportar"]
            if folder is not None:
                folder.mkdir(parents=True, exist_ok=True)
                for document in corpus.documents:
                    (folder / document.filename).write_bytes(render(document))
                self.stdout.write(f"{len(corpus.documents)} archivos en {folder}.")
                return
            with transaction.atomic():
                report = load_corpus(
                    corpus.organization.for_demo() if demo else corpus.organization,
                    corpus.documents,
                    target=ModulesTarget(),
                    render=render,
                )
        except (CorpusError, DomainError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            self.style.SUCCESS(
                f"Cargados {report.departments} departamentos, {report.people} personas, "
                f"{len(report.documents)} documentos y {report.shares} accesos compartidos. "
                "La ingesta sigue en segundo plano."
            )
        )
