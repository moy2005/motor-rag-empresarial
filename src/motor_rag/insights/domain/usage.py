"""Panel de uso: qué se cuenta y cómo se arma, sin consultar nada (ADR 0027)."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from motor_rag.ai.api import Purpose, Spend

PERIODS = (7, 30, 90)
DEFAULT_PERIOD = 30

PURPOSE_LABELS = {
    Purpose.SEARCH: "Buscar lo que se pregunta",
    Purpose.SENTENCES: "Elegir las frases que responden",
    Purpose.ANSWER: "Escribir la respuesta",
    Purpose.REWRITE: "Entender preguntas de seguimiento",
    Purpose.INGESTION: "Procesar documentos",
    Purpose.EVALUATION: "Evaluar la calidad",
}


def model_label(model: str) -> str:
    """«@cf/baai/bge-m3» se muestra como «bge-m3»."""
    return model.rsplit("/", 1)[-1] or model


@dataclass(frozen=True, slots=True)
class Segment:
    """Un tramo de la barra de un día, en porcentaje del día con más gasto."""

    series: int  # 1, 2, 3…: el modelo, en el orden de `UsageReport.models`
    start: float
    width: float


@dataclass(frozen=True, slots=True)
class UsageDay:
    day: date
    neurons: tuple[float, ...]  # una por modelo, en el orden de `UsageReport.models`
    total: float
    segments: tuple[Segment, ...]
    questions: int
    people: int
    written: int  # respuestas escritas pedidas

    @property
    def is_used(self) -> bool:
        return bool(self.total or self.questions or self.written)


@dataclass(frozen=True, slots=True)
class PurposeRow:
    label: str
    model: str
    calls: int
    neurons: float
    share: float  # porcentaje del gasto del periodo


@dataclass(frozen=True, slots=True)
class DayCount:
    day: date
    questions: int
    people: int


@dataclass(frozen=True, slots=True)
class UsageReport:
    models: tuple[str, ...]
    days: tuple[UsageDay, ...]  # del más reciente al más antiguo, también los días sin uso
    purposes: tuple[PurposeRow, ...]  # de mayor a menor gasto
    total: float
    questions: int

    @property
    def used_days(self) -> tuple[UsageDay, ...]:
        """Los que se muestran: una fila por cada día sin uso solo agrega ruido."""
        return tuple(d for d in self.days if d.is_used)

    @property
    def is_empty(self) -> bool:
        return not self.used_days


def build_report(
    spends: Iterable[Spend], counts: Iterable[DayCount], first: date, last: date
) -> UsageReport:
    spends = list(spends)
    models = tuple(sorted({s.model for s in spends}, key=model_label))
    per_day: dict[date, list[float]] = defaultdict(lambda: [0.0] * len(models))
    written: dict[date, int] = defaultdict(int)
    by_purpose: dict[tuple[Purpose, str], list[float]] = defaultdict(lambda: [0, 0.0])
    for spend in spends:
        per_day[spend.day][models.index(spend.model)] += spend.neurons
        if spend.purpose is Purpose.ANSWER:
            written[spend.day] += spend.calls
        row = by_purpose[spend.purpose, spend.model]
        row[0] += spend.calls
        row[1] += spend.neurons
    asked = {c.day: c for c in counts}
    total = sum(sum(values) for values in per_day.values())
    peak = max((sum(values) for values in per_day.values()), default=0.0)
    days = []
    day = last
    while day >= first:
        neurons = tuple(per_day.get(day, [0.0] * len(models)))
        count = asked.get(day)
        days.append(
            UsageDay(
                day=day,
                neurons=neurons,
                total=sum(neurons),
                segments=_segments(neurons, peak),
                questions=count.questions if count else 0,
                people=count.people if count else 0,
                written=written.get(day, 0),
            )
        )
        day -= timedelta(days=1)
    purposes = sorted(
        (
            PurposeRow(
                label=PURPOSE_LABELS[purpose],
                model=model_label(model),
                calls=int(calls),
                neurons=neurons,
                share=100 * neurons / total if total else 0.0,
            )
            for (purpose, model), (calls, neurons) in by_purpose.items()
        ),
        key=lambda row: (-row.neurons, -row.calls, row.label),
    )
    return UsageReport(
        models=tuple(model_label(m) for m in models),
        days=tuple(days),
        purposes=tuple(purposes),
        total=total,
        questions=sum(d.questions for d in days),
    )


def _segments(neurons: tuple[float, ...], peak: float) -> tuple[Segment, ...]:
    if peak <= 0:
        return ()
    segments, start = [], 0.0
    for series, value in enumerate(neurons, start=1):
        if value > 0:
            width = 100 * value / peak
            segments.append(Segment(series, start, width))
            start += width
    return tuple(segments)
