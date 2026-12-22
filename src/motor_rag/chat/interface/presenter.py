"""Lo que las plantillas del chat necesitan de una pregunta. Lo usan las vistas y el WebSocket."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from django.utils import timezone

from motor_rag.chat.api import (
    MAX_COMMENT,
    Answer,
    Block,
    Exchange,
    Quote,
    Vote,
    WritingQuota,
    writing_quota,
)
from motor_rag.chat.interface.forms import REASONS
from motor_rag.retrieval.api import Degradation, pages_label


@dataclass(frozen=True, slots=True)
class QuoteView:
    quote: Quote
    meta: str  # «Página 3 · Solicitud y autorización»


@dataclass(frozen=True, slots=True)
class PartView:
    """Un pedazo del texto escrito: texto, o una cita."""

    text: str
    source: QuoteView | None = None


@dataclass(frozen=True, slots=True)
class BlockView:
    items: tuple[tuple[PartView, ...], ...]
    is_list: bool


@dataclass(frozen=True, slots=True)
class ExchangeView:
    exchange: Exchange
    quotes: tuple[QuoteView, ...]
    written_quotes: tuple[QuoteView, ...]
    blocks: tuple[BlockView, ...]
    vote: dict[str, Any] | None
    written_vote: dict[str, Any] | None
    write_error: str = ""  # por qué no se pudo pedir la respuesta escrita


def _quotes(answer: Answer | None) -> tuple[QuoteView, ...]:
    views = []
    for quote in answer.quotes if answer else ():
        section = quote.section if quote.section != quote.title else ""
        parts = [part for part in (pages_label(quote.pages), section) if part]
        views.append(QuoteView(quote, " · ".join(parts)))
    return tuple(views)


def block_views(
    blocks: tuple[Block, ...], quotes: tuple[QuoteView, ...] = ()
) -> tuple[BlockView, ...]:
    by_marker = {q.quote.marker: q for q in quotes}
    return tuple(
        BlockView(
            tuple(
                tuple(
                    PartView(part.text, by_marker.get(part.marker) if part.marker else None)
                    for part in item
                )
                for item in block.items
            ),
            block.is_list,
        )
        for block in blocks
    )


def vote_context(message_id: UUID, vote: Vote | None, *, written: bool) -> dict[str, Any]:
    """Para `chat/_vote.html`."""
    reason = dict(REASONS).get(vote.reason or "", "") if vote else ""
    return {
        "id": message_id,
        "written": written,
        "given": vote,
        "reason": reason,
        "reasons": [("", "Elige un motivo"), *REASONS],
        "max_comment": MAX_COMMENT,
    }


def _votable(answer: Answer | None, *, written: bool) -> dict[str, Any] | None:
    if answer is None or not answer.votable:
        return None
    return vote_context(answer.id, answer.vote, written=written)


def view_of(exchange: Exchange, write_error: str = "") -> ExchangeView:
    written = exchange.written
    quotes = _quotes(written)
    return ExchangeView(
        exchange,
        _quotes(exchange.answer),
        quotes,
        block_views(written.blocks, quotes) if written else (),
        _votable(exchange.answer, written=False),
        _votable(written, written=True),
        write_error,
    )


def degraded_notice(user_id: UUID, degraded: Degradation | None) -> tuple[str, str] | None:
    """Título y texto del aviso si las frases se eligieron sin la IA."""
    how = "Elegí las frases solo por las palabras de tu pregunta."
    if degraded is None:
        return None
    if degraded is Degradation.AI_QUOTA:
        renewal = timezone.localtime(writing_quota(user_id).renews_at).strftime("%H:%M")
        return "Se agotó la cuota diaria de la IA.", f"{how} Se renueva a las {renewal}."
    return "La búsqueda por significado no respondió.", f"{how} Inténtalo en unos minutos."


def written_context(
    user_id: UUID, exchange: Exchange, *, write_error: str = "", quota: WritingQuota | None = None
) -> dict[str, Any]:
    """Para `chat/_written.html`."""
    return {
        "item": view_of(exchange, write_error),
        "quota": quota or writing_quota(user_id),
    }
