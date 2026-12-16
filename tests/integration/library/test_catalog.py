"""Listado con filtros, descarga autorizada, varios archivos a la vez y acciones por lote."""

import re
from datetime import timedelta
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone

from motor_rag.access.api import acting_as
from motor_rag.access.models import Department
from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User
from motor_rag.library.application import catalog
from motor_rag.library.domain.documents import DocumentResults
from motor_rag.library.models import Document, DocumentGrant
from tests.integration.library.support import all_documents, logged, pdf_bytes, person, send

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager(legal: Department) -> Client:
    person("mario@empresa.mx", legal, "manager")
    return logged("mario@empresa.mx")


def titled(title: str) -> Document:
    return next(d for d in all_documents() if d.title == title)


def release(response: Any) -> None:
    """Cierra el archivo sin `response.close()`: ese cierra también la conexión de la prueba."""
    for close in response._resource_closers:
        close()


def tag(manager: Client, document: Document, tags: str) -> None:
    manager.post(f"/biblioteca/{document.id}/datos/", {"title": document.title, "tags": tags})


class TestFilters:
    @pytest.fixture(autouse=True)
    def library(self, editor: Client, manager: Client, legal: Department) -> None:
        send(editor, legal, pdf_bytes(), title="Política de viajes")
        send(editor, legal, b"# Guia\n", name="guia.md", title="Guía de bienvenida")
        send(editor, legal, pdf_bytes(), title="Contrato marco", visibility="organization")
        tag(manager, titled("Guía de bienvenida"), "onboarding, rh")

    @staticmethod
    def listed(page: str) -> list[str]:
        """Títulos enlazados en la tabla, en orden; ignora los avisos de la sesión."""
        return re.findall(r'<a href="/biblioteca/[0-9a-f-]{36}/">([^<]+)</a>', page)

    def titles(self, client: Client, query: str) -> list[str]:
        return sorted(self.listed(client.get(f"/biblioteca/?{query}").content.decode()))

    def test_text_matches_title_or_tag(self, editor: Client) -> None:
        assert self.titles(editor, "q=viajes") == ["Política de viajes"]
        assert self.titles(editor, "q=onboard") == ["Guía de bienvenida"]

    def test_tag_kind_and_visibility(self, editor: Client) -> None:
        assert self.titles(editor, "etiqueta=RH") == ["Guía de bienvenida"]
        assert self.titles(editor, "tipo=markdown") == ["Guía de bienvenida"]
        assert self.titles(editor, "visibilidad=organization") == ["Contrato marco"]

    def test_filters_never_widen_access(self, legal: Department) -> None:
        other = Department.objects.create(name="Ventas", slug="ventas")
        person("otto@empresa.mx", other, "reader")
        outsider = logged("otto@empresa.mx")
        assert self.titles(outsider, f"departamento={legal.id}") == ["Contrato marco"]
        assert self.titles(outsider, "visibilidad=department") == []

    def test_bad_filters_are_ignored(self, editor: Client) -> None:
        response = editor.get("/biblioteca/?departamento=xyz&tipo=exe&antes=no")
        assert response.status_code == 200
        assert len(self.titles(editor, "departamento=xyz")) == 3

    def test_empty_result_says_so(self, editor: Client) -> None:
        assert "Ningún documento coincide" in editor.get("/biblioteca/?q=zzz").content.decode()

    def test_pages_by_creation_order(self, editor: Client, monkeypatch: pytest.MonkeyPatch) -> None:
        original = catalog.find_documents

        def small(*args: Any, **kwargs: Any) -> DocumentResults:
            return original(*args, page_size=2, **kwargs)

        monkeypatch.setattr("motor_rag.library.interface.views.find_documents", small)
        first = editor.get("/biblioteca/").content.decode()
        assert self.listed(first) == ["Contrato marco", "Guía de bienvenida"]
        assert "Ver más" in first
        middle = sorted(all_documents(), key=lambda d: d.id)[1]
        second = editor.get(f"/biblioteca/?antes={middle.id}").content.decode()
        assert self.listed(second) == ["Política de viajes"]
        assert "Ver más" not in second


class TestDownload:
    @pytest.fixture
    def doc(self, editor: Client, legal: Department) -> Document:
        send(editor, legal, pdf_bytes(2), title="Política de viajes")
        return titled("Política de viajes")

    def test_reader_downloads_as_attachment(self, doc: Document, legal: Department) -> None:
        person("rita@empresa.mx", legal, "reader")
        response = logged("rita@empresa.mx").get(f"/biblioteca/{doc.id}/descargar/")
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert response["Content-Disposition"].startswith("attachment;")
        assert "sandbox" in response["Content-Security-Policy"]
        assert "no-store" in response["Cache-Control"]
        assert "private" in response["Cache-Control"]
        assert b"".join(response.streaming_content).startswith(b"%PDF-")  # type: ignore[attr-defined]
        release(response)
        event = AuditEvent.objects.get(action="library.document_downloaded")
        assert event.metadata["version"] == 1
        assert "Política" not in str(event.metadata)

    def test_older_version_downloads_too(
        self, doc: Document, editor: Client, manager: Client
    ) -> None:
        editor.post(
            f"/biblioteca/{doc.id}/version/",
            {"file": SimpleUploadedFile("v2.md", b"# Segunda\n")},
        )
        active = editor.get(f"/biblioteca/{doc.id}/descargar/")
        assert active["Content-Type"].startswith("text/markdown")
        old = editor.get(f"/biblioteca/{doc.id}/versiones/1/descargar/")
        assert old["Content-Type"] == "application/pdf"
        release(active)
        release(old)
        assert editor.get(f"/biblioteca/{doc.id}/versiones/9/descargar/").status_code == 404

    def test_outsider_gets_not_found(self, doc: Document) -> None:
        other = Department.objects.create(name="Ventas", slug="ventas")
        person("otto@empresa.mx", other, "manager")
        assert logged("otto@empresa.mx").get(f"/biblioteca/{doc.id}/descargar/").status_code == 404
        assert not AuditEvent.objects.filter(action="library.document_downloaded").exists()

    def test_managing_is_not_reading(
        self, editor: Client, manager: Client, legal: Department
    ) -> None:
        send(editor, legal, pdf_bytes(), title="Expediente", visibility="restricted")
        doc = titled("Expediente")
        assert manager.get(f"/biblioteca/{doc.id}/descargar/").status_code == 404

    def test_expired_grant_stops_the_download(self, doc: Document, manager: Client) -> None:
        other = Department.objects.create(name="Ventas", slug="ventas")
        person("otto@empresa.mx", other, "reader")
        manager.post(f"/biblioteca/{doc.id}/visibilidad/", {"visibility": "restricted"})
        manager.post(f"/biblioteca/{doc.id}/accesos/", {"email": "otto@empresa.mx"})
        otto = logged("otto@empresa.mx")
        allowed = otto.get(f"/biblioteca/{doc.id}/descargar/")
        assert allowed.status_code == 200
        release(allowed)
        with acting_as(User.objects.get(email="mario@empresa.mx").id):
            DocumentGrant.objects.filter(document=doc).update(
                expires_at=timezone.now() - timedelta(minutes=1)
            )
        assert otto.get(f"/biblioteca/{doc.id}/descargar/").status_code == 404

    def test_archived_cannot_be_downloaded(self, doc: Document, manager: Client) -> None:
        manager.post(f"/biblioteca/{doc.id}/archivar/")
        assert manager.get(f"/biblioteca/{doc.id}/descargar/").status_code == 404

    def test_only_get(self, doc: Document, editor: Client) -> None:
        assert editor.post(f"/biblioteca/{doc.id}/descargar/").status_code == 405


class TestManyFiles:
    def post(self, client: Client, legal: Department, files: list[tuple[str, bytes]], **kw: str):
        return client.post(
            "/biblioteca/subir/",
            {
                "file": [SimpleUploadedFile(name, data) for name, data in files],
                "department": str(legal.id),
                "visibility": "department",
                "title": kw.get("title", ""),
            },
            **({"headers": kw["headers"]} if "headers" in kw else {}),  # type: ignore[arg-type]
        )

    def test_one_bad_file_does_not_stop_the_rest(self, editor: Client, legal: Department) -> None:
        response = self.post(
            editor,
            legal,
            [("uno.pdf", pdf_bytes()), ("malo.pdf", b"no soy pdf"), ("dos.md", b"# Dos\n")],
            title="Se ignora",
        )
        page = response.content.decode()
        assert response.status_code == 200
        assert "Se subieron 2 de 3" in page
        assert "malo.pdf" in page
        assert sorted(d.title for d in all_documents()) == ["dos", "uno"]

    def test_too_many_files(self, editor: Client, legal: Department) -> None:
        files = [(f"f{i}.md", b"# x\n") for i in range(21)]
        response = self.post(editor, legal, files)
        assert response.status_code == 422
        assert "hasta 20 archivos" in response.content.decode()
        assert all_documents() == []

    def test_progress_upload_answers_json(self, editor: Client, legal: Department) -> None:
        json = {"HX-Request": "true", "Accept": "application/json"}
        ok = self.post(editor, legal, [("uno.pdf", pdf_bytes())], headers=json)  # type: ignore[arg-type]
        assert ok.status_code == 200
        assert ok.json()["ok"] is True
        assert ok.json()["url"].startswith("/biblioteca/")
        bad = self.post(editor, legal, [("malo.pdf", b"no")], headers=json)  # type: ignore[arg-type]
        assert bad.status_code == 422
        assert bad.json() == {"ok": False, "title": "", "url": "", "error": bad.json()["error"]}
        assert bad.json()["error"]


class TestBatch:
    @pytest.fixture
    def docs(self, editor: Client, legal: Department) -> list[Document]:
        for title in ("Uno", "Dos"):
            send(editor, legal, pdf_bytes(), title=title)
        return all_documents()

    def test_manager_archives_and_restores_marked(
        self, docs: list[Document], manager: Client
    ) -> None:
        ids = [str(d.id) for d in docs]
        response = manager.post("/biblioteca/lote/", {"accion": "archivar", "ids": ids})
        assert response.status_code == 302
        assert all(d.archived_at for d in all_documents("mario@empresa.mx"))
        manager.post("/biblioteca/lote/", {"accion": "restaurar", "ids": ids})
        assert not any(d.archived_at for d in all_documents("mario@empresa.mx"))
        archived = AuditEvent.objects.filter(action="library.document_archived").count()
        assert archived == 2

    def test_others_documents_are_skipped(
        self, docs: list[Document], manager: Client, editor: Client
    ) -> None:
        response = editor.post(
            "/biblioteca/lote/", {"accion": "archivar", "ids": [str(docs[0].id)]}, follow=True
        )
        assert "solo el responsable" in response.content.decode()
        assert not any(d.archived_at for d in all_documents())

    def test_nothing_marked(self, docs: list[Document], manager: Client) -> None:
        response = manager.post("/biblioteca/lote/", {"accion": "archivar"}, follow=True)
        assert "Marca al menos un documento" in response.content.decode()

    def test_checkboxes_only_for_managed(
        self, docs: list[Document], editor: Client, manager: Client
    ) -> None:
        assert 'name="ids"' in manager.get("/biblioteca/").content.decode()
        assert 'name="ids"' not in editor.get("/biblioteca/").content.decode()
