"""Pantalla de búsqueda: pasajes de los documentos que la persona puede leer, sin LLM.

Funciona sin JavaScript (GET normal). Con HTMX, el formulario pide solo la lista de resultados.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.views.decorators.vary import vary_on_headers

from motor_rag.access.api import active_departments, department_names
from motor_rag.retrieval.api import MAX_LENGTH, Degradation, Passage, search
from motor_rag.retrieval.domain.excerpt import Excerpt, excerpt, pages_label
from motor_rag.retrieval.interface.forms import FIRST_PAGE, MORE, SearchForm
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
                more_url=f"?{more.urlencode()}"
                if limit == FIRST_PAGE and len(result.passages) == FIRST_PAGE
                else "",
            )
    template = "retrieval/_results.html" if partial else "retrieval/search.html"
    return render(request, template, context)
