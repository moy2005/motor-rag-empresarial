"""Señales de una búsqueda: con qué fuerza respondieron sus listas.

Son la entrada del modelo que decidirá si hay algo útil o hay que decir «no encontré nada»
(PLAN, fase 6). Solo números: nunca el texto de la pregunta ni el de los fragmentos.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass

from motor_rag.retrieval.domain.fusion import Candidate, Ranked, Source
from motor_rag.retrieval.domain.query import Query

# Cuántos de los primeros resultados se miran para medir el acuerdo entre listas.
TOP = 10


@dataclass(frozen=True, slots=True)
class Signals:
    semantic: bool  # hubo búsqueda por significado (la IA respondió)
    semantic_top: float  # similitud coseno del mejor fragmento; 0 si no hubo
    semantic_gap: float  # mejor menos segundo: un líder claro suele ser buena señal
    semantic_mean: float  # promedio de los primeros TOP
    lexical_top: float  # ts_rank_cd del mejor fragmento por palabras; 0 si ninguno
    lexical_count: int  # fragmentos con alguna palabra de la pregunta (hasta el límite)
    code_count: int  # fragmentos con algún código de la pregunta
    query_codes: int
    query_words: int
    agreement: float  # parte de los primeros TOP por significado que también salieron por palabras
    first_in_both: bool  # el primer resultado salió en las dos listas
    fused_top: float  # puntaje RRF del primer resultado

    def as_dict(self) -> dict[str, float | int | bool]:
        return asdict(self)


def _top(items: Sequence[Candidate]) -> float:
    return items[0].strength if items else 0.0


def measure(
    query: Query, lists: Mapping[Source, Sequence[Candidate]], fused: Sequence[Ranked]
) -> Signals:
    semantic = list(lists.get(Source.SEMANTIC, ()))
    lexical = list(lists.get(Source.LEXICAL, ()))
    codes = list(lists.get(Source.CODE, ()))
    head = semantic[:TOP]
    lexical_ids = {candidate.chunk_id for candidate in lexical}
    first = fused[0] if fused else None
    return Signals(
        semantic=Source.SEMANTIC in lists,
        semantic_top=_top(semantic),
        semantic_gap=semantic[0].strength - semantic[1].strength if len(semantic) > 1 else 0.0,
        semantic_mean=sum(c.strength for c in head) / len(head) if head else 0.0,
        lexical_top=_top(lexical),
        lexical_count=len(lexical),
        code_count=len(codes),
        query_codes=len(query.codes),
        query_words=len(query.text.split()),
        agreement=(sum(1 for c in head if c.chunk_id in lexical_ids) / len(head) if head else 0.0),
        first_in_both=bool(
            first
            and first.rank_in(Source.SEMANTIC) is not None
            and first.rank_in(Source.LEXICAL) is not None
        ),
        fused_top=first.score if first else 0.0,
    )
