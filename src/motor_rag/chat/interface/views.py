"""Pantalla «Preguntar»: respuestas con frases de los documentos, sin generar texto (ADR 0021).

Funciona sin JavaScript: el formulario hace POST y vuelve a la conversación. Con HTMX, la
primera pregunta abre la conversación y las siguientes se agregan al hilo.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from motor_rag.chat.api import (
    MAX_QUESTION,
    Exchange,
    Quote,
    ask,
    conversation,
    recent_conversations,
)
from motor_rag.chat.interface.forms import AskForm
from motor_rag.retrieval.api import pages_label
from motor_rag.shared.domain.errors import DomainError, NotFoundError


@dataclass(frozen=True, slots=True)
class QuoteView:
    quote: Quote
    meta: str  # «Página 3 · Solicitud y autorización»


@dataclass(frozen=True, slots=True)
class ExchangeView:
    exchange: Exchange
    quotes: tuple[QuoteView, ...]


def _view(exchange: Exchange) -> ExchangeView:
    quotes = exchange.answer.quotes if exchange.answer else ()
    return ExchangeView(
        exchange,
        tuple(
            QuoteView(
                q,
                " · ".join(
                    part
                    for part in (pages_label(q.pages), q.section if q.section != q.title else "")
                    if part
                ),
            )
            for q in quotes
        ),
    )


def _user(request: HttpRequest) -> UUID:
    user_id = request.user.pk
    if not isinstance(user_id, UUID):
        raise Http404
    return user_id


def _page(
    request: HttpRequest,
    user_id: UUID,
    *,
    conversation_id: UUID | None,
    title: str,
    exchanges: list[Exchange],
    form: AskForm,
    status: int = 200,
) -> HttpResponse:
    context: dict[str, Any] = {
        "conversation_id": conversation_id,
        "title": title,
        "exchanges": [_view(e) for e in exchanges],
        "recent": recent_conversations(user_id),
        "form": form,
        "max_length": MAX_QUESTION,
        "action": reverse("chat:conversation", args=[conversation_id])
        if conversation_id
        else reverse("chat:new"),
    }
    return render(request, "chat/chat.html", context, status=status)


def _error(request: HttpRequest, message: str) -> HttpResponse:
    """Con HTMX, el aviso va junto a la caja de pregunta; HTMX no muestra respuestas 4xx."""
    response = render(request, "chat/_ask_error.html", {"message": message})
    response["HX-Retarget"] = "#pregunta-error"
    response["HX-Reswap"] = "innerHTML"
    return response


def _post(
    request: HttpRequest, user_id: UUID, conversation_id: UUID | None
) -> tuple[HttpResponse | None, AskForm]:
    """Responde la pregunta. Devuelve la respuesta HTTP, o el formulario con su error."""
    form = AskForm(request.POST)
    htmx = bool(request.headers.get("HX-Request"))
    if form.is_valid():
        try:
            asked = ask(user_id, form.cleaned_data["pregunta"], conversation_id=conversation_id)
        except NotFoundError:
            raise Http404 from None
        except DomainError as error:
            form.add_error("pregunta", error.detail)
        else:
            url = reverse("chat:conversation", args=[asked.conversation_id])
            if not htmx:
                return redirect(f"{url}#p-{asked.exchange.question_id}"), form
            if conversation_id is None:
                # La primera pregunta crea la conversación: se abre su página.
                opened = HttpResponse(status=204)
                opened["HX-Location"] = url
                return opened, form
            return render(
                request,
                "chat/_exchange.html",
                {
                    "item": _view(asked.exchange),
                    "degraded": asked.degraded,
                    "oob": True,
                    "max_length": MAX_QUESTION,
                },
            ), form
    if htmx:
        return _error(request, str(form.errors["pregunta"][0])), form
    return None, form


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def new_conversation(request: HttpRequest) -> HttpResponse:
    user_id = _user(request)
    form = AskForm()
    if request.method == "POST":
        response, form = _post(request, user_id, None)
        if response is not None:
            return response
    return _page(
        request,
        user_id,
        conversation_id=None,
        title="Nueva pregunta",
        exchanges=[],
        form=form,
        status=422 if form.errors else 200,
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def conversation_page(request: HttpRequest, conversation_id: UUID) -> HttpResponse:
    user_id = _user(request)
    form = AskForm()
    if request.method == "POST":
        response, form = _post(request, user_id, conversation_id)
        if response is not None:
            return response
    try:
        title, exchanges = conversation(user_id, conversation_id)
    except NotFoundError:
        raise Http404 from None
    return _page(
        request,
        user_id,
        conversation_id=conversation_id,
        title=title,
        exchanges=exchanges,
        form=form,
        status=422 if form.errors else 200,
    )
