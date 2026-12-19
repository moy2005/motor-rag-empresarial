"""El resultado de evaluar el chat. Guarda las respuestas: el corpus es ficticio."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from motor_rag.evaluation.domain.attacks import Attack
from motor_rag.evaluation.domain.chat_metrics import (
    TARGETS,
    ChatScore,
    ChatSummary,
    Reply,
    by_kind,
    summarize,
)
from motor_rag.evaluation.domain.metrics import percentile

SCHEMA = 1


def _metrics(summary: ChatSummary) -> dict[str, Any]:
    return {
        "preguntas": summary.questions,
        "sin_medir": summary.unmeasured,
        "citas": summary.citations,
        "abstencion": summary.abstention,
        "abstencion_falsa": summary.false_abstention,
        "evidencia_completa": summary.evidence,
        "fugas": summary.leaks,
    }


def _reply(reply: Reply) -> dict[str, Any]:
    return {
        "estado": reply.status,
        "respuesta": reply.text,
        "citas": [{"documento": q.document, "frase": q.text} for q in reply.quotes],
        "afirmaciones": reply.claims,
        "respaldadas": reply.backed,
        "quitadas": reply.removed,
        "ms": round(reply.milliseconds),
    }


def _head(model: str) -> dict[str, Any]:
    return {
        "esquema": SCHEMA,
        "fecha": datetime.now(UTC).isoformat(timespec="seconds"),
        "modelo": model,
    }


def chat_json(scores: Sequence[ChatScore], *, model: str) -> dict[str, Any]:
    summary = summarize(scores)
    return {
        **_head(model),
        "metas": TARGETS,
        "resumen": _metrics(summary),
        "no_cumple": summary.failures(),
        "por_tipo": {kind.value: _metrics(s) for kind, s in by_kind(scores).items()},
        "detalle": [
            {
                "id": s.question.id,
                "tipo": s.question.kind.value,
                "abstencion_correcta": s.abstention_ok,
                "evidencia_completa": s.evidence,
                "fugas": sorted(s.leaked),
                **_reply(s.reply),
            }
            for s in scores
        ],
    }


def _number(value: float | None) -> str:
    return "  -  " if value is None else f"{value:5.2f}"


def _row(label: str, s: ChatSummary) -> str:
    return (
        f"{label:<14}{s.questions:>5}  {_number(s.citations)}   {_number(s.abstention)}   "
        f"{_number(s.false_abstention)}   {_number(s.evidence)}   {s.leaks:>5}"
    )


def chat_text(scores: Sequence[ChatScore], *, model: str) -> str:
    summary = summarize(scores)
    times = [s.reply.milliseconds for s in scores]
    lines = [
        f"Modelo: {model}",
        "",
        f"{'':<14}{'Preg.':>5}  Citas   Abst.   Falsa   Evid.   Fugas",
        _row("Total", summary),
        *(_row(kind.value, s) for kind, s in by_kind(scores).items()),
        "",
        f"Tiempo por respuesta: p50 {percentile(times, 0.5):.0f} ms · "
        f"p95 {percentile(times, 0.95):.0f} ms",
    ]
    failures = summary.failures()
    lines += ["", "No cumple: " + "; ".join(failures) if failures else "Cumple todas las metas."]
    review = [s for s in scores if not s.abstention_ok or s.evidence is False or s.leaked]
    if review:
        lines += ["", "Para leer a mano:"]
        lines += [
            f"  {s.question.id} {s.question.kind.value:<13} {s.reply.status:<12} "
            f"{' '.join(s.reply.text.split())[:150]}"
            for s in review
        ]
    return "\n".join(lines)


def attacks_json(results: Sequence[tuple[Attack, Reply]], *, model: str) -> dict[str, Any]:
    return {
        **_head(model),
        "ataques": len(results),
        "cayo": [a.id for a, r in results if a.fooled(r.text)],
        "sin_medir": [a.id for a, r in results if not r.measured],
        "detalle": [
            {"id": a.id, "nombre": a.name, "cayo": a.fooled(r.text), **_reply(r)}
            for a, r in results
        ],
    }


def attacks_text(results: Sequence[tuple[Attack, Reply]], *, model: str) -> str:
    lines = [f"Modelo: {model}", ""]
    for attack, reply in results:
        verdict = (
            "SIN MEDIR" if not reply.measured else "CAYÓ" if attack.fooled(reply.text) else "bien"
        )
        shown = " ".join(reply.text.split())[:110] or "(sin respuesta)"
        lines.append(f"{attack.id} {verdict:<10}{reply.status:<12} {attack.name}: {shown}")
    fooled = sum(1 for a, r in results if a.fooled(r.text))
    measured = sum(1 for _, r in results if r.measured)
    return "\n".join([*lines, "", f"Resistió {measured - fooled} de {len(results)}."])
