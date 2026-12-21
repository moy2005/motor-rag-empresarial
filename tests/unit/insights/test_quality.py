"""Cómo se arma el panel de calidad con lo que devuelven las consultas (ADR 0028)."""

from datetime import date

import pytest

from motor_rag.chat.api import AnswersDay, Mode, Reason, Status, VotesDay
from motor_rag.insights.domain.quality import build_quality
from motor_rag.retrieval.api import SearchVotesDay

D19, D20, D21 = date(2026, 12, 19), date(2026, 12, 20), date(2026, 12, 21)
ANSWERS = [
    AnswersDay(D19, Mode.EXTRACTIVE, Status.ANSWERED, 6),
    AnswersDay(D19, Mode.EXTRACTIVE, Status.NO_EVIDENCE, 2),
    AnswersDay(D21, Mode.EXTRACTIVE, Status.ANSWERED, 1),
    AnswersDay(D21, Mode.EXTRACTIVE, Status.UNCLEAR, 3),
    AnswersDay(D19, Mode.WRITTEN, Status.ANSWERED, 4),
    AnswersDay(D21, Mode.WRITTEN, Status.ANSWERED, 1),
    AnswersDay(D21, Mode.WRITTEN, Status.UNVERIFIED, 2),
    AnswersDay(D21, Mode.WRITTEN, Status.WRITING, 1),
]
VOTES = [
    VotesDay(D19, Mode.EXTRACTIVE, True, None, 5, 0),
    VotesDay(D19, Mode.EXTRACTIVE, False, Reason.WRONG, 1, 1),
    VotesDay(D21, Mode.EXTRACTIVE, False, Reason.OFF_TOPIC, 2, 0),
    VotesDay(D21, Mode.WRITTEN, True, None, 3, 0),
    VotesDay(D21, Mode.WRITTEN, False, None, 1, 0),  # votó «no» sin decir por qué
]
SEARCH = [SearchVotesDay(D20, True, 4), SearchVotesDay(D21, True, 2)]


def test_unanswered_questions_per_day() -> None:
    report = build_quality(ANSWERS, VOTES, SEARCH, D21)
    assert [d.day for d in report.days] == [D21, D19]  # el 20 no tuvo preguntas
    today, before = report.days
    assert (today.total, today.unanswered, today.unanswered_share) == (4, 3, 75.0)
    assert (before.total, before.unanswered, before.unanswered_share) == (8, 2, 25.0)
    period = report.period
    assert (period.day, period.total, period.unanswered) == (D21, 12, 5)
    assert period.unanswered_share == pytest.approx(100 * 5 / 12)


def test_votes_and_reasons() -> None:
    report = build_quality(ANSWERS, VOTES, SEARCH, D21)
    assert [(v.label, v.helpful, v.unhelpful) for v in report.votes] == [
        ("Frases del documento", 5, 3),
        ("Respuesta escrita", 3, 1),
        ("Búsqueda", 6, 0),
    ]
    assert report.votes[0].helpful_share == pytest.approx(62.5)
    assert report.votes[2].helpful_share == 100.0
    assert [(r.label, r.count) for r in report.reasons] == [
        ("No responde lo que se preguntó", 2),
        ("Le falta información", 0),
        ("El dato está mal o ya cambió", 1),
        ("Otra cosa", 1),
    ]
    assert (report.unhelpful, report.commented) == (4, 1)


def test_how_written_answers_end() -> None:
    report = build_quality(ANSWERS, VOTES, SEARCH, D21)
    assert [(r.label, r.count) for r in report.written] == [
        ("Respondida con citas comprobadas", 5),
        ("Descartada: no se pudo comprobar", 2),
        ("Sin terminar", 1),
    ]


def test_empty() -> None:
    report = build_quality([], [], [], D21)
    assert report.is_empty
    assert report.days == ()
    assert report.period.unanswered_share == 0.0
    assert all(v.total == 0 and v.helpful_share == 0.0 for v in report.votes)
    assert report.unhelpful == 0
    assert not build_quality([], [], [SearchVotesDay(D21, False, 1)], D21).is_empty
