"""Cómo se arma el panel de uso con lo que devuelven las consultas (ADR 0027)."""

from datetime import date

import pytest

from motor_rag.ai.api import Purpose, Spend
from motor_rag.insights.application.usage import period_from
from motor_rag.insights.domain.usage import DayCount, build_report, model_label

BGE = "@cf/baai/bge-m3"
GPT = "@cf/openai/gpt-oss-20b"
FIRST, LAST = date(2026, 12, 18), date(2026, 12, 21)


def spend(day: int, model: str, purpose: Purpose, calls: int, neurons: float) -> Spend:
    return Spend(date(2026, 12, day), model, purpose, calls, neurons)


SPENDS = [
    spend(19, BGE, Purpose.SEARCH, 10, 1.0),
    spend(19, GPT, Purpose.ANSWER, 3, 90.0),
    spend(21, BGE, Purpose.INGESTION, 40, 200.0),
    spend(21, BGE, Purpose.SEARCH, 5, 0.5),
    spend(21, GPT, Purpose.ANSWER, 1, 29.5),
]
COUNTS = [DayCount(date(2026, 12, 19), 8, 3), DayCount(date(2026, 12, 21), 2, 1)]


def test_model_label() -> None:
    assert model_label(BGE) == "bge-m3"
    assert model_label("palabras-1024") == "palabras-1024"


def test_every_day_newest_first_also_without_use() -> None:
    report = build_report(SPENDS, COUNTS, FIRST, LAST)
    assert [d.day.day for d in report.days] == [21, 20, 19, 18]
    assert report.models == ("bge-m3", "gpt-oss-20b")
    today, quiet = report.days[0], report.days[1]
    assert (today.neurons, today.total) == ((200.5, 29.5), 230.0)
    assert (today.questions, today.people, today.written) == (2, 1, 1)
    assert (quiet.neurons, quiet.total, quiet.questions, quiet.segments) == ((0.0, 0.0), 0, 0, ())
    assert (report.total, report.questions) == (321.0, 10)
    assert report.days[2].written == 3
    assert [d.day.day for d in report.used_days] == [21, 19]


def test_bars_compare_against_the_busiest_day() -> None:
    report = build_report(SPENDS, COUNTS, FIRST, LAST)
    busiest, other = report.days[0], report.days[2]
    first, second = busiest.segments
    assert (first.series, first.start) == (1, 0.0)
    assert first.width == pytest.approx(100 * 200.5 / 230)
    assert second.series == 2
    assert second.start == pytest.approx(first.width)
    assert second.width == pytest.approx(100 * 29.5 / 230)
    assert sum(s.width for s in other.segments) == pytest.approx(100 * 91 / 230)


def test_where_the_neurons_go() -> None:
    purposes = build_report(SPENDS, COUNTS, FIRST, LAST).purposes
    assert [(p.label, p.model, p.calls) for p in purposes] == [
        ("Procesar documentos", "bge-m3", 40),
        ("Escribir la respuesta", "gpt-oss-20b", 4),
        ("Buscar lo que se pregunta", "bge-m3", 15),
    ]
    assert purposes[0].share == pytest.approx(100 * 200 / 321)
    assert sum(p.share for p in purposes) == pytest.approx(100)


def test_empty() -> None:
    report = build_report([], [], FIRST, LAST)
    assert report.is_empty
    assert report.models == ()
    assert len(report.days) == 4
    assert all(d.neurons == () and d.segments == () for d in report.days)
    assert not build_report([], [DayCount(LAST, 1, 1)], FIRST, LAST).is_empty
    # Una respuesta que falló sin gastar también es uso.
    assert not build_report([spend(21, GPT, Purpose.ANSWER, 1, 0.0)], [], FIRST, LAST).is_empty


@pytest.mark.parametrize(("value", "days"), [("7", 7), ("90", 90), ("", 30), ("8", 30), ("-7", 30)])
def test_period_from(value: str, days: int) -> None:
    assert period_from(value) == days
