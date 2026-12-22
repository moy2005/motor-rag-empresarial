"""Pantalla «Preguntar»: respuestas con frases de los documentos, sin generar texto (ADR 0021),
y la respuesta escrita por el modelo cuando alguien la pide (ADR 0023).

Funciona sin JavaScript: el formulario hace POST y vuelve a la conversación. Con HTMX, la
primera pregunta abre la conversación y las siguientes se agregan al hilo.
"""

from typing import Any
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest, QueryDict
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.views.decorators.vary import vary_on_headers

from motor_rag.access.api import active_departments
from motor_rag.chat.api import (
    MAX_QUESTION,
    CitedPage,
    Exchange,
    ask,
    cited_page,
    conversation,
    rate,
    recent_conversations,
    request_written,
    write,
    writing_quota,
    written_exchange,
)
from motor_rag.chat.interface.forms import AskForm, VoteForm
from motor_rag.chat.interface.presenter import (
    degraded_notice,
    view_of,
    vote_context,
    written_context,
)
from motor_rag.shared.domain.errors import DomainError, NotFoundError


def _user(request: HttpRequest) -> UUID:
    user_id = request.user.pk
    if not isinstance(user_id, UUID):
        raise Http404
    return user_id


def _ask_form(data: QueryDict | None = None) -> AskForm:
    departments = [(str(d), name) for d, name in active_departments()]
    return AskForm(data, departments=departments)


def _places(form: AskForm, exchanges: list[Exchange]) -> list[dict[str, Any]]:
    """Dónde se puede buscar. Queda marcado lo que se acaba de enviar o, si no, lo de la
    última pregunta."""
    if form.is_bound:
        chosen = set(form["donde"].value() or ())
    else:
        chosen = {str(p.id) for p in exchanges[-1].places} if exchanges else set()
    choices = form.fields["donde"].choices  # type: ignore[attr-defined]
    return [{"id": d, "name": name, "chosen": d in chosen} for d, name in choices]


def _page(
    request: HttpRequest,
    user_id: UUID,
    *,
    conversation_id: UUID | None,
    title: str,
    exchanges: list[Exchange],
    form: AskForm,
    status: int = 200,
    viewer: dict[str, Any] | None = None,
    write_error: tuple[UUID, str] | None = None,
) -> HttpResponse:
    refused, reason = write_error or (None, "")
    context: dict[str, Any] = {
        "conversation_id": conversation_id,
        "title": title,
        "exchanges": [view_of(e, reason if e.question_id == refused else "") for e in exchanges],
        "quota": writing_quota(user_id),
        "recent": recent_conversations(user_id),
        "form": form,
        "places": _places(form, exchanges),
        "max_length": MAX_QUESTION,
        "viewer": viewer,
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
    form = _ask_form(request.POST)
    htmx = bool(request.headers.get("HX-Request"))
    if form.is_valid():
        try:
            asked = ask(
                user_id,
                form.cleaned_data["pregunta"],
                conversation_id=conversation_id,
                department_ids=form.cleaned_data["donde"],
            )
        except NotFoundError:
            raise Http404 from None
        except DomainError as error:
            form.add_error("pregunta", error.detail)
        else:
            url = reverse("chat:conversation", args=[asked.conversation_id])
            notice = degraded_notice(user_id, asked.degraded)
            if notice and (not htmx or conversation_id is None):
                messages.warning(request, " ".join(notice))  # se ve en la página que se abre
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
                    **written_context(user_id, asked.exchange),
                    "degraded": notice,
                    "oob": True,
                    "max_length": MAX_QUESTION,
                },
            ), form
    if htmx:
        return _error(request, form.first_error), form
    return None, form


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def new_conversation(request: HttpRequest) -> HttpResponse:
    user_id = _user(request)
    form = _ask_form()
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
    form = _ask_form()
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


@login_required
@never_cache
@require_POST
def write_answer(request: HttpRequest, question_id: UUID) -> HttpResponse:
    """Pide la respuesta escrita. Con HTMX la escribe el WebSocket; sin JavaScript, aquí."""
    user_id = _user(request)
    htmx = bool(request.headers.get("HX-Request"))
    error, status = "", 200
    try:
        try:
            message_id = request_written(user_id, question_id)
            if not htmx:
                write(user_id, message_id)
        except NotFoundError:
            raise
        except DomainError as refused:
            error, status = refused.detail, refused.status
        conversation_id, exchange = written_exchange(user_id, question_id)
        if htmx:
            context = written_context(user_id, exchange, write_error=error)
            return render(request, "chat/_written.html", context)
        if not error:
            url = reverse("chat:conversation", args=[conversation_id])
            return redirect(f"{url}#escrita-{question_id}")
        title, exchanges = conversation(user_id, conversation_id)
    except NotFoundError:
        raise Http404 from None
    return _page(
        request,
        user_id,
        conversation_id=conversation_id,
        title=title,
        exchanges=exchanges,
        form=_ask_form(),
        status=status,
        write_error=(question_id, error),
    )


@login_required
@never_cache
@require_POST
def vote_answer(request: HttpRequest, message_id: UUID) -> HttpResponse:
    """«¿Te sirvió?» de una respuesta (ADR 0025)."""
    form = VoteForm(request.POST)
    if not form.is_valid():  # la pantalla no permite enviarlo así
        return HttpResponseBadRequest("Opinión no válida.", content_type="text/plain")
    try:
        conversation_id, vote = rate(
            _user(request),
            message_id,
            helpful=form.cleaned_data["sirvio"],
            reason=form.cleaned_data["motivo"],
            comment=form.cleaned_data["comentario"],
        )
    except NotFoundError:
        raise Http404 from None
    if request.headers.get("HX-Request"):
        label = request.POST.get("de") == "escrita"
        context = {"vote": vote_context(message_id, vote, written=label)}
        return render(request, "chat/_vote.html", context)
    url = reverse("chat:conversation", args=[conversation_id])
    return redirect(f"{url}#voto-{message_id}")


# La imagen se coloca en un lienzo de este ancho; las marcas usan sus mismas unidades.
CANVAS = 1000
MARGIN = 4  # aire alrededor de la frase marcada


def _rects(found: CitedPage, height: int) -> list[dict[str, int]]:
    rects = []
    for area in found.page.areas:
        x0, y0 = round(area.x0 * CANVAS) - MARGIN, round(area.y0 * height) - MARGIN
        x1, y1 = round(area.x1 * CANVAS) + MARGIN, round(area.y1 * height) + MARGIN
        rects.append({"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})
    return rects


def _viewer(message_id: UUID, marker: int, found: CitedPage, *, as_text: bool) -> dict[str, Any]:
    page = found.page
    base = reverse("chat:citation", args=[message_id, marker])
    showing_text = as_text or not found.has_image or found.image_failed

    def url(number: int, *, text: bool) -> str:
        return f"{base}?pagina={number}" + ("&texto=1" if text else "")

    context: dict[str, Any] = {
        "cite": f"{message_id}-{marker}",
        "marker": marker,
        "passage": found.passage,
        "page": page,
        "as_text": showing_text,
        "image_failed": found.image_failed,
        "only_text": not found.has_image,
        "toggle_url": url(page.number, text=not showing_text),
        "cited_url": url(page.cited_number, text=as_text),
        "prev_url": url(page.number - 1, text=as_text) if page.number > 1 else "",
        "next_url": url(page.number + 1, text=as_text) if page.number < page.total else "",
    }
    if showing_text:
        start, end = page.marked or (len(page.text), len(page.text))
        context.update(before=page.text[:start], marked=page.text[start:end], after=page.text[end:])
        context["found"] = page.marked is not None
    elif page.size is not None:
        height = round(CANVAS * page.size[1] / page.size[0])
        rects = _rects(found, height)
        context.update(
            canvas=CANVAS,
            height=height,
            rects=rects,
            found=bool(rects),
            # Al abrir se desplaza hasta aquí: un poco antes de la frase, para ver su contexto.
            focus=max(0, min(r["y"] for r in rects) - CANVAS // 8) if rects else 0,
        )
    return context


@login_required
@never_cache
# La misma URL da la conversación con el visor abierto o solo el visor.
@vary_on_headers("HX-Request")
@require_GET
def citation_page(request: HttpRequest, message_id: UUID, marker: int) -> HttpResponse:
    """La página de una fuente, con la frase citada marcada."""
    user_id = _user(request)
    raw = request.GET.get("pagina", "")
    number = int(raw) if raw.isascii() and raw.isdigit() and len(raw) < 7 else None
    as_text = request.GET.get("texto") == "1"
    try:
        conversation_id, found = cited_page(
            user_id, message_id, marker, number=number, image=not as_text
        )
        viewer = (
            _viewer(message_id, marker, found, as_text=as_text)
            if found
            else {"cite": f"{message_id}-{marker}", "revoked": True}
        )
        viewer["conversation_url"] = reverse("chat:conversation", args=[conversation_id])
        if request.headers.get("HX-Request"):
            return render(request, "chat/_viewer.html", {"viewer": viewer})
        title, exchanges = conversation(user_id, conversation_id)
    except NotFoundError:
        raise Http404 from None
    return _page(
        request,
        user_id,
        conversation_id=conversation_id,
        title=title,
        exchanges=exchanges,
        form=_ask_form(),
        viewer=viewer,
    )
