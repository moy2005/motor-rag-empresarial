"""Lo que las plantillas del chat necesitan de una pregunta. Lo usan las vistas y el WebSocket."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from motor_rag.chat.api import Answer, Block, Exchange, Quote, WritingQuota, writing_quota
from motor_rag.retrieval.api import pages_label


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


def view_of(exchange: Exchange, write_error: str = "") -> ExchangeView:
    written = exchange.written
    quotes = _quotes(written)
    return ExchangeView(
        exchange,
        _quotes(exchange.answer),
        quotes,
        block_views(written.blocks, quotes) if written else (),
        write_error,
    )


def written_context(
    user_id: UUID, exchange: Exchange, *, write_error: str = "", quota: WritingQuota | None = None
) -> dict[str, Any]:
    """Para `chat/_written.html`."""
    return {
        "item": view_of(exchange, write_error),
        "quota": quota or writing_quota(user_id),
    }
