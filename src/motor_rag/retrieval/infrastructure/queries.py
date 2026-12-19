"""Query Object de la búsqueda (PLAN, sección 6): el SQL vive aquí, aislado y probado.

Cada consulta filtra por las versiones activas que la persona puede leer, con la misma regla
que la biblioteca (`readable_versions_sql`). Además corre dentro de `acting_as`, así que RLS
vuelve a filtrar `chunk`, `chunk_embedding`, `page` y `document` (ADR 0010 y 0018).
"""

import json
from collections.abc import Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID

from django.db import connection

from motor_rag.access.api import ReadFilter
from motor_rag.ai.api import EmbeddingModel
from motor_rag.library.api import readable_versions_sql
from motor_rag.retrieval.domain.fusion import Candidate, Ranked
from motor_rag.retrieval.domain.results import Passage

# Cuántos vecinos explora HNSW por consulta. Con iterative_scan sigue buscando si el filtro
# de permisos descarta resultados, en vez de devolver menos (pgvector 0.8 o más).
EF_SEARCH = 100


def _vector(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.7g}" for value in values) + "]"


def _rows(sql: str, params: Sequence[Any]) -> list[tuple[Any, ...]]:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return list(cursor.fetchall())


def _candidates(rows: list[tuple[Any, ...]]) -> list[Candidate]:
    return [
        Candidate(chunk_id, document_id, float(strength))
        for chunk_id, document_id, strength in rows
    ]


class PostgresChunkIndex:
    def semantic(
        self,
        read: ReadFilter,
        model: EmbeddingModel,
        vector: list[float],
        *,
        limit: int,
        department_ids: frozenset[UUID] | None,
    ) -> list[Candidate]:
        found = _rows(
            "SELECT id FROM embedding_model WHERE provider = %s AND name = %s",
            [model.provider, model.name],
        )
        if not found:
            return []  # nada se ha vectorizado con este modelo
        allowed, params = readable_versions_sql(read, department_ids)
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL hnsw.iterative_scan = strict_order")
            cursor.execute("SELECT set_config('hnsw.ef_search', %s, true)", [str(EF_SEARCH)])
        # La distancia se calcula dos veces con la misma expresión: así el ORDER BY sigue
        # usando el índice HNSW. Similitud = 1 - distancia coseno.
        sql = f"""
            SELECT c.id, v.document_id, 1 - (e.embedding <=> %s::vector)
            FROM chunk_embedding e
            JOIN chunk c ON c.id = e.chunk_id
            JOIN document_version v ON v.id = c.version_id
            WHERE e.embedding_model_id = %s
              AND c.version_id IN ({allowed})
            ORDER BY e.embedding <=> %s::vector, c.id
            LIMIT %s
        """  # noqa: S608 (`allowed` lo arma el ORM, con parámetros)
        literal = _vector(vector)
        return _candidates(_rows(sql, [literal, found[0][0], *params, literal, limit]))

    def lexical(
        self, read: ReadFilter, text: str, *, limit: int, department_ids: frozenset[UUID] | None
    ) -> list[Candidate]:
        # Cualquier palabra sirve (OR): una pregunta completa casi nunca tiene todas sus
        # palabras en un mismo fragmento. ts_rank_cd premia los que tienen más y más juntas.
        # Con muchas coincidencias, la función prefiere las que tienen al menos dos (ADR 0019).
        return self._matches("search_lexical", text, read, limit, department_ids)

    def codes(
        self,
        read: ReadFilter,
        patterns: Sequence[str],
        *,
        limit: int,
        department_ids: frozenset[UUID] | None,
    ) -> list[Candidate]:
        if not patterns:
            return []
        return self._matches("search_codes", list(patterns), read, limit, department_ids)

    @staticmethod
    def _matches(
        function: str,
        query: str | list[str],
        read: ReadFilter,
        limit: int,
        department_ids: frozenset[UUID] | None,
    ) -> list[Candidate]:
        """Palabras y códigos usan sus índices dentro de una función de la base, que aplica
        la regla de lectura a la persona de la transacción (ADR 0019). Aquí se vuelve a
        filtrar con la regla de la aplicación: cada barrera detiene sola lo que no se lee."""
        allowed, params = readable_versions_sql(read, department_ids)
        departments = None if department_ids is None else list(department_ids)
        sql = f"""
            SELECT h.chunk_id, h.document_id, h.strength
            FROM {function}(%s, %s::uuid[], %s) h
            WHERE h.version_id IN ({allowed})
            ORDER BY h.strength DESC, h.chunk_id
        """  # noqa: S608 (`function` es una de dos constantes; `allowed` lo arma el ORM)
        return _candidates(_rows(sql, [query, departments, limit, *params]))

    def passages(self, read: ReadFilter, ranked: Sequence[Ranked]) -> list[Passage]:
        found = self.by_id(read, [item.chunk_id for item in ranked])
        return [
            replace(found[item.chunk_id], ranked=item) for item in ranked if item.chunk_id in found
        ]

    def by_id(self, read: ReadFilter, chunk_ids: Sequence[UUID]) -> dict[UUID, Passage]:
        """Los fragmentos que la persona puede leer, sin orden de búsqueda."""
        if not chunk_ids:
            return {}
        allowed, params = readable_versions_sql(read)
        sql = f"""
            SELECT c.id, c.version_id, v.document_id, d.title, d.department_id,
                   c.heading_path::text, c.content,
                   ARRAY(SELECT DISTINCT p.page_number
                         FROM chunk_region r JOIN page p ON p.id = r.page_id
                         WHERE r.chunk_id = c.id ORDER BY 1),
                   (SELECT count(*) FROM page p WHERE p.version_id = c.version_id)
            FROM chunk c
            JOIN document_version v ON v.id = c.version_id
            JOIN document d ON d.id = v.document_id
            WHERE c.id = ANY(%s::uuid[])
              AND c.version_id IN ({allowed})
        """  # noqa: S608
        found = {}
        for row in _rows(sql, [list(chunk_ids), *params]):
            chunk_id, version_id, document_id, title, department_id, headings, content = row[:7]
            pages, total = row[7:]
            # Sin coordenadas (Markdown, Word sin LibreOffice) solo se sabe la página si hay una.
            known = tuple(pages) or ((1,) if total == 1 else ())
            found[chunk_id] = Passage(
                chunk_id=chunk_id,
                document_id=document_id,
                version_id=version_id,
                title=title,
                department_id=department_id,
                heading_path=tuple(json.loads(headings or "[]")),
                content=content,
                pages=known,
            )
        return found
