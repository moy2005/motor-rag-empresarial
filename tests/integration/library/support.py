"""Utilidades de las pruebas de la biblioteca. Los archivos se fabrican aquí: nada real."""

import io
from typing import Any

import pypdfium2
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from motor_rag.access.api import acting_as
from motor_rag.access.models import Department, Membership
from motor_rag.identity.models import User
from motor_rag.library.models import Document

PASSWORD = "Prueba-larga-2026!"


def pdf_bytes(pages: int = 1) -> bytes:
    document = pypdfium2.PdfDocument.new()
    for _ in range(pages):
        document.new_page(200, 200)
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()
    return buffer.getvalue()


def person(email: str, department: Department | None = None, role: str = "") -> User:
    user = User.objects.create_user(email, email.split("@")[0].title(), PASSWORD)
    if department and role:
        Membership.objects.create(user=user, department=department, role=role)
    return user


def logged(email: str) -> Client:
    client = Client()
    client.post("/entrar/", {"email": email, "password": PASSWORD})
    return client


def send(
    client: Client, department: Department, data: bytes, name: str = "Contrato.pdf", **extra: str
):
    return client.post(
        "/biblioteca/subir/",
        {
            "file": SimpleUploadedFile(name, data),
            "department": str(department.id),
            "visibility": extra.get("visibility", "department"),
            "title": extra.get("title", ""),
        },
    )


def all_documents(as_email: str = "eva@empresa.mx") -> list[Document]:
    """Como dueño de las tablas, pero con RLS forzado: hay que fijar a alguien que lo vea todo."""
    with acting_as(User.objects.get(email=as_email).id):
        return list(Document.objects.all())


def drain(response: Any) -> bytes:
    """Lee una descarga y cierra el archivo, sin `response.close()`: ese cierra la conexión."""
    body = b"".join(response.streaming_content)
    for close in response._resource_closers:
        close()
    return body
