"""Límite de subida por persona en 24 horas (fase 9)."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone
from pytest_django.fixtures import Settings

from motor_rag.access.models import Department
from motor_rag.audit.models import AuditEvent
from motor_rag.library.interface import views
from motor_rag.library.models import FileBlob
from tests.integration.library.support import send

pytestmark = pytest.mark.django_db


def markdown(i: int, size: int = 0) -> bytes:
    return f"# Nota {i}\n".encode() + b"a" * size


def test_files_per_day(editor: Client, legal: Department, settings: Settings) -> None:
    settings.LIBRARY_DAILY_UPLOAD_FILES = 2
    for i in range(2):
        assert send(editor, legal, markdown(i), f"{i}.md").status_code in (200, 302)
    response = send(editor, legal, markdown(3), "3.md")
    page = response.content.decode()
    assert "Puedes subir 2 archivos cada 24 horas" in page
    assert FileBlob.objects.count() == 2


def test_megabytes_per_day(editor: Client, legal: Department, settings: Settings) -> None:
    settings.LIBRARY_DAILY_UPLOAD_BYTES = 1024 * 1024
    assert send(editor, legal, markdown(1, 700_000), "1.md").status_code in (200, 302)
    page = send(editor, legal, markdown(2, 700_000), "2.md").content.decode()
    assert "Puedes subir 1 MB cada 24 horas y te quedan 0 MB" in page
    assert FileBlob.objects.count() == 1


def test_the_window_moves(
    editor: Client, legal: Department, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.LIBRARY_DAILY_UPLOAD_FILES = 1
    assert send(editor, legal, markdown(1), "1.md").status_code in (200, 302)
    # La bitácora no deja cambiar fechas: es la vista la que vive 25 horas después.
    later = timezone.now() + timedelta(hours=25)
    monkeypatch.setattr(views, "timezone", SimpleNamespace(now=lambda: later))
    assert send(editor, legal, markdown(2), "2.md").status_code in (200, 302)
    assert FileBlob.objects.count() == 2


def test_a_new_version_counts_too(editor: Client, legal: Department, settings: Settings) -> None:
    settings.LIBRARY_DAILY_UPLOAD_FILES = 1
    send(editor, legal, markdown(1), "1.md")
    document = AuditEvent.objects.get(action="library.document_uploaded").object_id
    response = editor.post(
        f"/biblioteca/{document}/version/", {"file": SimpleUploadedFile("2.md", markdown(2))}
    )
    assert "Puedes subir 1 archivo cada 24 horas" in response.content.decode()


def test_one_request_never_brings_more_than_a_day(
    editor: Client, legal: Department, settings: Settings
) -> None:
    """Sin JavaScript llegan varios archivos juntos: se corta antes de escribirlos."""
    settings.LIBRARY_DAILY_UPLOAD_BYTES = 512 * 1024
    response = send(editor, legal, markdown(1, 600_000), "1.md")
    assert response.status_code == 413
    assert FileBlob.objects.count() == 0
