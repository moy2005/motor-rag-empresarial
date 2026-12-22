"""Las funciones que usan los índices de palabras y códigos (ADR 0019).

Corren como `motor_search`, que omite RLS: por eso se prueba aquí, sin la regla de la
aplicación, que por su cuenta solo devuelven lo que la persona de la transacción puede leer.
"""

from typing import Any
from uuid import UUID

import pytest
from django.db import connection

from motor_rag.access.api import acting_as
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.domain.corpus import can_read
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.identity.api import user_id_by_email
from motor_rag.retrieval.domain.query import code_pattern

pytestmark = pytest.mark.django_db

TEXT = "vacaciones política prima días"


def call(function: str, query: Any, *, limit: int = 50, departments: Any = None) -> list[Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT chunk_id, document_id, strength FROM {function}(%s, %s::uuid[], %s)",  # noqa: S608
            [query, departments, limit],
        )
        return list(cursor.fetchall())


def user(corpus: Corpus, key: str) -> UUID:
    person = corpus.organization.person(key)
    assert person is not None
    found = user_id_by_email(person.email)
    assert found is not None
    return found


def terms_in(chunk_ids: list[UUID], text: str) -> dict[UUID, int]:
    """Cuántos términos distintos de `text` tiene cada fragmento (con RLS de la persona)."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT c.id, count(*)
            FROM chunk c,
                 unnest(string_to_array(plainto_tsquery('es_motor_rag', %s)::text, ' & ')) t
            WHERE c.id = ANY(%s) AND c.content_tsv @@ t::tsquery
            GROUP BY c.id
            """,
            [text, chunk_ids],
        )
        return dict(cursor.fetchall())


def test_without_a_person_they_return_nothing(
    loaded_corpus: tuple[Corpus, LoadReport],
) -> None:
    assert call("search_lexical", TEXT) == []
    assert call("search_codes", [code_pattern("RH-11")]) == []


def test_each_person_gets_only_what_they_can_read(
    loaded_corpus: tuple[Corpus, LoadReport],
) -> None:
    corpus, report = loaded_corpus
    codes = {document_id: code for code, document_id in report.documents.items()}
    documents = {document.code: document for document in corpus.documents}
    broad = "política procedimiento contrato reporte informe presupuesto sueldo acta nivel"
    patterns = [code_pattern(code) for code in ["RH-11", "N4", "JL-0915/2026", "809"]]
    leaks, found = [], 0
    for person in corpus.organization.people:
        with acting_as(user(corpus, person.key)):
            rows = call("search_lexical", broad, limit=500)
            rows += call("search_codes", patterns, limit=500)
        found += len(rows)
        for _, document_id, _ in rows:
            if not can_read(person, documents[codes[document_id]]):
                leaks.append(f"{person.key} -> {codes[document_id]}")
    assert leaks == []
    assert found > 0


def test_many_matches_prefer_two_words(loaded_corpus: tuple[Corpus, LoadReport]) -> None:
    corpus, _ = loaded_corpus
    with acting_as(user(corpus, "lucia")):
        everything = call("search_lexical", TEXT, limit=1000)
        few = call("search_lexical", TEXT, limit=3)
        counts = terms_in([row[0] for row in everything], TEXT)
    with_two = [row for row in everything if counts[row[0]] >= 2]
    assert len(with_two) >= 3
    assert len(with_two) < len(everything)
    # Con muchas coincidencias de dos palabras, solo esas, en el mismo orden.
    assert few == with_two[:3]


def test_few_matches_keep_any_word(loaded_corpus: tuple[Corpus, LoadReport]) -> None:
    corpus, _ = loaded_corpus
    with acting_as(user(corpus, "lucia")):
        everything = call("search_lexical", TEXT, limit=1000)
        counts = terms_in([row[0] for row in everything], TEXT)
        with_two = sum(1 for n in counts.values() if n >= 2)
        # Si no alcanzan las de dos palabras, sale lo mismo que con cualquier palabra.
        assert call("search_lexical", TEXT, limit=with_two + 1) == everything[: with_two + 1]
    assert any(n == 1 for n in counts.values())


@pytest.mark.parametrize(
    "text", ["de la y", "o'brien", "c:\\temp\\x días", "a & b | !c", "'; DROP TABLE chunk; --"]
)
def test_odd_text_never_breaks_the_query(
    loaded_corpus: tuple[Corpus, LoadReport], text: str
) -> None:
    corpus, _ = loaded_corpus
    with acting_as(user(corpus, "lucia")):
        assert isinstance(call("search_lexical", text), list)


def test_department_filter_inside(loaded_corpus: tuple[Corpus, LoadReport]) -> None:
    corpus, report = loaded_corpus
    with acting_as(user(corpus, "lucia")):
        everything = call("search_lexical", TEXT, limit=1000)
        with connection.cursor() as cursor:
            cursor.execute("SELECT department_id FROM document WHERE id = %s", [everything[0][1]])
            [(department_id,)] = cursor.fetchall()
            only = call("search_lexical", TEXT, limit=1000, departments=[department_id])
            cursor.execute(
                "SELECT count(DISTINCT department_id) FROM document WHERE id = ANY(%s)",
                [[row[1] for row in only]],
            )
            [(departments,)] = cursor.fetchall()
    assert 0 < len(only) < len(everything)
    assert departments == 1
    assert report.documents


def test_the_role_cannot_log_in_and_owns_only_the_functions() -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT rolcanlogin, rolbypassrls, rolsuper FROM pg_roles"
            " WHERE rolname = 'motor_search'"
        )
        assert cursor.fetchone() == (False, True, False)
        cursor.execute(
            """
            SELECT p.proname, p.prosecdef, p.proconfig
            FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner
            WHERE r.rolname = 'motor_search' ORDER BY 1
            """
        )
        rows = cursor.fetchall()
        cursor.execute(
            "SELECT has_schema_privilege('motor_search', 'public', 'CREATE'),"
            " has_table_privilege('motor_search', 'chunk', 'INSERT, UPDATE, DELETE'),"
            " has_table_privilege('motor_search', 'message', 'INSERT, UPDATE, DELETE'),"
            " has_table_privilege('motor_search', 'ingestion_job', 'INSERT, UPDATE, DELETE')"
        )
        assert cursor.fetchone() == (False, False, False, False)
    # La búsqueda y las cifras de los paneles de uso, calidad y operación (ADR 0019, 0027-0029).
    assert [name for name, _, _ in rows] == [
        "chat_answers_by_day",
        "chat_questions_by_day",
        "chat_votes_by_day",
        "ingestion_embedding_coverage",
        "ingestion_failures",
        "ingestion_open_jobs",
        "search_codes",
        "search_lexical",
        "search_votes_by_day",
    ]
    for _, definer, config in rows:
        assert definer
        assert "search_path=public, pg_temp" in config


def test_reading_vectors_never_lists_every_readable_chunk() -> None:
    """Sin `OFFSET 0` en la política, cada búsqueda armaba la lista de todos los fragmentos que
    la persona puede leer (ADR 0036). El plan lo muestra como «hashed SubPlan»."""
    with connection.cursor() as cursor:
        cursor.execute("EXPLAIN SELECT count(*) FROM chunk_embedding")
        plan = [row[0] for row in cursor.fetchall()]
    rule = next(line for line in plan if "Filter:" in line)
    assert "SubPlan" in rule
    assert "hashed" not in rule
