"""Revisión de seguridad de la fase 4: amenazas A2, A7 y A13 de `docs/seguridad/amenazas.md`,
más los archivos hostiles que se descargan."""

import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from motor_rag.access.models import Department
from motor_rag.audit.models import AuditEvent
from motor_rag.library.models import FileBlob
from tests.integration.library.support import all_documents, drain, logged, pdf_bytes, person, send

pytestmark = pytest.mark.django_db


def without_ids(text: str) -> str:
    return re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "ID", text)


class TestDeduplicationRevealsNothing:
    """A13: subir un archivo que ya existe en otro departamento se ve igual que uno nuevo."""

    def test_same_answer_page_and_audit(self, editor: Client, legal: Department) -> None:
        data = pdf_bytes(3)
        send(editor, legal, data, title="Plan de despidos", visibility="restricted")
        sales = Department.objects.create(name="Ventas", slug="ventas")
        person("vic@empresa.mx", sales, "editor")
        vic = logged("vic@empresa.mx")

        repeated = send(vic, sales, data, title="Mi copia")
        fresh = send(vic, sales, pdf_bytes(4), title="Mi copia")
        assert repeated.status_code == fresh.status_code == 302
        assert FileBlob.objects.count() == 2

        page = vic.get(repeated["Location"]).content.decode()
        assert "Plan de despidos" not in page
        assert "Legal" not in page
        uploads = AuditEvent.objects.filter(action="library.document_uploaded").order_by("id")
        keys = [sorted(event.metadata) for event in uploads]
        assert keys[1] == keys[2]
        assert "Plan" not in str([event.metadata for event in uploads])

        listing = vic.get("/biblioteca/").content.decode()
        assert "Plan de despidos" not in listing


class TestHostileFiles:
    def test_filename_cannot_break_headers_or_paths(
        self, editor: Client, legal: Department, storage_dir
    ) -> None:
        name = "..\\..\\carpeta/../a<b>|c.md"
        sent = send(editor, legal, b"# Hola\n", name=name)
        assert sent.status_code == 302
        [document] = all_documents()
        response = editor.get(f"/biblioteca/{document.id}/descargar/")
        disposition = response["Content-Disposition"]
        drain(response)
        assert "\r" not in disposition
        assert "\n" not in disposition
        assert "<" not in disposition
        assert ".." not in disposition
        assert "a<b>|c" not in disposition
        stored = [path for path in storage_dir.rglob("*") if path.is_file()]
        assert all(path.resolve().is_relative_to(storage_dir.resolve()) for path in stored)

    def test_markdown_with_script_is_never_run_by_the_browser(
        self, editor: Client, legal: Department
    ) -> None:
        payload = b"# Hola\n\n<script>alert(document.cookie)</script>\n"
        send(editor, legal, payload, name="nota.md")
        [document] = all_documents()
        response = editor.get(f"/biblioteca/{document.id}/descargar/")
        assert drain(response) == payload
        assert response["Content-Disposition"].startswith("attachment;")
        assert response["X-Content-Type-Options"] == "nosniff"
        assert "sandbox" in response["Content-Security-Policy"]
        page = editor.get(f"/biblioteca/{document.id}/").content.decode()
        assert "<script>alert" not in page

    def test_line_breaks_in_the_name_never_reach_a_header(
        self, editor: Client, legal: Department
    ) -> None:
        """El analizador de Django corta el nombre; sea lo que quede, no lleva saltos de línea."""
        send(editor, legal, b"# Hola\n", name='x.md"\r\nSet-Cookie: a=b')
        for document in all_documents():
            response = editor.get(f"/biblioteca/{document.id}/descargar/")
            drain(response)
            assert "\n" not in response["Content-Disposition"]
            assert "Set-Cookie" not in response.headers

    def test_html_disguised_as_pdf_is_rejected(self, editor: Client, legal: Department) -> None:
        response = send(editor, legal, b"<html><script>x</script></html>", name="factura.pdf")
        assert response.status_code == 422
        assert all_documents() == []


class TestUploadLimits:
    """A7: el servidor no se deja llenar por una sola petición."""

    def test_too_many_files_store_nothing(self, editor: Client, legal: Department) -> None:
        files = [SimpleUploadedFile(f"{i}.md", b"# x\n") for i in range(21)]
        response = editor.post(
            "/biblioteca/subir/",
            {"file": files, "department": str(legal.id), "visibility": "department"},
        )
        assert response.status_code == 422
        assert FileBlob.objects.count() == 0

    def test_each_file_is_cut_at_the_limit(self, editor: Client, legal: Department) -> None:
        big = b"a" * (1024 * 1024 + 1)
        response = editor.post(
            "/biblioteca/subir/",
            {
                "file": [SimpleUploadedFile("ok.md", b"# ok\n"), SimpleUploadedFile("big.md", big)],
                "department": str(legal.id),
                "visibility": "department",
            },
        )
        assert response.status_code == 413
        assert FileBlob.objects.count() == 0
