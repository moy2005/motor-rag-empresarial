"""La pregunta tal como llega: se limpia, se valida y se buscan códigos exactos en ella."""

import re
from dataclasses import dataclass

from motor_rag.shared.domain.errors import DomainError

MAX_LENGTH = 500
MAX_CODES = 5
# Signos que pegan a una palabra y no son parte del código, con comillas tipográficas.
_EDGES = "¿?¡!.,;:()[]{}\"'«»\u201c\u201d\u2018\u2019"
_SEPARATORS = re.compile(r"[-/.:]")
_RUNS = re.compile(r"[^\W\d_]+|\d+")


class EmptyQueryError(DomainError):
    code = "empty_query"
    title = "Escribe qué quieres buscar."


class QueryTooLongError(DomainError):
    code = "query_too_long"
    title = f"La búsqueda puede tener hasta {MAX_LENGTH} caracteres."


def _is_code(token: str) -> bool:
    """`INC-2041`, `RH-11`, `N4`, `0915/2026` o un número de tres cifras o más."""
    has_digit = any(char.isdigit() for char in token)
    if not has_digit:
        return False
    if token.isdigit():
        return len(token) >= 3
    has_letter = any(char.isalpha() for char in token)
    return has_letter or bool(_SEPARATORS.search(token))


def code_pattern(code: str) -> str:
    """Expresión regular de PostgreSQL que encuentra el código como palabra completa.

    Entre letras y números acepta cualquier separador o ninguno: `FIN07` encuentra `FIN-07`.
    Solo lleva letras y dígitos del código, así que no hace falta escapar nada.
    """
    body = "[-/.: ]?".join(_RUNS.findall(code))
    return f"(^|[^[:alnum:]]){body}([^[:alnum:]]|$)"


@dataclass(frozen=True, slots=True)
class Query:
    text: str
    codes: tuple[str, ...]

    @classmethod
    def parse(cls, raw: str) -> "Query":
        text = " ".join(raw.split())
        if not text:
            raise EmptyQueryError
        if len(text) > MAX_LENGTH:
            raise QueryTooLongError
        codes: list[str] = []
        for word in text.split():
            token = word.strip(_EDGES)
            if _is_code(token) and token.casefold() not in {c.casefold() for c in codes}:
                codes.append(token)
        return cls(text=text, codes=tuple(codes[:MAX_CODES]))
