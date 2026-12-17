"""El extracto se centra en lo buscado y nunca corta palabras."""

from motor_rag.retrieval.domain.excerpt import excerpt, pages_label

LONG = (
    "Esta política regula los gastos de viaje de trabajo. " * 6
    + "La prima vacacional es del 35 por ciento sobre el salario. "
    + "Las vacaciones se solicitan en el portal. " * 6
)


def test_short_text_is_whole() -> None:
    result = excerpt("  Un   texto\ncorto. ", "texto")
    assert (result.text, result.cut_start, result.cut_end) == ("Un texto corto.", False, False)


def test_centers_on_the_terms_ignoring_accents() -> None:
    result = excerpt(LONG, "¿cuál es la PRIMA vacacional?", width=120)
    assert "prima vacacional" in result.text
    assert result.cut_start
    assert result.cut_end
    assert len(result.text) <= 120


def test_never_cuts_a_word() -> None:
    result = excerpt(LONG, "prima", width=100)
    words = set(LONG.split())
    assert all(word in words for word in result.text.split())


def test_without_matches_starts_at_the_beginning() -> None:
    result = excerpt(LONG, "nada parecido", width=80)
    assert LONG.startswith(result.text)
    assert not result.cut_start


def test_pages_label() -> None:
    assert pages_label(()) == ""
    assert pages_label((3,)) == "Página 3"
    assert pages_label((3, 4)) == "Páginas 3 y 4"
    assert pages_label((3, 4, 5)) == "Páginas 3 a 5"
    assert pages_label((2, 7)) == "Páginas 2 a 7"
