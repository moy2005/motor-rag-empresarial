"""Evalúa la búsqueda con las 100 preguntas de referencia. Usa la IA de verdad: nunca en CI."""

import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from motor_rag.ai.api import Purpose, embedding_provider
from motor_rag.evaluation.application.evaluate import evaluate
from motor_rag.evaluation.domain.corpus import CorpusError, check
from motor_rag.evaluation.infrastructure.files import evals_dir, read_corpus
from motor_rag.evaluation.infrastructure.report import to_json, to_text
from motor_rag.evaluation.infrastructure.searcher import RetrievalSearcher
from motor_rag.ingestion.api import active_embedding_model
from motor_rag.shared.domain.errors import DomainError


class Command(BaseCommand):
    help = (
        "Hace las 100 preguntas de referencia como cada persona del corpus y mide recall, "
        "MRR, abstención, fugas y tiempo. Antes: cargar_corpus y esperar a que termine la ingesta."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--salida",
            type=Path,
            default=evals_dir() / "resultados" / "ultima.json",
            help="Dónde guardar el detalle en JSON (por defecto, evals/resultados/ultima.json).",
        )
        parser.add_argument(
            "--solo", nargs="+", metavar="ID", help="Solo estas preguntas, por ejemplo P001 P045."
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        if not settings.EVALUATION_CORPUS_ALLOWED:
            raise CommandError("Solo en desarrollo: necesita el corpus ficticio cargado.")
        # El mismo con que busca hoy la plataforma (ADR 0032).
        provider = embedding_provider(Purpose.EVALUATION, model=active_embedding_model())
        model = f"{provider.model.provider}/{provider.model.name}"
        if settings.AI_PROVIDER == "fake":
            self.stderr.write(
                self.style.WARNING(
                    "IA simulada: los números solo prueban el comando, no la calidad."
                )
            )
        try:
            corpus = read_corpus()
            problems = check(corpus.organization, corpus.documents, corpus.questions)
            if problems:
                raise CorpusError("\n".join(problems))
            questions = corpus.questions
            if options["solo"]:
                wanted = set(options["solo"])
                questions = tuple(q for q in questions if q.id in wanted)
                if missing := wanted - {q.id for q in questions}:
                    raise CorpusError(f"No existen: {', '.join(sorted(missing))}")
            result = evaluate(
                corpus.organization,
                questions,
                searcher=RetrievalSearcher(corpus.organization, corpus.documents),
            )
        except (CorpusError, DomainError) as error:
            raise CommandError(str(error)) from error
        output: Path = options["salida"]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(to_json(result, model=model), ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )
        self.stdout.write(to_text(result, model=model))
        self.stdout.write(f"\nDetalle en {output}")
