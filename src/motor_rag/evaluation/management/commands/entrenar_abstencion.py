"""Entrena la neurona de abstención con un reporte de `evaluar` (ADR 0020).

No usa la base ni la IA: solo lee las señales guardadas. Escribe los pesos que la búsqueda usa
mientras no haya una reentrenada con los votos, y las señales de cada pregunta, solo números,
con las que se compara cada reentrenamiento (ADR 0031).
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from motor_rag.evaluation.domain.corpus import Kind
from motor_rag.retrieval.api import (
    ABSTENTION_EXAMPLES,
    ABSTENTION_WEIGHTS,
    Example,
    TrainingError,
    train,
)


def examples(report: dict[str, Any]) -> list[Example]:
    """Una por pregunta con búsqueda por significado: sin la IA, la neurona no decide."""
    try:
        rows = report["detalle"]
        return [
            Example(row["senales"], Kind(row["tipo"]).should_abstain)
            for row in rows
            if row["senales"].get("semantic")
        ]
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise CommandError(f"El reporte no tiene el formato de evaluar: {error}") from error


class Command(BaseCommand):
    help = "Entrena la neurona de «no encontré pasajes que respondan» con un reporte de evaluar."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--entrada", default="evals/resultados/linea-base.json")
        parser.add_argument("--salida", default=str(ABSTENTION_WEIGHTS))
        parser.add_argument("--ejemplos", default=str(ABSTENTION_EXAMPLES))

    def handle(self, *_args: Any, **options: Any) -> None:
        source = Path(options["entrada"])
        try:
            report = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise CommandError(f"No pude leer {source}: {error}") from error
        try:
            embedding_model = report.get("modelo")
            if not isinstance(embedding_model, str) or "/" not in embedding_model:
                raise CommandError("El reporte no dice con qué modelo de vectores se midió.")
            rows = examples(report)
            model, check = train(rows, embedding_model)
        except TrainingError as error:
            raise CommandError(str(error)) from error
        output = {
            "esquema": 1,
            "fecha": datetime.now(UTC).isoformat(timespec="seconds"),
            "fuente": source.as_posix(),
            "validacion": {
                "metodo": "dejando una fuera",
                "sin_respuesta_detectadas": check.caught,
                "sin_respuesta": check.unanswerable,
                "falsas_alarmas": check.false_alarms,
                "con_respuesta": check.answerable,
                "auc": round(check.auc, 4),
            },
            "modelo": model.to_dict(),
        }
        target = Path(options["salida"])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(output, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        baseline = {
            "esquema": 1,
            "fuente": source.as_posix(),
            "modelo_de_vectores": embedding_model,
            "ejemplos": [{"senales": r.signals, "sin_respuesta": r.unanswerable} for r in rows],
        }
        saved = Path(options["ejemplos"])
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(
            json.dumps(baseline, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        self.stdout.write(
            f"Con preguntas que no vio: detecta {check.caught} de {check.unanswerable} sin "
            f"respuesta y da {check.false_alarms} falsas alarmas en {check.answerable} con "
            f"respuesta (AUC {check.auc:.2f}). Umbral {model.threshold:.3f}.\n"
            f"Pesos en {target}"
        )
