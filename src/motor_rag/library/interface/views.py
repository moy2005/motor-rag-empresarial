"""Biblioteca: listado y subida. La vista solo traduce; las reglas están en `application/`."""

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.uploadedfile import UploadedFile
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from motor_rag.access.api import AccessScope, acting_as, department_names, scope_for
from motor_rag.library.application.catalog import editable_departments, recent_documents
from motor_rag.library.application.ports import IncomingFile
from motor_rag.library.application.upload import upload_document
from motor_rag.library.domain.files import MEGABYTE, FileKind, FileTooLargeError, UploadLimits
from motor_rag.library.infrastructure.inspection import ContentInspector
from motor_rag.library.infrastructure.repository import DjangoLibrary
from motor_rag.library.infrastructure.storage import key_for
from motor_rag.library.infrastructure.wiring import storage, upload_limits
from motor_rag.library.interface.forms import VISIBILITY_CHOICES, UploadForm
from motor_rag.library.interface.uploads import TOO_LARGE
from motor_rag.shared.domain.errors import DomainError, NotFoundError
from motor_rag.shared.interface.request_meta import client_ip

library = DjangoLibrary()
inspector = ContentInspector()
VISIBILITY_LABELS = dict(VISIBILITY_CHOICES)
KIND_LABELS = {kind.value: kind.label for kind in FileKind}


def _scope(request: HttpRequest) -> AccessScope:
    user_id = request.user.pk
    if not isinstance(user_id, UUID):
        raise Http404
    return scope_for(user_id)


@contextmanager
def _received(upload: UploadedFile, limits: UploadLimits) -> Iterator[IncomingFile]:
    """Copia el archivo a disco temporal, cortando en cuanto pasa del límite."""
    with tempfile.TemporaryDirectory(prefix="docta-") as folder:
        path = Path(folder) / "archivo"
        written = 0
        with path.open("wb") as target:
            for chunk in upload.chunks():
                written += len(chunk)
                if written > limits.max_bytes:
                    raise FileTooLargeError(limits.max_bytes)
                target.write(chunk)
        yield IncomingFile(filename=upload.name or "", path=path, size_bytes=written)


@login_required
@never_cache
@require_GET
def index(request: HttpRequest) -> HttpResponse:
    actor = _scope(request)
    with acting_as(actor.user_id):
        rows = recent_documents(actor, library=library)
    names = department_names({row.department_id for row in rows})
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
                }
                for row in rows
            ],
            "can_upload": bool(editable_departments(actor)),
        },
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def upload(request: HttpRequest) -> HttpResponse:
    actor = _scope(request)
    editable = editable_departments(actor)
    if not editable:
        raise Http404
    names = department_names(editable)
    choices = sorted(((str(d), names.get(d, "")) for d in editable), key=lambda c: c[1].lower())
    limits = upload_limits()
    status = 200
    form = UploadForm(request.POST or None, request.FILES or None, departments=choices)
    if request.method == "POST" and getattr(request, TOO_LARGE, False):
        form.is_valid()
        form.errors["file"] = form.error_class([FileTooLargeError(limits.max_bytes).detail])
        status = 413
    elif request.method == "POST":
        if form.is_valid():
            data = form.cleaned_data
            try:
                with _received(data["file"], limits) as incoming, acting_as(actor.user_id):
                    document = upload_document(
                        actor,
                        department_id=data["department"],
                        title=data["title"],
                        visibility=data["visibility"],
                        incoming=incoming,
                        limits=limits,
                        ip=client_ip(request),
                        inspector=inspector,
                        storage=storage(),
                        library=library,
                        key_for=key_for,
                    )
            except NotFoundError as error:
                raise Http404 from error
            except DomainError as error:
                form.add_error("title" if error.code == "invalid_title" else "file", error.detail)
            else:
                messages.success(request, f"Se subió «{document.title}».")
                if request.headers.get("HX-Request"):
                    # La subida con progreso usa XMLHttpRequest: el navegador cambia de página.
                    done = HttpResponse(status=204)
                    done["HX-Redirect"] = reverse("library:index")
                    return done
                return redirect("library:index")
        status = 422
    return render(
        request,
        "library/upload.html",
        {
            "form": form,
            "department_choices": choices,
            "visibility_choices": VISIBILITY_CHOICES,
            "max_megabytes": limits.max_bytes // MEGABYTE,
            "max_bytes": limits.max_bytes,
            "accept": ",".join(sorted(ext for kind in FileKind for ext in kind.extensions)),
        },
        status=status,
    )
