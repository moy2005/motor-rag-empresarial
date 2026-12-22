"""Con antivirus configurado, nada se guarda sin pasar por él (ADR 0034)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from pytest_django.fixtures import Settings

from motor_rag.access.models import Department
from motor_rag.audit.models import AuditEvent
from motor_rag.library.models import FileBlob
from tests.fixtures.clamd import THREAT, closed_address, fake_clamd
from tests.integration.library.support import send

pytestmark = pytest.mark.django_db


def test_without_antivirus_nothing_changes(editor: Client, legal: Department) -> None:
    assert send(editor, legal, b"# Nota\n", "nota.md").status_code in (200, 302)
    assert FileBlob.objects.count() == 1


def test_a_clean_file_is_saved(editor: Client, legal: Department, settings: Settings) -> None:
    with fake_clamd() as clamd:
        settings.CLAMAV_ADDRESS = clamd.address
        assert send(editor, legal, b"# Nota\n", "nota.md").status_code in (200, 302)
    assert clamd.received == [b"# Nota\n"]
    assert FileBlob.objects.count() == 1


def test_a_threat_is_not_saved(editor: Client, legal: Department, settings: Settings) -> None:
    with fake_clamd() as clamd:
        settings.CLAMAV_ADDRESS = clamd.address
        page = send(editor, legal, b"# Nota\n" + THREAT, "nota.md").content.decode()
    assert "El antivirus encontró una amenaza" in page
    assert not FileBlob.objects.exists()
    assert not AuditEvent.objects.filter(action="library.document_uploaded").exists()


def test_a_silent_antivirus_blocks_uploads(
    editor: Client, legal: Department, settings: Settings
) -> None:
    settings.CLAMAV_ADDRESS = closed_address()
    page = send(editor, legal, b"# Nota\n", "nota.md").content.decode()
    assert "El antivirus no pudo revisar el archivo" in page
    assert not FileBlob.objects.exists()


def test_new_versions_are_scanned(editor: Client, legal: Department, settings: Settings) -> None:
    send(editor, legal, b"# Nota\n", "nota.md")
    document = AuditEvent.objects.get(action="library.document_uploaded").object_id
    with fake_clamd() as clamd:
        settings.CLAMAV_ADDRESS = clamd.address
        response = editor.post(
            f"/biblioteca/{document}/version/",
            {"file": SimpleUploadedFile("v2.md", b"# Nota 2\n" + THREAT)},
        )
    assert response.status_code == 422
    assert "El antivirus encontró una amenaza" in response.content.decode()
    assert FileBlob.objects.count() == 1
