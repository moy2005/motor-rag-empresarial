"""Comprobar un texto del modelo contra los pasajes que recibió (ADR 0023).

El modelo dice qué pasaje respalda cada oración. Aquí se busca la frase exacta y se guarda
esa: quien lee comprueba una frase, no un pasaje entero.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from motor_rag.ai.api import AIError
from motor_rag.chat.application.ask import section_of
from motor_rag.chat.application.ports import Embedder, NewCitation
from motor_rag.chat.domain.extractive import (
    LEXICAL_WEIGHT,
    Pick,
    Span,
    embedding_text,
    rank,
    spans,
)
from motor_rag.chat.domain.written import (
    Claim,
    claims,
    figures,
    is_direct_answer,
    is_filler,
    unsupported_figures,
    unsupported_links,
    with_marks,
)
from motor_rag.retrieval.api import Passage

# Medido con el corpus de evaluación (docs/evaluacion/fase-7.md): por debajo, la frase casi
# nunca dice lo mismo que la oración.
SUPPORT = 0.6
SUPPORT_BY_WORDS = LEXICAL_WEIGHT * 0.5  # sin la IA: la mitad de las palabras
# El modelo a veces cita un pasaje por otro. Solo se corrige si el otro respalda mucho mejor.
MUCH_BETTER = 0.1


@dataclass(frozen=True, slots=True)
class Grounded:
    text: str  # con las citas numeradas por orden de aparición
    citations: tuple[NewCitation, ...]
    removed: int = 0  # oraciones que se quitaron por no tener respaldo


def _support(
    own: Sequence[int], ranked: Sequence[Pick], enough: float, said: frozenset[str]
) -> list[Pick]:
    """La mejor frase de cada pasaje que cita; o la mejor de todas, si respalda mucho mejor.

    `said`: las cifras que da la respuesta. Una frase con otras cifras no la respalda, por
    parecida que sea: «Matrimonio: 3 días con goce de sueldo» para «10 días con goce de sueldo».
    Si a las elegidas les falta una cifra, se agrega la frase que la trae."""
    good = [pick for pick in ranked if pick.score >= enough]
    brings = {pick: figures(pick.span.text) & said for pick in good}

    def is_other(pick: Pick) -> bool:
        return bool(said and figures(pick.span.text)) and not brings[pick]

    kept: list[Pick] = []
    for passage in own:
        mine = [pick for pick in good if pick.span.passage == passage]
        # La primera es la de mayor puntuación.
        best = next((p for p in mine if not is_other(p)), mine[0] if mine else None)
        if best is not None and all(best.span.text != p.span.text for p in kept):
            kept.append(best)
    top = next((p for p in good if not is_other(p)), good[0] if good else None)
    if top and (not kept or top.score > max(p.score for p in kept) + MUCH_BETTER):
        kept = [top]
    for figure in sorted(said):
        if not any(figure in brings[p] for p in kept):
            kept += [p for p in good if figure in brings[p]][:1]
    return kept


def _kept(
    found: Sequence[Claim], marks: Sequence[tuple[int, ...]], question: str
) -> list[tuple[int, ...] | None]:
    """None en lo que no se puede respaldar, y en una entrada («Los pasos son:») que se quedó
    sin nada después."""
    kept: list[tuple[int, ...] | None] = []
    follows = False
    for at, (claim, numbers) in reversed(list(enumerate(zip(found, marks, strict=True)))):
        stands = bool(numbers) or (
            (is_filler(claim, question) and (follows or not claim.is_intro))
            or (at == 0 and is_direct_answer(claim, question))
        )
        if not claim.is_intro:
            follows = stands
        kept.append(numbers if stands else None)
    return kept[::-1]


def ground(
    text: str, question: str, passages: Sequence[Passage], embedder: Embedder
) -> Grounded | None:
    """El texto con citas comprobadas, o None si no se puede respaldar.

    Se descarta si no cita nada de lo que recibió, si ninguna frase lo respalda o si trae una
    cifra, un enlace o un correo que no está en los pasajes citados ni en la pregunta. Una
    oración suelta sin respaldo se quita: es donde termina lo que ordena un documento hostil.
    """
    found = claims(text)
    cited = sorted({m for c in found for m in c.marks if 1 <= m <= len(passages)})
    if not cited:
        return None
    sources = {m: passages[m - 1] for m in cited}
    evidence = [question]
    for source in sources.values():
        evidence += [source.title, *source.heading_path, source.content]
    if any(unsupported_figures(c, evidence) or unsupported_links(c, evidence) for c in found):
        return None
    candidates: list[Span] = [s for m in cited for s in spans(sources[m].content, m)]
    if not candidates:
        return None
    texts = [embedding_text(s, section_of(sources[s.passage])) for s in candidates]
    claim_vectors: Sequence[Sequence[float] | None]
    span_vectors: Sequence[Sequence[float]] | None
    try:
        vectors = embedder.embed([*(c.text for c in found), *texts])
    except AIError:
        claim_vectors, span_vectors, enough = [None] * len(found), None, SUPPORT_BY_WORDS
    else:
        claim_vectors, span_vectors, enough = vectors[: len(found)], vectors[len(found) :], SUPPORT
    numbers: dict[tuple[int, int], int] = {}
    citations: list[NewCitation] = []
    marks: list[tuple[int, ...]] = []
    for claim, vector in zip(found, claim_vectors, strict=True):
        own = [m for m in claim.marks if m in sources]
        support = (
            []
            if is_filler(claim, question)
            else _support(
                own,
                rank(claim.text, vector, candidates, span_vectors),
                enough,
                figures(claim.text) - figures(question),
            )
        )
        mine = []
        for pick in support:
            key = (pick.span.passage, pick.span.start)
            if key not in numbers:
                numbers[key] = len(numbers) + 1
                citations.append(
                    NewCitation(
                        marker=numbers[key],
                        chunk_id=sources[pick.span.passage].chunk_id,
                        start=pick.span.start,
                        end=pick.span.end,
                        score=pick.score,
                    )
                )
            mine.append(numbers[key])
        marks.append(tuple(mine))
    if not citations:
        return None
    kept = _kept(found, marks, question)
    return Grounded(with_marks(text, found, kept), tuple(citations), kept.count(None))
