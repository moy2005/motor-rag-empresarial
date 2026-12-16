"""Página de un documento: versiones, datos, accesos con vencimiento, archivado y purga."""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, transaction
from django.test import Client
from django.utils import timezone

from motor_rag.access.api import acting_as
from motor_rag.access.models import Department
from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User
from motor_rag.library.models import Document, DocumentGrant, DocumentVersion, FileBlob
from tests.integration.library.support import all_documents, logged, pdf_bytes, person, send

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager(legal: Department) -> Client:
    person("mario@empresa.mx", legal, "manager")
    return logged("mario@empresa.mx")


@pytest.fixture
def doc(editor: Client, legal: Department) -> Document:
    send(editor, legal, pdf_bytes(1), title="Política de viajes")
    [document] = all_documents()
    return document


def url(document: Document, action: str = "") -> str:
    return f"/biblioteca/{document.id}/{action + '/' if action else ''}"


def actions() -> list[str]:
    return list(AuditEvent.objects.order_by("id").values_list("action", flat=True))


def versions(document: Document) -> list[tuple[int, bool]]:
    with acting_as(document.created_by_id):
        rows = DocumentVersion.objects.filter(document=document).order_by("version_number")
        return [(v.version_number, v.is_active) for v in rows]


class TestPage:
    def test_reader_sees_the_page_without_admin_forms(
        self, doc: Document, legal: Department
    ) -> None:
        person("rita@empresa.mx", legal, "reader")
        page = logged("rita@empresa.mx").get(url(doc)).content.decode()
        assert "Política de viajes" in page
        assert "Subir versión nueva" not in page
        assert "Compartir" not in page
        assert "Archivar" not in page

    def test_people_without_access_get_404(self, doc: Document) -> None:
        person("omar@empresa.mx")
        person("ada@empresa.mx").__class__.objects.filter(email="ada@empresa.mx").update(
            platform_role="admin"
        )
        assert logged("omar@empresa.mx").get(url(doc)).status_code == 404
        assert logged("ada@empresa.mx").get(url(doc)).status_code == 404
        assert logged("ada@empresa.mx").post(url(doc, "archivar")).status_code == 404

    def test_editor_manages_a_restricted_document_without_reading_it(
        self, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, pdf_bytes(), title="Secreto", visibility="restricted")
        [document] = all_documents()
        person("emilio@empresa.mx", legal, "editor")
        page = logged("emilio@empresa.mx").get(url(document)).content.decode()
        assert "Administras este documento, pero no lees su contenido." in page
        assert "Subir versión nueva" in page


class TestVersions:
    def test_new_version_becomes_the_active_one(self, editor: Client, doc: Document) -> None:
        response = editor.post(
            url(doc, "version"), {"file": SimpleUploadedFile("v2.pdf", pdf_bytes(4))}
        )
        assert response["Location"] == url(doc)
        assert versions(doc) == [(1, False), (2, True)]
        notice = "Se subió la versión 2. Será la activa cuando termine de procesarse."
        assert notice in editor.get(url(doc)).content.decode()
        assert actions()[-1] == "library.version_uploaded"

    def test_invalid_file_keeps_the_active_version(self, editor: Client, doc: Document) -> None:
        response = editor.post(
            url(doc, "version"), {"file": SimpleUploadedFile("v2.pdf", b"# texto")}
        )
        assert response.status_code == 422
        assert "La extensión del archivo no coincide" in response.content.decode()
        assert versions(doc) == [(1, True)]

    def test_readers_cannot_upload_versions(self, doc: Document, legal: Department) -> None:
        person("rita@empresa.mx", legal, "reader")
        response = logged("rita@empresa.mx").post(
            url(doc, "version"), {"file": SimpleUploadedFile("v2.pdf", pdf_bytes())}
        )
        assert response.status_code == 404
        assert versions(doc) == [(1, True)]


class TestDetails:
    def test_editor_renames_and_tags(self, editor: Client, doc: Document) -> None:
        response = editor.post(
            url(doc, "datos"), {"title": "  Viajes 2026 ", "tags": "Viajes, políticas, viajes, ,"}
        )
        assert response.status_code == 302
        page = editor.get(url(doc)).content.decode()
        assert "Viajes 2026" in page
        assert page.count('class="tag"') == 2
        assert actions()[-2:] == ["library.document_renamed", "library.tags_changed"]

    def test_too_many_tags_show_an_error(self, editor: Client, doc: Document) -> None:
        tags = ", ".join(f"t{n}" for n in range(11))
        response = editor.post(url(doc, "datos"), {"title": "X", "tags": tags})
        assert response.status_code == 422
        assert "Usa hasta 10 etiquetas" in response.content.decode()

    def test_editors_cannot_manage_access(self, editor: Client, doc: Document) -> None:
        assert (
            editor.post(url(doc, "visibilidad"), {"visibility": "organization"}).status_code == 404
        )
        assert editor.post(url(doc, "archivar")).status_code == 404
        response = editor.post(url(doc, "accesos"), {"email": "eva@empresa.mx"})
        assert response.status_code == 404


class TestAccess:
    def test_manager_shares_until_a_date(self, manager: Client, doc: Document) -> None:
        person("omar@empresa.mx")
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        response = manager.post(
            url(doc, "accesos"), {"email": "omar@empresa.mx", "expires_on": tomorrow}
        )
        assert response.status_code == 302
        outsider = logged("omar@empresa.mx")
        assert outsider.get(url(doc)).status_code == 200
        assert "Política de viajes" in outsider.get("/biblioteca/").content.decode()
        event = AuditEvent.objects.filter(action="library.access_granted").get()
        assert event.metadata["expires_on"] == tomorrow

    def test_expired_access_stops_working_at_once(self, manager: Client, doc: Document) -> None:
        omar = person("omar@empresa.mx")
        manager.post(url(doc, "accesos"), {"email": "omar@empresa.mx"})
        outsider = logged("omar@empresa.mx")
        assert outsider.get(url(doc)).status_code == 200
        # Cambiar el vencimiento es cosa del responsable: la base lo exige también aquí.
        with acting_as(User.objects.get(email="mario@empresa.mx").id):
            DocumentGrant.objects.filter(user=omar).update(
                expires_at=timezone.now() - timedelta(seconds=1)
            )
        assert outsider.get(url(doc)).status_code == 404
        assert "Política de viajes" not in outsider.get("/biblioteca/").content.decode()
        with acting_as(omar.id):
            assert not Document.objects.exists()

    def test_department_access(self, manager: Client, doc: Document) -> None:
        hr = Department.objects.create(name="RH", slug="rh")
        person("helena@empresa.mx", hr, "reader")
        manager.post(url(doc, "accesos"), {"department": str(hr.id)})
        assert logged("helena@empresa.mx").get(url(doc)).status_code == 200

    @pytest.mark.parametrize(
        ("data", "message"),
        [
            ({"email": "nadie@empresa.mx"}, "No hay una cuenta activa con ese correo."),
            ({}, "Elige una persona o un departamento, solo uno."),
            (
                {"email": "eva@empresa.mx", "expires_on": "2000-01-01"},
                "La fecha de vencimiento debe ser hoy o posterior.",
            ),
        ],
    )
    def test_invalid_shares_explain_why(
        self, manager: Client, doc: Document, data: dict[str, str], message: str
    ) -> None:
        response = manager.post(url(doc, "accesos"), data)
        assert response.status_code == 422
        assert message in response.content.decode()
        assert not DocumentGrant.objects.filter(document=doc).exists()

    def test_revoke(self, manager: Client, doc: Document) -> None:
        person("omar@empresa.mx")
        manager.post(url(doc, "accesos"), {"email": "omar@empresa.mx"})
        grant = DocumentGrant.objects.get(document=doc)
        manager.post(url(doc, f"accesos/{grant.id}/quitar"))
        assert actions()[-1] == "library.access_revoked"
        assert logged("omar@empresa.mx").get(url(doc)).status_code == 404

    def test_visibility_change(self, manager: Client, doc: Document) -> None:
        person("omar@empresa.mx")
        manager.post(url(doc, "visibilidad"), {"visibility": "organization"})
        assert logged("omar@empresa.mx").get(url(doc)).status_code == 200
        event = AuditEvent.objects.get(action="library.visibility_changed")
        assert event.metadata["previous_visibility"] == "department"

    def test_database_refuses_grants_from_editors(self, doc: Document) -> None:
        eva = User.objects.get(email="eva@empresa.mx")
        omar = person("omar@empresa.mx")
        with (
            acting_as(eva.id),
            pytest.raises(DatabaseError, match="row-level security"),
            transaction.atomic(),
        ):
            DocumentGrant.objects.create(document=doc, user=omar, granted_by=eva)


class TestArchive:
    def test_archive_hides_and_restore_brings_back(
        self, manager: Client, doc: Document, legal: Department
    ) -> None:
        person("rita@empresa.mx", legal, "reader")
        reader = logged("rita@empresa.mx")
        manager.post(url(doc, "archivar"))
        assert reader.get(url(doc)).status_code == 404
        assert "Política de viajes" not in manager.get("/biblioteca/").content.decode()
        archived = manager.get("/biblioteca/?archivados=1").content.decode()
        assert "Política de viajes" in archived
        manager.post(url(doc, "restaurar"))
        assert reader.get(url(doc)).status_code == 200
        assert actions()[-2:] == ["library.document_archived", "library.document_restored"]

    def test_archived_view_is_only_for_managers(self, editor: Client, doc: Document) -> None:
        page = editor.get("/biblioteca/?archivados=1").content.decode()
        assert "No hay documentos archivados" in page


class TestPurge:
    def test_only_archived_documents_can_be_purged(self, manager: Client, doc: Document) -> None:
        response = manager.post(url(doc, "eliminar"), {"confirm": "on"})
        assert response.status_code == 422
        assert "Primero archiva el documento." in response.content.decode()

    def test_purge_needs_confirmation(self, manager: Client, doc: Document) -> None:
        manager.post(url(doc, "archivar"))
        response = manager.post(url(doc, "eliminar"))
        assert response.status_code == 422
        assert "Marca la casilla para confirmar." in response.content.decode()

    def test_purge_removes_everything_unused(
        self,
        manager: Client,
        doc: Document,
        storage_dir: Path,
        django_capture_on_commit_callbacks: Any,
    ) -> None:
        [blob] = FileBlob.objects.all()
        assert blob.version_count == 1
        manager.post(url(doc, "archivar"))
        # El archivo se borra del almacén solo cuando la transacción se confirma.
        with django_capture_on_commit_callbacks(execute=True):
            response = manager.post(url(doc, "eliminar"), {"confirm": "on"})
        assert response["Location"] == "/biblioteca/?archivados=1"
        assert not all_documents("mario@empresa.mx")
        assert not FileBlob.objects.exists()
        assert not (storage_dir / blob.storage_key).exists()
        event = AuditEvent.objects.get(action="library.document_purged")
        assert (event.metadata["versions"], event.metadata["files_deleted"]) == (1, 1)

    def test_purge_keeps_files_used_by_other_departments(
        self, manager: Client, doc: Document, storage_dir: Path
    ) -> None:
        # Otro departamento sube el mismo archivo; el responsable de Legal no lo ve.
        hr = Department.objects.create(name="RH", slug="rh")
        person("hugo@empresa.mx", hr, "editor")
        with acting_as(doc.created_by_id):
            data = (storage_dir / FileBlob.objects.get().storage_key).read_bytes()
        send(logged("hugo@empresa.mx"), hr, data, title="Copia de RH")
        [blob] = FileBlob.objects.all()
        assert blob.version_count == 2
        manager.post(url(doc, "archivar"))
        manager.post(url(doc, "eliminar"), {"confirm": "on"})
        blob.refresh_from_db()
        assert blob.version_count == 1
        assert (storage_dir / blob.storage_key).exists()
        assert [d.title for d in all_documents("hugo@empresa.mx")] == ["Copia de RH"]


def test_sharing_reads_well_in_the_audit_log(manager: Client, doc: Document) -> None:
    hr = Department.objects.create(name="Recursos Humanos", slug="rh")
    manager.post(url(doc, "accesos"), {"department": str(hr.id)})
    person("aldo@empresa.mx").__class__.objects.filter(email="aldo@empresa.mx").update(
        platform_role="auditor"
    )
    page = logged("aldo@empresa.mx").get("/gestion/bitacora/").content.decode()
    assert "Compartió un documento" in page
    assert "Para el departamento: Recursos Humanos" in page
    assert "Política de viajes" not in page
