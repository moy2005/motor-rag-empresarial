"""Panel de calidad: solo cifras, nunca el texto de una pregunta o un comentario (ADR 0028)."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from motor_rag.chat.api import AnswersDay, Reason, Status, VotesDay
from motor_rag.chat.api import Mode as AnswerMode
from motor_rag.retrieval.api import SearchVotesDay

REASON_LABELS = {
    Reason.OFF_TOPIC: "No responde lo que se preguntó",
    Reason.INCOMPLETE: "Le falta información",
    Reason.WRONG: "El dato está mal o ya cambió",
    Reason.OTHER: "Otra cosa",
}
# Cómo terminan las respuestas escritas, en el orden en que se muestran.
WRITTEN_OUTCOMES = (
    ("Respondida con citas comprobadas", (Status.ANSWERED,)),
    ("No encontró respuesta en los documentos", (Status.NO_EVIDENCE, Status.UNCLEAR)),
    ("Descartada: no se pudo comprobar", (Status.UNVERIFIED,)),
    ("Detenida o cortada", (Status.INTERRUPTED,)),
    ("Sin cupo del día", (Status.LIMITED,)),
    ("Bloqueada por las reglas del departamento", (Status.BLOCKED,)),
    ("El modelo no respondió", (Status.FAILED,)),
    ("Sin terminar", (Status.PENDING, Status.WRITING)),
)


@dataclass(frozen=True, slots=True)
class AnswersRow:
    """Las respuestas con frases del documento de un día: una por pregunta."""

    day: date
    answered: int
    unclear: int  # había pasajes, pero ninguno respondía con claridad
    no_evidence: int  # nada que esa persona pudiera leer sobre el tema

    @property
    def total(self) -> int:
        return self.answered + self.unclear + self.no_evidence

    @property
    def unanswered(self) -> int:
        return self.unclear + self.no_evidence

    @property
    def unanswered_share(self) -> float:
        return 100 * self.unanswered / self.total if self.total else 0.0


@dataclass(frozen=True, slots=True)
class VotesRow:
    label: str
    helpful: int
    unhelpful: int

    @property
    def total(self) -> int:
        return self.helpful + self.unhelpful

    @property
    def helpful_share(self) -> float:
        return 100 * self.helpful / self.total if self.total else 0.0


@dataclass(frozen=True, slots=True)
class CountRow:
    label: str
    count: int


@dataclass(frozen=True, slots=True)
class QualityReport:
    days: tuple[AnswersRow, ...]  # solo los días con preguntas, del más reciente al más antiguo
    period: AnswersRow  # la suma del periodo; su `day` es el último
    votes: tuple[VotesRow, ...]
    reasons: tuple[CountRow, ...]
    commented: int  # votos «no» con comentario; los comentarios no se muestran
    written: tuple[CountRow, ...]  # solo los resultados que ocurrieron

    @property
    def unhelpful(self) -> int:
        return sum(row.count for row in self.reasons)

    @property
    def is_empty(self) -> bool:
        return not self.period.total and not any(v.total for v in self.votes) and not self.written


def build_quality(
    answers: Iterable[AnswersDay],
    votes: Iterable[VotesDay],
    search_votes: Iterable[SearchVotesDay],
    last: date,
) -> QualityReport:
    answers, votes = list(answers), list(votes)
    by_day: dict[date, Counter[Status]] = {}
    written: Counter[Status] = Counter()
    for row in answers:
        if row.mode is AnswerMode.EXTRACTIVE:
            by_day.setdefault(row.day, Counter())[row.status] += row.answers
        else:
            written[row.status] += row.answers
    days = tuple(
        AnswersRow(day, c[Status.ANSWERED], c[Status.UNCLEAR], c[Status.NO_EVIDENCE])
        for day, c in sorted(by_day.items(), reverse=True)
    )
    period = AnswersRow(
        last,
        sum(d.answered for d in days),
        sum(d.unclear for d in days),
        sum(d.no_evidence for d in days),
    )
    chat_votes: Counter[tuple[AnswerMode, bool]] = Counter()
    reasons: Counter[Reason] = Counter()
    commented = 0
    for vote in votes:
        chat_votes[vote.mode, vote.helpful] += vote.votes
        if not vote.helpful:
            reasons[vote.reason or Reason.OTHER] += vote.votes
            commented += vote.commented
    searched: Counter[bool] = Counter()
    for search_vote in search_votes:
        searched[search_vote.helpful] += search_vote.votes
    return QualityReport(
        days=days,
        period=period,
        votes=(
            VotesRow(
                "Frases del documento",
                chat_votes[AnswerMode.EXTRACTIVE, True],
                chat_votes[AnswerMode.EXTRACTIVE, False],
            ),
            VotesRow(
                "Respuesta escrita",
                chat_votes[AnswerMode.WRITTEN, True],
                chat_votes[AnswerMode.WRITTEN, False],
            ),
            VotesRow("Búsqueda", searched[True], searched[False]),
        ),
        reasons=tuple(CountRow(label, reasons[reason]) for reason, label in REASON_LABELS.items()),
        commented=commented,
        written=tuple(
            CountRow(label, count)
            for label, statuses in WRITTEN_OUTCOMES
            if (count := sum(written[s] for s in statuses))
        ),
    )
