"""Reglas de las conversaciones: título y validación de la pregunta."""

import pytest

from motor_rag.chat.domain.conversation import (
    MAX_QUESTION,
    TITLE_LENGTH,
    EmptyQuestionError,
    QuestionTooLongError,
    clean_question,
    title_for,
)
from motor_rag.retrieval.api import MAX_LENGTH


def test_title_is_the_first_question_cut_at_a_word() -> None:
    assert title_for("  ¿Cuántos   días me tocan? ") == "¿Cuántos días me tocan?"
    long = "palabra " * 30
    title = title_for(long)
    assert len(title) <= TITLE_LENGTH
    assert title.endswith("palabra…")


def test_question_is_cleaned_and_checked() -> None:
    assert clean_question(" ¿Qué es\nRH-11? ") == "¿Qué es RH-11?"
    with pytest.raises(EmptyQuestionError):
        clean_question("  \n ")
    with pytest.raises(QuestionTooLongError):
        clean_question("a" * (MAX_QUESTION + 1))


def test_a_question_fits_in_a_search() -> None:
    """La pregunta se busca tal cual: no puede ser más larga de lo que acepta la búsqueda."""
    assert MAX_QUESTION == MAX_LENGTH
