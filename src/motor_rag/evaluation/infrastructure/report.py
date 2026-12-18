"""El resultado de una evaluación: un resumen para leer y un JSON para comparar y entrenar.

El JSON guarda por pregunta los resultados, las señales de la búsqueda y el tiempo. Nunca
el texto de los fragmentos: el corpus ya está en `evals/` y basta con los códigos.
"""

from datetime import UTC, datetime
from typing import Any

from motor_rag.evaluation.application.evaluate import Evaluation, Record
from motor_rag.evaluation.domain.metrics import TARGETS, Summary

SCHEMA = 1


def _metrics(summary: Summary) -> dict[str, Any]:
    return {
        "preguntas": summary.questions,
        "recall_10": summary.recall,
        "recall_10_pagina": summary.page_recall,
        "mrr": summary.mrr,
        "abstencion": summary.abstention,
        "abstencion_falsa": summary.false_abstention,
        "fugas": summary.leaks,
    }


def _record(record: Record) -> dict[str, Any]:
    question, found, result = record.question, record.found, record.score
    return {
        "id": question.id,
        "tipo": question.kind.value,
        "persona": question.asker,
        "esperados": sorted(question.relevant),
        "prohibidos": list(question.forbidden),
        "resultados": [{"documento": h.document, "paginas": list(h.pages)} for h in found.hits],
        "recall_10": result.recall,
        "recall_10_pagina": result.page_recall,
        "rr": result.reciprocal_rank,
        "fugas": sorted(result.leaked),
        "se_abstuvo": record.abstained,
        "abstencion_correcta": result.abstention_ok,
        "ms": round(found.milliseconds, 1),
        "degradacion": found.degradation,
        "senales": found.signals,
    }


def to_json(evaluation: Evaluation, *, model: str, when: datetime | None = None) -> dict[str, Any]:
    return {
        "esquema": SCHEMA,
        "fecha": (when or datetime.now(UTC)).isoformat(timespec="seconds"),
        "modelo": model,
        "metas": TARGETS,
        "resumen": _metrics(evaluation.summary),
        "no_cumple": evaluation.summary.failures(),
        "latencia_ms": {
            "p50": round(evaluation.latency.p50, 1),
            "p95": round(evaluation.latency.p95, 1),
            "maxima": round(evaluation.latency.slowest, 1),
        },
        "sin_ia": evaluation.degraded,
        "por_tipo": {kind.value: _metrics(s) for kind, s in evaluation.kinds.items()},
        "detalle": [_record(record) for record in evaluation.records],
    }


def _number(value: float | None) -> str:
    return "  -  " if value is None else f"{value:5.2f}"


def _row(label: str, summary: Summary) -> str:
    return (
        f"{label:<14}{summary.questions:>5}  {_number(summary.recall)}   "
        f"{_number(summary.page_recall)}   {_number(summary.mrr)}   "
        f"{_number(summary.abstention)}   {summary.leaks:>5}"
    )


def to_text(evaluation: Evaluation, *, model: str) -> str:
    lines = [
        f"Modelo: {model}",
        "",
        f"{'':<14}{'Preg.':>5}  Recall  Página    MRR   Abst.   Fugas",
        _row("Total", evaluation.summary),
        *(_row(kind.value, summary) for kind, summary in evaluation.kinds.items()),
        "",
        f"Tiempo por búsqueda: p50 {evaluation.latency.p50:.0f} ms · "
        f"p95 {evaluation.latency.p95:.0f} ms · máximo {evaluation.latency.slowest:.0f} ms",
    ]
    if evaluation.degraded:
        lines.append(
            f"Atención: en {evaluation.degraded} preguntas no respondió la IA. "
            "Esos números no valen como medida."
        )
    failures = evaluation.summary.failures()
    lines += ["", "No cumple: " + "; ".join(failures) if failures else "Cumple todas las metas."]
    worst = [r for r in evaluation.worst() if (r.score.reciprocal_rank or 0) < 1]
    if worst:
        lines += ["", "Donde peor le fue:"]
        for record in worst:
            got = ", ".join(h.document for h in record.found.hits[:3]) or "nada"
            lines.append(
                f"  {record.question.id} {record.question.kind.value:<9} "
                f"RR {_number(record.score.reciprocal_rank)}  "
                f"esperaba {', '.join(sorted(record.question.relevant))}; salió {got}"
            )
    return "\n".join(lines)
