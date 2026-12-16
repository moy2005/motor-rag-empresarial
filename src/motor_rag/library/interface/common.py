"""Piezas que comparten las vistas de la biblioteca."""

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from django.core.files.uploadedfile import UploadedFile
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect

from motor_rag.access.api import AccessScope, scope_for
from motor_rag.library.application.ports import IncomingFile
from motor_rag.library.domain.files import FileKind, FileTooLargeError, UploadLimits
from motor_rag.library.infrastructure.inspection import ContentInspector
from motor_rag.library.infrastructure.repository import DjangoLibrary
from motor_rag.library.interface.forms import VISIBILITY_CHOICES

library = DjangoLibrary()
inspector = ContentInspector()
VISIBILITY_LABELS = dict(VISIBILITY_CHOICES)
KIND_LABELS = {kind.value: kind.label for kind in FileKind}


def go(request: HttpRequest, url: str) -> HttpResponse:
    """Con la subida con progreso (XMLHttpRequest), el navegador cambia de página solo."""
    if request.headers.get("HX-Request"):
        done = HttpResponse(status=204)
        done["HX-Redirect"] = url
        return done
    return redirect(url)


def user_scope(request: HttpRequest) -> AccessScope:
    user_id = request.user.pk
    if not isinstance(user_id, UUID):
        raise Http404
    return scope_for(user_id)


@contextmanager
def received(upload: UploadedFile, limits: UploadLimits) -> Iterator[IncomingFile]:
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
