"""Bitácora: consulta con filtros y exportación a CSV."""

import csv
from collections.abc import Iterator
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, StreamingHttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from motor_rag.audit.api import AuditFilter
from motor_rag.insights.application import (
    audit_log,
    operation,
    quality,
    retraining,
    search_model,
    usage,
)
from motor_rag.insights.domain.usage import PERIODS
from motor_rag.insights.infrastructure.backups import backup_status
from motor_rag.insights.interface.forms import AuditFilterForm
from motor_rag.insights.interface.tasks import RETRAIN_TASK
from motor_rag.shared.domain.errors import NotFoundError, QueueDownError
from motor_rag.shared.infrastructure import queue
from motor_rag.shared.interface.request_meta import client_ip


def _viewer(request: HttpRequest) -> UUID:
    user_id = request.user.pk
    if not isinstance(user_id, UUID) or not audit_log.can_view(user_id):
        raise Http404
    return user_id


def _before(request: HttpRequest) -> int | None:
    value = request.GET.get("antes", "")
    return int(value) if value.isascii() and value.isdigit() and len(value) < 19 else None


@login_required
@never_cache
@require_GET
def audit_log_page(request: HttpRequest) -> HttpResponse:
    user_id = _viewer(request)
    form = AuditFilterForm(request.GET or None)
    criteria, known = AuditFilter(), True
    if form.is_bound and form.is_valid():
        criteria, known = form.criteria()
    try:
        page = audit_log.page(user_id, criteria, before_id=_before(request))
    except NotFoundError as missing:
        raise Http404 from missing
    query = request.GET.copy()
    query.pop("antes", None)
    context = {
        "form": form,
        "page": page,
        "unknown_person": not known,
        "filters": query.urlencode(),
        "is_first_page": _before(request) is None,
    }
    return render(request, "insights/audit_log.html", context)


class _Echo:
    def write(self, value: str) -> str:
        return value


@login_required
@never_cache
@require_GET
def audit_log_csv(request: HttpRequest) -> StreamingHttpResponse:
    user_id = _viewer(request)
    form = AuditFilterForm(request.GET or None)
    criteria = AuditFilter()
    if form.is_bound:
        if not form.is_valid():
            raise Http404
        criteria, _ = form.criteria()
    rows = audit_log.export(user_id, criteria, ip=client_ip(request))
    writer = csv.writer(_Echo())
    stream: Iterator[str] = (writer.writerow(row) for row in rows)
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    response = StreamingHttpResponse(_with_bom(stream), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="bitacora-{stamp}.csv"'
    response["Cache-Control"] = "no-store"
    return response


def _with_bom(stream: Iterator[str]) -> Iterator[str]:
    """Con BOM, Excel abre el archivo en UTF-8 y respeta los acentos."""
    yield "\ufeff"
    yield from stream


@login_required
@never_cache
@require_GET
def usage_page(request: HttpRequest) -> HttpResponse:
    """Uso y consumo de la IA (ADR 0027). Solo números: ninguna pregunta ni documento."""
    user_id = request.user.pk
    if not isinstance(user_id, UUID) or not usage.can_view(user_id):
        raise Http404
    period = usage.period_from(request.GET.get("dias", ""))
    try:
        data = usage.usage(user_id, period, timezone.now())
    except NotFoundError as missing:
        raise Http404 from missing
    return render(request, "insights/usage.html", {"usage": data, "periods": PERIODS})


@login_required
@never_cache
@require_GET
def quality_page(request: HttpRequest) -> HttpResponse:
    """Calidad de las respuestas (ADR 0028). Solo cifras: ninguna pregunta ni comentario."""
    user_id = request.user.pk
    if not isinstance(user_id, UUID) or not usage.can_view(user_id):
        raise Http404
    period = usage.period_from(request.GET.get("dias", ""))
    try:
        data = quality.quality(user_id, period, timezone.now())
        neuron = retraining.neuron(user_id)
    except NotFoundError as missing:
        raise Http404 from missing
    context = {"quality": data, "periods": PERIODS, "neuron": neuron}
    return render(request, "insights/quality.html", context)


def _admin(request: HttpRequest) -> UUID:
    user_id = request.user.pk
    if not isinstance(user_id, UUID) or not usage.can_view(user_id):
        raise Http404
    return user_id


@login_required
@never_cache
@require_GET
def operation_page(request: HttpRequest) -> HttpResponse:
    """Trabajos, fallas y cola (ADR 0029). Sin títulos ni archivos."""
    user_id = _admin(request)
    period = usage.period_from(request.GET.get("dias", ""))
    now = timezone.now()
    try:
        data = operation.operation(user_id, period, now)
    except NotFoundError as missing:
        raise Http404 from missing
    backup = backup_status()
    return render(
        request,
        "insights/operation.html",
        {
            "operation": data,
            "periods": PERIODS,
            "search_model": search_model.search_model(user_id),
            "backup": backup,
            "backup_stale": backup is not None and backup.stale(now),
        },
    )


@login_required
@require_POST
def operation_model_prepare(request: HttpRequest) -> HttpResponse:
    """Empieza o deja de preparar otro modelo de vectores (ADR 0032)."""
    user_id = _admin(request)
    ip = client_ip(request)
    try:
        if request.POST.get("accion") == "dejar":
            search_model.stop_preparing(user_id, ip=ip)
            messages.info(request, "Se dejó de preparar. Los vectores que ya tenía se conservan.")
        else:
            label = search_model.prepare(user_id, request.POST.get("modelo", ""), ip=ip)
            messages.success(
                request,
                f"Empezó a prepararse {label}. Mientras, la búsqueda sigue con el de hoy.",
            )
    except NotFoundError as missing:
        raise Http404 from missing
    return redirect("insights:operation")


@login_required
@require_POST
def operation_model_switch(request: HttpRequest) -> HttpResponse:
    """La búsqueda pasa al modelo preparado, sin detenerse (ADR 0032)."""
    user_id = _admin(request)
    try:
        label = search_model.switch(user_id, ip=client_ip(request))
    except NotFoundError as missing:
        raise Http404 from missing
    except search_model.SwitchError:
        messages.error(request, "Todavía le faltan vectores. Espera a que llegue al 100 %.")
    else:
        messages.success(request, f"Desde ahora la búsqueda usa {label}.")
    return redirect("insights:operation")


@login_required
@require_POST
def operation_retry(request: HttpRequest) -> HttpResponse:
    user_id = _admin(request)
    try:
        versions = operation.retry(
            user_id, request.POST.get("causa", ""), timezone.now(), ip=client_ip(request)
        )
    except NotFoundError:
        messages.info(request, "Ya no hay versiones pendientes por esa causa.")
    except QueueDownError as error:
        messages.error(request, error.detail)
    else:
        plural = "versión" if versions == 1 else "versiones"
        messages.success(
            request, f"Se van a procesar otra vez {versions} {plural}. Tarda unos minutos."
        )
    return redirect("insights:operation")


@login_required
@require_POST
def quality_retrain(request: HttpRequest) -> HttpResponse:
    """Pide reentrenar la neurona con los votos (ADR 0031). Lo hace el worker."""
    user_id = _admin(request)
    try:
        queue.require()
    except QueueDownError as error:
        messages.error(request, error.detail)
        return redirect("insights:quality")
    with transaction.atomic():
        training_id = retraining.request_retraining(user_id, timezone.now(), ip=client_ip(request))
        if training_id is not None:
            transaction.on_commit(lambda: queue.send(RETRAIN_TASK, str(training_id)))
    if training_id is None:
        messages.info(request, "Ya hay un reentrenamiento en curso.")
    else:
        messages.success(request, "Empezó el reentrenamiento. Tarda unos minutos.")
    return redirect("insights:quality")
