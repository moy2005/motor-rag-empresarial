import io
import zipfile
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, transaction
from django.test import Client

from motor_rag.access.api import acting_as
from motor_rag.access.models import Department
from motor_rag.audit.models import AuditEvent
from motor_rag.library.models import Document, DocumentGrant, DocumentVersion, FileBlob
from tests.integration.library.support import (
    all_documents,
    logged,
    pdf_bytes,
    person,
    send,
)

pytestmark = pytest.mark.django_db


def test_editor_uploads_a_pdf(editor: Client, legal: Department, storage_dir: Path) -> None:
    data = pdf_bytes(2)
    response = send(editor, legal, data)
    assert response.status_code == 302
    [document] = all_documents()
    assert response["Location"] == f"/biblioteca/{document.id}/"
    assert document.title == "Contrato"
    with acting_as(document.created_by_id):
        version = DocumentVersion.objects.get(document=document)
    assert version.is_active
    assert version.version_number == 1
    blob = FileBlob.objects.get()
    assert (blob.page_count, blob.mime_type) == (2, "application/pdf")
    assert (storage_dir / blob.storage_key).read_bytes() == data
    event = AuditEvent.objects.get(action="library.document_uploaded")
    assert event.object_id == str(document.id)
    assert event.metadata["pages"] == 2
    page = editor.get(response["Location"]).content.decode()
    assert "Se subió «Contrato»." in page


def test_same_content_is_stored_once(editor: Client, legal: Department) -> None:
    data = pdf_bytes()
    send(editor, legal, data, title="Primero")
    send(editor, legal, data, title="Segundo")
    assert len(all_documents()) == 2
    assert FileBlob.objects.count() == 1


def test_fake_extension_shows_a_clear_error(editor: Client, legal: Department) -> None:
    response = send(editor, legal, b"# hola\n", name="informe.pdf")
    assert response.status_code == 422
    assert "La extensión del archivo no coincide con su contenido." in response.content.decode()
    assert FileBlob.objects.count() == 0


def test_too_large_is_cut_while_arriving(editor: Client, legal: Department) -> None:
    response = send(editor, legal, b"a" * (2 * 1024 * 1024), name="grande.md")
    assert response.status_code == 413
    assert "más de 1 MB" in response.content.decode()
    assert FileBlob.objects.count() == 0


def test_restricted_upload_grants_the_uploader(editor: Client, legal: Department) -> None:
    send(editor, legal, pdf_bytes(), visibility="restricted")
    [document] = all_documents()
    assert DocumentGrant.objects.get(document=document).user_id == document.created_by_id


def test_readers_cannot_upload(legal: Department) -> None:
    person("rita@empresa.mx", legal, "reader")
    client = logged("rita@empresa.mx")
    assert client.get("/biblioteca/subir/").status_code == 404
    assert send(client, legal, pdf_bytes()).status_code == 404
    assert "Subir documento" not in client.get("/biblioteca/").content.decode()


def test_editor_cannot_upload_to_another_department(editor: Client) -> None:
    hr = Department.objects.create(name="RH", slug="rh")
    response = send(editor, hr, pdf_bytes())
    assert response.status_code == 422
    assert FileBlob.objects.count() == 0


def test_list_follows_the_read_rules(editor: Client, legal: Department) -> None:
    send(editor, legal, pdf_bytes(1), title="Para el departamento")
    send(editor, legal, pdf_bytes(2), title="Para todos", visibility="organization")
    send(editor, legal, pdf_bytes(3), title="Restringido", visibility="restricted")
    person("rita@empresa.mx", legal, "reader")
    person("omar@empresa.mx")
    reader = logged("rita@empresa.mx").get("/biblioteca/").content.decode()
    outsider = logged("omar@empresa.mx").get("/biblioteca/").content.decode()
    assert "Para el departamento" in reader
    assert "Para todos" in reader
    assert "Restringido" not in reader
    assert "Para todos" in outsider
    assert "Para el departamento" not in outsider
    assert "Restringido" not in outsider


def test_database_refuses_documents_from_non_editors(legal: Department) -> None:
    reader = person("rita@empresa.mx", legal, "reader")
    with (
        acting_as(reader.id),
        pytest.raises(DatabaseError, match="row-level security"),
        transaction.atomic(),
    ):
        Document.objects.create(
            title="Colado", department=legal, visibility="organization", created_by=reader
        )


def test_database_hides_documents_without_access(editor: Client, legal: Department) -> None:
    send(editor, legal, pdf_bytes(), title="Interno")
    outsider = person("omar@empresa.mx")
    with acting_as(outsider.id):
        assert not Document.objects.exists()
        assert not DocumentVersion.objects.exists()
    assert not Document.objects.exists()


def test_zip_bomb_is_rejected_on_upload(editor: Client, legal: Department) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<w:document/>")
        archive.writestr("word/media/relleno.bin", b"\x00" * (20 * 1024 * 1024))
    response = send(editor, legal, buffer.getvalue(), name="bomba.docx")
    assert response.status_code == 422
    assert "se expande a un tamaño excesivo" in response.content.decode()


def test_upload_reads_well_in_the_audit_log(editor: Client, legal: Department) -> None:
    send(editor, legal, pdf_bytes(2))
    person("aldo@empresa.mx").__class__.objects.filter(email="aldo@empresa.mx").update(
        platform_role="auditor"
    )
    page = logged("aldo@empresa.mx").get("/gestion/bitacora/").content.decode()
    assert "Subió un documento" in page
    assert "Legal" in page
    assert "Solo el departamento" in page
    assert "Contrato" not in page


def test_upload_with_progress_redirects_through_a_header(editor: Client, legal: Department) -> None:
    response = editor.post(
        "/biblioteca/subir/",
        {
            "file": SimpleUploadedFile("Guia.pdf", pdf_bytes()),
            "department": str(legal.id),
            "visibility": "department",
            "title": "",
        },
        headers={"HX-Request": "true"},
    )
    assert response.status_code == 204
    [document] = all_documents()
    assert response["HX-Redirect"] == f"/biblioteca/{document.id}/"
    assert "Se subió «Guia»." in editor.get(response["HX-Redirect"]).content.decode()


def test_upload_page_carries_the_limit_for_the_browser(editor: Client) -> None:
    page = editor.get("/biblioteca/subir/").content.decode()
    assert 'data-max-bytes="1048576"' in page
    assert "de hasta 1 MB" in page
