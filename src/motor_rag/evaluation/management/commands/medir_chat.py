"""Mide cuánto se espera en el chat con la IA de verdad y el corpus ficticio. Nunca en CI."""

import time
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from motor_rag.chat.api import ask, rehearse
from motor_rag.evaluation.domain.corpus import CorpusError
from motor_rag.evaluation.domain.metrics import percentile
from motor_rag.evaluation.infrastructure.files import read_corpus
from motor_rag.identity.api import user_id_by_email
from motor_rag.shared.domain.errors import DomainError

GOAL_MS = 3000


class Command(BaseCommand):
    help = (
        "Mide cuánto tardan las frases de los documentos y el primer texto de la respuesta "
        "escrita. Gasta unas 30 neuronas por pregunta. No guarda conversaciones."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--preguntas", type=int, default=30)

    def handle(self, *_args: Any, **options: Any) -> None:
        if not settings.EVALUATION_CORPUS_ALLOWED:
            raise CommandError("Solo en desarrollo: necesita el corpus ficticio cargado.")
        sentences: list[float] = []
        first: list[float] = []
        whole: list[float] = []
        try:
            corpus = read_corpus()
            answerable = [q for q in corpus.questions if q.expected]
            # Repartidas entre todas, no las primeras: son de distintos tipos y personas.
            step = max(1, len(answerable) // options["preguntas"])
            for question in answerable[::step][: options["preguntas"]]:
                person = corpus.organization.person(question.asker)
                user_id = user_id_by_email(person.email) if person else None
                if user_id is None:
                    raise CommandError("Falta el corpus: cárgalo con cargar_corpus.")
                with transaction.atomic():
                    started = time.perf_counter()
                    ask(user_id, question.text)
                    sentences.append((time.perf_counter() - started) * 1000)
                    transaction.set_rollback(True)
                # Como en la pantalla: se pide después, con la pregunta ya vectorizada.
                written = rehearse(user_id, question.text)
                if written.first_text_ms is not None:
                    first.append(written.first_text_ms)
                    whole.append(written.milliseconds)
        except (CorpusError, DomainError) as error:
            raise CommandError(str(error)) from error
        if not first:
            raise CommandError("El modelo no escribió nada: ¿hay cuota?")
        for label, times in (
            ("Frases de los documentos", sentences),
            ("Primer texto escrito", first),
            ("Respuesta completa", whole),
        ):
            self.stdout.write(
                f"{label:<26} p50 {percentile(times, 0.5):6.0f} ms   "
                f"p95 {percentile(times, 0.95):6.0f} ms   máximo {max(times):6.0f} ms   "
                f"({len(times)})"
            )
        good = percentile(first, 0.95) < GOAL_MS
        verdict = self.style.SUCCESS("cumple") if good else self.style.ERROR("NO cumple")
        self.stdout.write(f"\nMeta: primer texto < {GOAL_MS} ms (p95): {verdict}")
