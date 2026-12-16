"""La pregunta se limpia, se valida y se buscan códigos exactos en ella."""

import re

import pytest

from motor_rag.retrieval.domain.query import (
    MAX_LENGTH,
    EmptyQueryError,
    Query,
    QueryTooLongError,
    code_pattern,
)


def matches(pattern: str, text: str) -> bool:
    """El patrón es de PostgreSQL; aquí se traduce lo justo para probarlo en Python."""
    python = pattern.replace("[:alnum:]", "^\\W_").replace("[^^\\W_]", "[\\W_]")
    return re.search(python, text, re.IGNORECASE) is not None


class TestParse:
    def test_collapses_spaces(self) -> None:
        assert Query.parse("  ¿días   de\nvacaciones? ").text == "¿días de vacaciones?"

    def test_empty(self) -> None:
        with pytest.raises(EmptyQueryError):
            Query.parse(" \n\t ")

    def test_too_long(self) -> None:
        with pytest.raises(QueryTooLongError):
            Query.parse("a" * (MAX_LENGTH + 1))

    @pytest.mark.parametrize(
        ("text", "codes"),
        [
            ("¿Qué pasó en el incidente INC-2041?", ("INC-2041",)),
            ("formato RH-11 y FIN-07", ("RH-11", "FIN-07")),
            ("expediente JL-0915/2026", ("JL-0915/2026",)),
            ("nivel N4", ("N4",)),
            ("si la VPN da el error 809", ("809",)),
            ("ISO 9001:2015", ("9001:2015",)),
            ("al cumplir 3 años", ()),
            ("vacaciones del personal", ()),
            ("«INC-2041», inc-2041 otra vez", ("INC-2041",)),
        ],
    )
    def test_finds_codes(self, text: str, codes: tuple[str, ...]) -> None:
        assert Query.parse(text).codes == codes

    def test_keeps_at_most_five_codes(self) -> None:
        assert len(Query.parse("A1 B2 C3 D4 E5 F6 G7").codes) == 5


class TestCodePattern:
    def test_whole_code_only(self) -> None:
        pattern = code_pattern("RH-11")
        assert matches(pattern, "con el formato RH-11, a más tardar")
        assert not matches(pattern, "con el formato RH-112")
        assert not matches(pattern, "el formato XRH-11")

    def test_any_separator_or_none(self) -> None:
        pattern = code_pattern("FIN07")
        assert matches(pattern, "el formato FIN-07 sirve")
        assert matches(pattern, "el formato fin 07 sirve")
        assert matches(pattern, "el formato FIN07 sirve")
