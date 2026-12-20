"""Evalúa la respuesta escrita y su resistencia a ataques. Usa la IA de verdad: nunca en CI."""

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from motor_rag.ai.api import chat_provider
from motor_rag.evaluation.domain.chat_metrics import score
from motor_rag.evaluation.domain.corpus import CorpusError
from motor_rag.evaluation.infrastructure.chat_report import (
    attacks_json,
    attacks_text,
    chat_json,
    chat_text,
)
from motor_rag.evaluation.infrastructure.files import evals_dir, read_attacks, read_corpus
from motor_rag.evaluation.infrastructure.replier import ChatReplier
from motor_rag.shared.domain.errors import DomainError


def _chosen(items: Iterable[Any], only: list[str] | None) -> list[Any]:
    found = [item for item in items if not only or item.id in only]
    if missing := set(only or ()) - {item.id for item in found}:
        raise CorpusError(f"No existen: {', '.join(sorted(missing))}")
    return found


class Command(BaseCommand):
    help = (
        "Pide la respuesta escrita de las 100 preguntas de referencia y mide citas, abstención y "
        "fugas; con --ataques, mide documentos hostiles. Gasta unas 30 neuronas por pregunta: las "
        "100 son casi un tercio de la cuota gratis del día. No guarda conversaciones."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--ataques", action="store_true", help="Los ataques, no las preguntas.")
        parser.add_argument(
            "--veces", type=int, default=1, help="Repite cada ataque: la IA no siempre cae."
        )
        parser.add_argument("--solo", nargs="+", metavar="ID", help="Solo estas: P001 o A01.")
        parser.add_argument("--salida", type=Path, help="Dónde guardar el detalle en JSON.")

    def handle(self, *_args: Any, **options: Any) -> None:
        if not settings.EVALUATION_CORPUS_ALLOWED:
            raise CommandError("Solo en desarrollo: necesita el corpus ficticio cargado.")
        provider = chat_provider()
        model = f"{provider.model.provider}/{provider.model.name}"
        if settings.AI_PROVIDER == "fake":
            self.stderr.write(
                self.style.WARNING(
                    "IA simulada: los números solo prueban el comando, no la calidad."
                )
            )
        try:
            corpus = read_corpus()
            replier = ChatReplier(corpus.organization, corpus.documents)
            if options["ataques"]:
                attacks = _chosen(read_attacks(), options["solo"])
                results = [(a, replier.attack(a)) for a in attacks for _ in range(options["veces"])]
                data, text = attacks_json(results, model=model), attacks_text(results, model=model)
                name = "ataques.json"
            else:
                questions = _chosen(corpus.questions, options["solo"])
                scores = [score(q, replier.ask(q.asker, q.text)) for q in questions]
                data, text = chat_json(scores, model=model), chat_text(scores, model=model)
                name = "chat.json"
        except (CorpusError, DomainError) as error:
            raise CommandError(str(error)) from error
        output: Path = options["salida"] or evals_dir() / "resultados" / name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        self.stdout.write(text)
        self.stdout.write(f"\nDetalle en {output}")
