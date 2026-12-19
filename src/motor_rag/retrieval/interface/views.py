"""Pantalla de búsqueda: pasajes de los documentos que la persona puede leer, sin LLM.

Funciona sin JavaScript (GET normal). Con HTMX, el formulario pide solo la lista de resultados.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    QueryDict,
)
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.vary import vary_on_headers

from motor_rag.access.api import active_departments, department_names
from motor_rag.retrieval.api import (
    MAX_LENGTH,
    Degradation,
    Passage,
    VoteExpiredError,
    search,
    vote,
    vote_ticket,
)
from motor_rag.retrieval.domain.excerpt import Excerpt, excerpt, pages_label
from motor_rag.retrieval.interface.forms import FIRST_PAGE, MORE, SearchForm, VoteForm
from motor_rag.shared.domain.errors import DomainError


@dataclass(frozen=True, slots=True)
class Item:
    passage: Passage
    excerpt: Excerpt
    meta: str


def _meta(passage: Passage, department: str) -> str:
    """Primero dónde está: «Página 3 · Solicitud y autorización · Recursos Humanos»."""
    section = passage.heading_path[-1] if passage.heading_path else ""
    if section == passage.title:
        section = ""
    return " · ".join(part for part in (pages_label(passage.pages), section, department) if part)


def _renewal() -> str:
    """La cuota de Cloudflare se renueva a las 00:00 UTC; en la hora local de la persona."""
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    moment = datetime.combine(tomorrow, time(0), tzinfo=UTC)
    return timezone.localtime(moment).strftime("%H:%M")


@login_required
@never_cache
# La misma URL da la página o solo la lista: el navegador no debe confundirlas (PLAN, 7).
@vary_on_headers("HX-Request")
@require_GET
def search_page(request: HttpRequest) -> HttpResponse:
    user_id = request.user.pk
    if not isinstance(user_id, UUID):
        raise Http404
    departments = [(str(d), name) for d, name in active_departments()]
    form = SearchForm(request.GET, departments=departments)
    # Con HTMX solo cambia la lista; al volver atrás, HTMX pide la página completa.
    partial = bool(request.headers.get("HX-Request")) and not request.headers.get(
        "HX-History-Restore-Request"
    )
    context: dict[str, Any] = {
        "form": form,
        "items": [],
        "searched": False,
        "partial": partial,
        "max_length": MAX_LENGTH,
    }
    if form.is_valid() and form.cleaned_data["q"]:
        text = form.cleaned_data["q"]
        limit = form.cleaned_data["limite"]
        try:
            result = search(
                user_id, text, limit=limit, department_ids=form.cleaned_data["departamento"]
            )
        except DomainError as error:
            form.add_error("q", error.detail)
        else:
            names = department_names({p.department_id for p in result.passages})
            more = request.GET.copy()
            more["limite"] = str(MORE)
            context.update(
                searched=True,
                query=text,
                items=[
                    Item(p, excerpt(p.content, text), _meta(p, names.get(p.department_id, "")))
                    for p in result.passages
                ],
                quota=result.degradation is Degradation.AI_QUOTA,
                unavailable=result.degradation is Degradation.AI_UNAVAILABLE,
                no_clear_answer=result.no_clear_answer,
                renewal=_renewal(),
                ticket=vote_ticket(user_id, result),
                back=request.GET.urlencode(),
                more_url=f"?{more.urlencode()}"
                if limit == FIRST_PAGE and len(result.passages) == FIRST_PAGE
                else "",
            )
    template = "retrieval/_results.html" if partial else "retrieval/search.html"
    return render(request, template, context)


def _back(raw: str) -> str:
    """La misma búsqueda. Solo conserva sus campos: nunca lleva a otro sitio."""
    sent, kept = QueryDict(raw), QueryDict(mutable=True)
    for name in SearchForm.base_fields:
        if value := sent.get(name):
            kept[name] = value
    return f"{reverse('retrieval:search')}?{kept.urlencode()}"


@login_required
@never_cache
@require_POST
def vote_search(request: HttpRequest) -> HttpResponse:
    """«¿Te sirvió?» de una búsqueda (ADR 0025)."""
    user_id = request.user.pk
    if not isinstance(user_id, UUID):
        raise Http404
    form = VoteForm(request.POST)
    if not form.is_valid():  # la pantalla no permite enviarlo así
        return HttpResponseBadRequest("Opinión no válida.", content_type="text/plain")
    data, error = form.cleaned_data, ""
    try:
        vote(user_id, data["busqueda"], helpful=data["sirvio"] == "si")
    except VoteExpiredError as expired:
        error = expired.detail
    if request.headers.get("HX-Request"):
        context = {
            "ticket": data["busqueda"],
            "back": data["volver"],
            "given": "" if error else data["sirvio"],
            "vote_error": error,
        }
        return render(request, "retrieval/_vote.html", context)
    if error:
        messages.error(request, error)
    else:
        messages.success(request, "Gracias, nos ayuda a mejorar la búsqueda.")
    return redirect(_back(data["volver"]))
