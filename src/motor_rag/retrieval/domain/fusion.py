"""Reciprocal Rank Fusion y diversificación por documento (PLAN, sección Consulta).

Cada búsqueda (vectorial, léxica, por código) da una lista ordenada. RRF suma 1/(k + puesto)
de cada lista: premia lo que sale arriba en varias, sin comparar puntajes de escalas distintas.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

RRF_K = 60


class Source(StrEnum):
    SEMANTIC = "semantic"
    LEXICAL = "lexical"
    CODE = "code"


@dataclass(frozen=True, slots=True)
class Candidate:
    chunk_id: UUID
    document_id: UUID
    # Qué tan fuerte fue la coincidencia en su propia lista: similitud coseno (significado),
    # ts_rank_cd (palabras) o cuántos códigos contiene. No se comparan entre listas: RRF
    # solo usa el puesto. Sirve para las señales de la búsqueda.
    strength: float = 0.0


@dataclass(frozen=True, slots=True)
class Ranked:
    chunk_id: UUID
    document_id: UUID
    score: float
    ranks: tuple[tuple[Source, int], ...]  # puesto en cada lista donde apareció, desde 1

    def rank_in(self, source: Source) -> int | None:
        return dict(self.ranks).get(source)


def fuse(lists: Mapping[Source, Sequence[Candidate]], k: int = RRF_K) -> list[Ranked]:
    """Une las listas. Empates: gana el mejor puesto en alguna lista y luego el id, para que
    la misma búsqueda dé siempre el mismo orden."""
    scores: dict[UUID, float] = {}
    documents: dict[UUID, UUID] = {}
    ranks: dict[UUID, list[tuple[Source, int]]] = {}
    for source in Source:
        seen: set[UUID] = set()
        for position, candidate in enumerate(lists.get(source, ()), start=1):
            if candidate.chunk_id in seen:
                continue
            seen.add(candidate.chunk_id)
            scores[candidate.chunk_id] = scores.get(candidate.chunk_id, 0.0) + 1 / (k + position)
            documents[candidate.chunk_id] = candidate.document_id
            ranks.setdefault(candidate.chunk_id, []).append((source, position))
    ordered = sorted(
        scores,
        key=lambda chunk_id: (
            -scores[chunk_id],
            min(position for _, position in ranks[chunk_id]),
            str(chunk_id),
        ),
    )
    return [
        Ranked(chunk_id, documents[chunk_id], scores[chunk_id], tuple(ranks[chunk_id]))
        for chunk_id in ordered
    ]


def diversify(ranked: Sequence[Ranked], *, per_document: int, limit: int) -> list[Ranked]:
    """Como mucho `per_document` fragmentos de un mismo documento antes de pasar a los demás.

    Lo que sobra no se pierde: va al final, en su orden, por si no hay más documentos.
    """
    if per_document < 1:
        raise ValueError("per_document debe ser al menos 1.")
    chosen: list[Ranked] = []
    later: list[Ranked] = []
    counts: dict[UUID, int] = {}
    for item in ranked:
        if counts.get(item.document_id, 0) < per_document:
            counts[item.document_id] = counts.get(item.document_id, 0) + 1
            chosen.append(item)
        else:
            later.append(item)
    return (chosen + later)[:limit]
