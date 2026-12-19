"""Respuesta extractiva: corte en frases, puntuación, elección y contexto (ADR 0021)."""

import pytest

from motor_rag.chat.domain.extractive import (
    LEXICAL_WEIGHT,
    Pick,
    Span,
    choose,
    context,
    cosine,
    embedding_text,
    rank,
    spans,
    words,
)

TEXT = (
    "## Días de vacaciones\n"
    "Al cumplir un año tienes 12 días. Después aumentan 2 días por año.\n"
    "| Antigüedad | Días |\n"
    "|---|---|\n"
    "| 3 años | 16 días |\n"
    "Artículo 4.\n"
    "¿Quién autoriza? La jefa inmediata firma el formato RH-F03."
)


def test_spans_keep_their_place_in_the_chunk() -> None:
    found = spans(TEXT, passage=2)
    assert [s.text for s in found] == [
        "Al cumplir un año tienes 12 días.",
        "Después aumentan 2 días por año.",
        "3 años · Días: 16 días",
        "La jefa inmediata firma el formato RH-F03.",
    ]
    assert all(s.passage == 2 for s in found)
    # La posición apunta al texto original, con los bordes de la tabla.
    assert [TEXT[s.start : s.end] for s in found][2] == "| 3 años | 16 días |"
    assert TEXT[found[0].start : found[0].end] == found[0].text


def test_spans_skip_headings_rules_and_short_pieces() -> None:
    texts = {s.text for s in spans(TEXT)}
    assert "Días de vacaciones" not in texts
    assert "Artículo 4." not in texts
    assert "¿Quién autoriza?" not in texts  # dos palabras
    assert "Antigüedad · Días" not in texts
    assert not any(set(t) <= set("|-: ") for t in texts)
    assert spans("") == []


TABLE = (
    "| Concepto | Nacional | Internacional |\n"
    "| --- | --- | --- |\n"
    "| Alimentos | 750 pesos. Con factura | 70 dólares |\n"
    "| Traslados |  | 40 dólares |\n"
    "\n"
    "| Suelta | sin | encabezado |\n"
    "| otra | con | más | celdas |"
)


def test_a_row_names_its_columns() -> None:
    found = spans(TABLE)
    assert [s.text for s in found] == [
        "Alimentos · Nacional: 750 pesos. Con factura · Internacional: 70 dólares",
        "Traslados · Internacional: 40 dólares",
        "Suelta · sin · encabezado",
        "otra · con · más · celdas",
    ]
    # La cita sigue apuntando a la fila tal como está en el documento.
    assert TABLE[found[1].start : found[1].end] == "| Traslados |  | 40 dólares |"
    assert context(TABLE, found[1].start, found[1].end)[1] == found[1].text


def test_embedding_text_adds_the_section() -> None:
    span = Span(0, 0, 5, "3 años · 16 días")
    assert embedding_text(span, "Días por antigüedad") == "Días por antigüedad: 3 años · 16 días"
    assert embedding_text(span, "") == "3 años · 16 días"


def test_words_ignore_accents_case_and_common_words() -> None:
    assert words("¿Cuántos DÍAS de vacaciones me tocan?") == {"dias", "vacaciones", "tocan"}


def test_cosine() -> None:
    assert cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_rank_adds_shared_words_to_similarity() -> None:
    a = Span(0, 0, 1, "Se pagan doce días de vacaciones")
    b = Span(1, 0, 1, "Otro texto cualquiera")
    picks = rank("días de vacaciones", [1.0, 0.0], [a, b], [[0.5, 0.5], [0.6, 0.4]])
    assert [p.span for p in picks] == [a, b]
    similarity = cosine([1.0, 0.0], [0.5, 0.5])
    assert picks[0].similarity == pytest.approx(similarity)
    assert picks[0].score == pytest.approx(similarity + LEXICAL_WEIGHT)


def test_rank_without_vectors_uses_words_only_and_keeps_ties_in_order() -> None:
    a = Span(0, 0, 1, "Nada que ver aquí")
    b = Span(0, 2, 3, "Tampoco esto")
    c = Span(1, 0, 1, "Las vacaciones se piden con tiempo")
    picks = rank("vacaciones", None, [a, b, c], None)
    assert [p.span for p in picks] == [c, a, b]
    assert all(p.similarity is None for p in picks)


def test_rank_needs_a_vector_per_span() -> None:
    with pytest.raises(ValueError, match="vector"):
        rank("algo", [1.0], [Span(0, 0, 1, "uno dos tres")], [])


def test_choose_takes_the_best_and_then_other_passages() -> None:
    def pick(passage: int, score: float) -> Pick:
        return Pick(Span(passage, 0, 1, "x"), score, score)

    ranked = [pick(0, 0.9), pick(0, 0.8), pick(1, 0.7), pick(2, 0.6)]
    assert choose(ranked) == [ranked[0], ranked[2]]
    assert choose(ranked, limit=3) == [ranked[0], ranked[2], ranked[3]]
    assert choose([]) == []


def test_context_stays_inside_the_paragraph() -> None:
    first, second = spans(TEXT)[:2]
    assert context(TEXT, first.start, first.end) == (
        "",
        "Al cumplir un año tienes 12 días.",
        "Después aumentan 2 días por año.",
    )
    assert context(TEXT, second.start, second.end)[0] == "Al cumplir un año tienes 12 días."
    row = spans(TEXT)[2]
    assert context(TEXT, row.start, row.end) == ("", "3 años · Días: 16 días", "")
