"""Biblioteca: listado y subida. La vista solo traduce; las reglas están en `application/`."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.uploadedfile import UploadedFile
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from motor_rag.access.api import AccessScope, acting_as, active_departments, department_names
from motor_rag.library.application.catalog import (
    PAGE_SIZE,
    editable_departments,
    find_documents,
    managed_departments,
    tags_in_use,
)
from motor_rag.library.application.documents import archive_many
from motor_rag.library.application.upload import upload_document
from motor_rag.library.domain.documents import safe_filename
from motor_rag.library.domain.files import MEGABYTE, FileKind, FileTooLargeError
from motor_rag.library.infrastructure.storage import key_for
from motor_rag.library.infrastructure.wiring import (
    ingestion_queue,
    storage,
    upload_limits,
    virus_scanner,
)
from motor_rag.library.interface.common import (
    KIND_LABELS,
    VISIBILITY_LABELS,
    go,
    inspector,
    library,
    received,
    user_scope,
)
from motor_rag.library.interface.forms import (
    MAX_FILES_PER_UPLOAD,
    VISIBILITY_CHOICES,
    BatchForm,
    SearchForm,
    UploadForm,
)
from motor_rag.library.interface.uploads import TOO_LARGE
from motor_rag.shared.domain.errors import DomainError, NotFoundError
from motor_rag.shared.interface.request_meta import client_ip


@login_required
@never_cache
@require_GET
def index(request: HttpRequest) -> HttpResponse:
    actor = user_scope(request)
    departments = [(str(d), name) for d, name in active_departments()]
    search = SearchForm(request.GET, departments=departments)
    criteria = search.criteria()
    with acting_as(actor.user_id):
        results = find_documents(actor, criteria, library=library)
        tags = tags_in_use(actor, library=library)
    rows = results.rows
    managed = managed_departments(actor)
    names = department_names({row.department_id for row in rows})
    following = request.GET.copy()
    following["antes"] = str(results.next_before) if results.next_before else ""
    return render(
        request,
        "library/index.html",
        {
            "documents": [
                {
                    "row": row,
                    "department": names.get(row.department_id, ""),
                    "visibility": VISIBILITY_LABELS.get(row.visibility, ""),
                    "kind": KIND_LABELS.get(row.kind, ""),
                    "selectable": row.department_id in managed,
                }
                for row in rows
            ],
            "search": search,
            "criteria": criteria,
            "department_choices": [("", "Todos"), *departments],
            "kind_choices": search.fields["tipo"].choices,  # type: ignore[attr-defined]
            "visibility_choices": search.fields["visibilidad"].choices,  # type: ignore[attr-defined]
            "tags": tags,
            "next_url": f"?{following.urlencode()}" if results.next_before else "",
            "can_upload": bool(editable_departments(actor)),
            "manages": bool(managed),
            "archived": criteria.archived,
        },
    )


@login_required
@never_cache
@require_POST
def batch(request: HttpRequest) -> HttpResponse:
    """Archivar o restaurar varios documentos marcados en el listado."""
    actor = user_scope(request)
    form = BatchForm(request.POST)
    ids: list[UUID] = []
    for value in request.POST.getlist("ids")[:PAGE_SIZE]:
        try:
            ids.append(UUID(value))
        except ValueError:
            continue
    restore_them = form.is_valid() and form.cleaned_data["accion"] == "restaurar"
    back = reverse("library:index") + ("?archivados=1" if restore_them else "")
    if not form.is_valid() or not ids:
        messages.warning(request, "Marca al menos un documento y elige qué hacer.")
        return redirect(back)
    with acting_as(actor.user_id):
        done, skipped = archive_many(
            actor,
            ids,
            restore_them=restore_them,
            now=timezone.now(),
            ip=client_ip(request),
            library=library,
        )
    verb = "restauraron" if restore_them else "archivaron"
    if done:
        messages.success(request, f"Se {verb} {done} documento{'s' if done != 1 else ''}.")
    if skipped:
        messages.warning(
            request,
            f"{skipped} no se {'pudieron' if skipped != 1 else 'pudo'} cambiar: "
            "solo el responsable de su departamento puede hacerlo.",
        )
    return redirect(back)


@dataclass(frozen=True, slots=True)
class UploadResult:
    filename: str
    title: str = ""
    url: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


def _upload_one(
    request: HttpRequest, actor: AccessScope, upload: UploadedFile, data: dict[str, Any], title: str
) -> UploadResult:
    """Cada archivo en su propia transacción: un fallo no deshace los demás."""
    limits = upload_limits()
    name = safe_filename(upload.name or "")
    try:
        with received(upload, limits) as incoming, acting_as(actor.user_id):
            document = upload_document(
                actor,
                department_id=data["department"],
                title=title,
                visibility=data["visibility"],
                incoming=incoming,
                limits=limits,
                now=timezone.now(),
                ip=client_ip(request),
                inspector=inspector,
                scanner=virus_scanner(),
                storage=storage(),
                library=library,
                key_for=key_for,
                queue=ingestion_queue(),
            )
    except NotFoundError as error:
        raise Http404 from error
    except DomainError as error:
        return UploadResult(filename=name, error=error.detail)
    url = reverse("library:document", args=[document.id])
    return UploadResult(filename=name, title=document.title, url=url)


def _json(result: UploadResult, status: int = 200) -> JsonResponse:
    return JsonResponse(
        {"ok": result.ok, "title": result.title, "url": result.url, "error": result.error},
        status=status if result.ok else max(status, 422),
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def upload(request: HttpRequest) -> HttpResponse:
    """Uno o varios archivos. La subida con progreso manda uno por petición y pide JSON."""
    actor = user_scope(request)
    editable = editable_departments(actor)
    if not editable:
        raise Http404
    names = department_names(editable)
    choices = sorted(((str(d), names.get(d, "")) for d in editable), key=lambda c: c[1].lower())
    limits = upload_limits()
    wants_json = "application/json" in request.headers.get("Accept", "")
    form = UploadForm(request.POST or None, departments=choices)
    files = request.FILES.getlist("file")
    file_error = ""
    results: list[UploadResult] = []
    status = 200
    if request.method == "POST":
        if getattr(request, TOO_LARGE, False):
            file_error, status = FileTooLargeError(limits.max_bytes).detail, 413
        elif not files:
            file_error, status = "Elige al menos un archivo.", 422
        elif len(files) > MAX_FILES_PER_UPLOAD:
            file_error = f"Sube hasta {MAX_FILES_PER_UPLOAD} archivos a la vez."
            status = 422
        # Si se cortó la subida, los campos que venían después no llegaron: manda el 413.
        if not form.is_valid() and status == 200:
            status = 422
        if status != 200:
            if wants_json:
                first = file_error or str(next(iter(form.errors.values()))[0])
                return _json(UploadResult(filename="", error=first), status)
        else:
            title = form.cleaned_data["title"] if len(files) == 1 else ""
            results = [_upload_one(request, actor, f, form.cleaned_data, title) for f in files]
            if wants_json:
                return _json(results[0])
            done = [r for r in results if r.ok]
            if len(results) == 1 and done:
                messages.success(request, f"Se subió «{done[0].title}».")
                return go(request, done[0].url)
            if len(results) == 1:
                file_error = results[0].error
                results = []
            status = 200 if done else 422
    return render(
        request,
        "library/upload.html",
        {
            "form": form,
            "file_error": file_error,
            "results": results,
            "uploaded": sum(1 for r in results if r.ok),
            "department_choices": choices,
            "visibility_choices": VISIBILITY_CHOICES,
            "max_megabytes": limits.max_bytes // MEGABYTE,
            "max_bytes": limits.max_bytes,
            "max_files": MAX_FILES_PER_UPLOAD,
            "accept": ",".join(sorted(ext for kind in FileKind for ext in kind.extensions)),
        },
        status=status,
    )
