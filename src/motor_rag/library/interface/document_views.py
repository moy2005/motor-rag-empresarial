"""Página de un documento y sus acciones. Las vistas solo traducen; las reglas están
en `application/documents.py`. Cada acción corre dentro de `acting_as`."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from motor_rag.access.api import (
    AccessScope,
    acting_as,
    active_departments,
    active_person_by_email,
    department_names,
)
from motor_rag.identity.api import names_by_id
from motor_rag.library.application import documents as cases
from motor_rag.library.domain.documents import DocumentPage, VersionStatus
from motor_rag.library.domain.files import MEGABYTE, FileKind, FileStoreDownError, FileTooLargeError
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
    VISIBILITY_CHOICES,
    DetailsForm,
    GrantForm,
    PurgeForm,
    VisibilityForm,
)
from motor_rag.library.interface.uploads import TOO_LARGE
from motor_rag.shared.domain.errors import DomainError, NotFoundError
from motor_rag.shared.interface.request_meta import client_ip

type Forms = dict[str, forms.Form]


def _department_choices() -> list[tuple[str, str]]:
    return [(str(department_id), name) for department_id, name in active_departments()]


def _context(page: DocumentPage, bound: Forms) -> dict[str, Any]:
    document = page.document
    people = names_by_id(
        {document.created_by}
        | {version.uploaded_by for version in page.versions}
        | {grant.user_id for grant in page.grants if grant.user_id}
    )
    departments = department_names(
        {document.department_id}
        | {grant.department_id for grant in page.grants if grant.department_id}
    )
    now = timezone.now()
    limits = upload_limits()
    defaults: Forms = {
        "details_form": DetailsForm(
            initial={"title": document.title, "tags": ", ".join(document.tags)}
        ),
        "visibility_form": VisibilityForm(initial={"visibility": document.visibility}),
        "grant_form": GrantForm(departments=_department_choices()),
        "purge_form": PurgeForm(),
        "version_form": forms.Form(),
        "retry_form": forms.Form(),
    }
    return {
        "page": page,
        "document": document,
        "department": departments.get(document.department_id, ""),
        "visibility_label": VISIBILITY_LABELS.get(document.visibility, ""),
        "created_by": people.get(document.created_by, ""),
        "versions": [
            {
                "row": version,
                "kind": KIND_LABELS.get(version.kind, ""),
                "uploaded_by": people.get(version.uploaded_by, ""),
            }
            for version in page.versions
        ],
        "grants": [
            {
                "row": grant,
                "recipient": people.get(grant.user_id, "")
                if grant.user_id
                else departments.get(grant.department_id, "")
                if grant.department_id
                else "",
                "is_person": grant.user_id is not None,
                "current": grant.is_current(now),
            }
            for grant in page.grants
        ],
        "has_active": any(version.is_active for version in page.versions),
        "processing": any(version.status == VersionStatus.PROCESSING for version in page.versions),
        "visibility_choices": VISIBILITY_CHOICES,
        "department_choices": [("", "Ninguno"), *_department_choices()],
        "max_megabytes": limits.max_bytes // MEGABYTE,
        "max_bytes": limits.max_bytes,
        "accept": ",".join(sorted(ext for kind in FileKind for ext in kind.extensions)),
        **defaults,
        **bound,
    }


def _show(
    request: HttpRequest, actor: AccessScope, document_id: UUID, bound: Forms, status: int
) -> HttpResponse:
    """Un formulario inválido también vuelve aquí: sin acceso, 404 igual que al entrar."""
    try:
        with acting_as(actor.user_id):
            page = cases.document_page(actor, document_id, library=library, now=timezone.now())
    except NotFoundError as error:
        raise Http404 from error
    return render(request, "library/document.html", _context(page, bound), status=status)


def _url(document_id: UUID) -> str:
    return reverse("library:document", args=[document_id])


def _act(
    request: HttpRequest,
    document_id: UUID,
    form: forms.Form,
    name: str,
    run: Callable[[AccessScope, dict[str, Any]], str],
    field: str | None = None,
) -> HttpResponse:
    """Valida el formulario, ejecuta la acción y vuelve a la página del documento.

    Con un error de la regla, la página se muestra de nuevo con el mensaje junto al campo.
    """
    actor = user_scope(request)
    if form.is_valid():
        try:
            with acting_as(actor.user_id):
                message = run(actor, form.cleaned_data)
        except NotFoundError as error:
            raise Http404 from error
        except DomainError as error:
            form.add_error(field, error.detail)
        else:
            if message:
                messages.success(request, message)
            return go(request, _url(document_id))
    return _show(request, actor, document_id, {name: form}, status=422)


@login_required
@never_cache
@require_GET
def document(request: HttpRequest, document_id: UUID) -> HttpResponse:
    return _show(request, user_scope(request), document_id, {}, status=200)


@login_required
@never_cache
@require_POST
def new_version(request: HttpRequest, document_id: UUID) -> HttpResponse:
    actor = user_scope(request)
    limits = upload_limits()
    form = forms.Form(request.POST)
    upload = request.FILES.get("file")
    if getattr(request, TOO_LARGE, False):
        form.add_error(None, FileTooLargeError(limits.max_bytes).detail)
    elif upload is None:
        form.add_error(None, "Elige un archivo.")
    else:
        try:
            with received(upload, limits) as incoming, acting_as(actor.user_id):
                number = cases.upload_version(
                    actor,
                    document_id,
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
            form.add_error(None, error.detail)
        else:
            messages.success(
                request,
                f"Se subió la versión {number}. Será la activa cuando termine de procesarse.",
            )
            return go(request, _url(document_id))
    status = 413 if getattr(request, TOO_LARGE, False) else 422
    return _show(request, actor, document_id, {"version_form": form}, status=status)


@login_required
@never_cache
@require_POST
def retry(request: HttpRequest, document_id: UUID, number: int) -> HttpResponse:
    def run(actor: AccessScope, _data: dict[str, Any]) -> str:
        cases.retry_version(
            actor,
            document_id,
            number,
            now=timezone.now(),
            ip=client_ip(request),
            library=library,
            queue=ingestion_queue(),
        )
        return f"Se volverá a procesar la versión {number}."

    return _act(request, document_id, forms.Form(request.POST), "retry_form", run)


@login_required
@never_cache
@require_POST
def details(request: HttpRequest, document_id: UUID) -> HttpResponse:
    def run(actor: AccessScope, data: dict[str, Any]) -> str:
        cases.update_details(
            actor,
            document_id,
            title=data["title"],
            tags=data["tags"],
            now=timezone.now(),
            ip=client_ip(request),
            library=library,
        )
        return "Se guardaron los cambios."

    form = DetailsForm(request.POST)
    return _act(request, document_id, form, "details_form", run, field="tags")


@login_required
@never_cache
@require_POST
def visibility(request: HttpRequest, document_id: UUID) -> HttpResponse:
    def run(actor: AccessScope, data: dict[str, Any]) -> str:
        cases.change_visibility(
            actor,
            document_id,
            data["visibility"],
            now=timezone.now(),
            ip=client_ip(request),
            library=library,
        )
        return "Se cambió quién lo puede leer."

    return _act(request, document_id, VisibilityForm(request.POST), "visibility_form", run)


@login_required
@never_cache
@require_POST
def grant(request: HttpRequest, document_id: UUID) -> HttpResponse:
    def run(actor: AccessScope, data: dict[str, Any]) -> str:
        cases.grant_access(
            actor,
            document_id,
            email=data["email"],
            department_id=data["department"],
            expires_on=data["expires_on"],
            now=timezone.now(),
            zone=timezone.get_current_timezone(),
            ip=client_ip(request),
            library=library,
            find_person=active_person_by_email,
            department_exists=lambda d: d in dict(active_departments()),
        )
        return "Se compartió el documento."

    form = GrantForm(request.POST, departments=_department_choices())
    return _act(request, document_id, form, "grant_form", run)


@login_required
@never_cache
@require_POST
def revoke(request: HttpRequest, document_id: UUID, grant_id: UUID) -> HttpResponse:
    def run(actor: AccessScope, _data: dict[str, Any]) -> str:
        cases.revoke_access(
            actor, document_id, grant_id, now=timezone.now(), ip=client_ip(request), library=library
        )
        return "Se quitó el acceso."

    return _act(request, document_id, forms.Form(request.POST), "revoke_form", run)


@login_required
@never_cache
@require_POST
def archive(request: HttpRequest, document_id: UUID) -> HttpResponse:
    def run(actor: AccessScope, _data: dict[str, Any]) -> str:
        cases.archive(
            actor, document_id, now=timezone.now(), ip=client_ip(request), library=library
        )
        return "Se archivó el documento. Ya no aparece en búsquedas ni respuestas."

    return _act(request, document_id, forms.Form(request.POST), "archive_form", run)


@login_required
@never_cache
@require_POST
def restore(request: HttpRequest, document_id: UUID) -> HttpResponse:
    def run(actor: AccessScope, _data: dict[str, Any]) -> str:
        cases.restore(
            actor, document_id, now=timezone.now(), ip=client_ip(request), library=library
        )
        return "Se restauró el documento."

    return _act(request, document_id, forms.Form(request.POST), "archive_form", run)


@login_required
@never_cache
@require_POST
def purge(request: HttpRequest, document_id: UUID) -> HttpResponse:
    actor = user_scope(request)
    form = PurgeForm(request.POST)
    if form.is_valid():
        try:
            with acting_as(actor.user_id):
                title = cases.purge(
                    actor,
                    document_id,
                    now=timezone.now(),
                    ip=client_ip(request),
                    library=library,
                    storage=storage(),
                    after_commit=transaction.on_commit,
                    transaction=transaction.atomic,
                )
        except NotFoundError as error:
            raise Http404 from error
        except DomainError as error:
            form.add_error(None, error.detail)
        else:
            messages.success(request, f"Se eliminó «{title}» para siempre.")
            return redirect(reverse("library:index") + "?archivados=1")
    return _show(request, actor, document_id, {"purge_form": form}, status=422)


@login_required
@never_cache
@require_GET
def download(
    request: HttpRequest, document_id: UUID, number: int | None = None
) -> HttpResponse | FileResponse:
    """Siempre como adjunto: el navegador no interpreta el archivo dentro de la aplicación."""
    actor = user_scope(request)
    try:
        with acting_as(actor.user_id):
            found = cases.prepare_download(
                actor,
                document_id,
                number,
                now=timezone.now(),
                ip=client_ip(request),
                library=library,
            )
    except NotFoundError as error:
        raise Http404 from error
    try:
        file = storage().open(found.storage_key)
    except FileStoreDownError as error:
        messages.error(request, error.detail)
        return redirect("library:document", document_id)
    response = FileResponse(
        file,
        as_attachment=True,
        filename=found.filename,
        content_type=found.mime_type,
    )
    response["Content-Security-Policy"] = "sandbox; default-src 'none'"
    response["Cache-Control"] = "private, no-store"
    return response
