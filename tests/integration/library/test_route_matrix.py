"""Cierre de la fase 4: nadie abre ni cambia documentos ajenos por ninguna ruta.

Recorre todas las rutas de la biblioteca que reciben un documento, con datos válidos y vacíos,
como cada persona sin permiso. Cada respuesta debe ser igual a la de un documento que no
existe, y el documento debe quedar intacto. Una ruta nueva sin fila aquí hace fallar la prueba.
"""

import re
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import URLPattern, get_resolver

from motor_rag.access.api import acting_as
from motor_rag.access.models import Department
from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User
from motor_rag.library.models import Document, DocumentGrant, DocumentTag, DocumentVersion
from tests.integration.library.support import (
    PASSWORD,
    all_documents,
    drain,
    logged,
    pdf_bytes,
    person,
    send,
)

pytestmark = pytest.mark.django_db

type Data = Callable[[], dict[str, Any]]

# Ruta -> (método, datos válidos). Los datos válidos harían el cambio si hubiera permiso.
ROUTES: dict[str, tuple[str, Data]] = {
    "document": ("get", dict),
    "download": ("get", dict),
    "download_version": ("get", dict),
    "version": ("post", lambda: {"file": SimpleUploadedFile("v2.md", b"# Intruso\n")}),
    "details": ("post", lambda: {"title": "Cambiado", "tags": "intruso"}),
    "visibility": ("post", lambda: {"visibility": "organization"}),
    "grant": ("post", lambda: {"email": "otto@empresa.mx"}),
    "revoke": ("post", dict),
    "archive": ("post", dict),
    "restore": ("post", dict),
    "purge": ("post", lambda: {"confirm": "on"}),
    "retry": ("post", dict),
}

# Quién intenta entrar: (correo, departamento, rol en él, rol de plataforma).
INTRUDERS = {
    "lector de otro departamento": ("otto@empresa.mx", "ventas", "reader", "member"),
    "responsable de otro departamento": ("vera@empresa.mx", "ventas", "manager", "member"),
    "administración de la plataforma": ("ada@empresa.mx", "", "", "admin"),
    "auditoría": ("aud@empresa.mx", "", "", "auditor"),
    "lector del mismo departamento": ("rita@empresa.mx", "legal", "reader", "member"),
}


def document_routes() -> set[str]:
    patterns = get_resolver().url_patterns
    found: set[str] = set()

    def walk(items: list[Any], namespace: str) -> None:
        for item in items:
            if isinstance(item, URLPattern):
                if namespace == "library" and "document_id" in str(item.pattern):
                    found.add(item.name or "")
            else:
                walk(item.url_patterns, item.namespace or namespace)

    walk(patterns, "")
    return found


def test_every_document_route_is_in_the_matrix() -> None:
    assert document_routes() == set(ROUTES)


@pytest.fixture
def secret(editor: Client, legal: Department) -> Document:
    """Restringido: solo quien lo subió lo lee. Su responsable lo administra, no lo lee."""
    person("mario@empresa.mx", legal, "manager")
    send(editor, legal, pdf_bytes(2), title="Expediente", visibility="restricted")
    [document] = all_documents()
    return document


def intruder(name: str) -> Client:
    email, slug, role, platform = INTRUDERS[name]
    department = None
    if slug:
        department, _ = Department.objects.get_or_create(slug=slug, defaults={"name": slug.title()})
    user = person(email, department, role)
    User.objects.filter(id=user.id).update(platform_role=platform)
    return logged(email)


def url(name: str, document_id: uuid.UUID, grant_id: uuid.UUID) -> str:
    base = f"/biblioteca/{document_id}/"
    return {
        "document": base,
        "download": f"{base}descargar/",
        "download_version": f"{base}versiones/1/descargar/",
        "version": f"{base}version/",
        "details": f"{base}datos/",
        "visibility": f"{base}visibilidad/",
        "grant": f"{base}accesos/",
        "revoke": f"{base}accesos/{grant_id}/quitar/",
        "archive": f"{base}archivar/",
        "restore": f"{base}restaurar/",
        "purge": f"{base}eliminar/",
        "retry": f"{base}versiones/1/reintentar/",
    }[name]


def call(client: Client, route: str, document_id: uuid.UUID, grant_id: uuid.UUID, data: Data):
    method, _ = ROUTES[route]
    target = url(route, document_id, grant_id)
    return client.get(target) if method == "get" else client.post(target, data())


def snapshot(document: Document) -> tuple[Any, ...]:
    with acting_as(document.created_by_id):
        row = Document.objects.get(id=document.id)
        return (
            row.title,
            row.visibility,
            row.archived_at,
            DocumentVersion.objects.filter(document=document).count(),
            sorted(DocumentGrant.objects.filter(document=document).values_list("id", "expires_at")),
            DocumentTag.objects.filter(document=document).count(),
        )


def normalized(body: bytes, *ids: uuid.UUID) -> str:
    text = body.decode()
    for value in ids:
        text = text.replace(str(value), "ID")
    return re.sub(r'name="csrfmiddlewaretoken" value="[^"]+"', "", text)


@pytest.mark.parametrize("who", list(INTRUDERS))
@pytest.mark.parametrize("route", list(ROUTES))
@pytest.mark.parametrize("filled", [True, False], ids=["datos válidos", "sin datos"])
def test_intruder_gets_the_same_answer_as_a_missing_document(
    secret: Document, who: str, route: str, filled: bool
) -> None:
    client = intruder(who)
    with acting_as(secret.created_by_id):
        grant_id = DocumentGrant.objects.get(document=secret).id
    data: Data = ROUTES[route][1] if filled else dict
    before = snapshot(secret)
    events = AuditEvent.objects.count()

    real = call(client, route, secret.id, grant_id, data)
    missing_id, missing_grant = uuid.uuid4(), uuid.uuid4()
    missing = call(client, route, missing_id, missing_grant, data)

    assert real.status_code == 404, (who, route, real.status_code)
    assert missing.status_code == 404
    assert normalized(real.content, secret.id, grant_id) == normalized(
        missing.content, missing_id, missing_grant
    )
    assert snapshot(secret) == before
    assert AuditEvent.objects.count() == events


@pytest.mark.parametrize("route", list(ROUTES))
def test_anonymous_is_sent_to_sign_in(secret: Document, route: str) -> None:
    with acting_as(secret.created_by_id):
        grant_id = DocumentGrant.objects.get(document=secret).id
    before = snapshot(secret)
    response = call(Client(), route, secret.id, grant_id, ROUTES[route][1])
    assert response.status_code == 302
    assert response["Location"].startswith("/entrar/")
    assert snapshot(secret) == before


def test_listing_and_batch_never_show_or_touch_it(secret: Document) -> None:
    for who in INTRUDERS:
        client = intruder(who)
        for query in (
            "",
            "?q=Expediente",
            "?archivados=1",
            f"?departamento={secret.department_id}",
        ):
            assert str(secret.id) not in client.get(f"/biblioteca/{query}").content.decode(), who
        client.post("/biblioteca/lote/", {"accion": "archivar", "ids": [str(secret.id)]})
    assert snapshot(secret)[2] is None


def test_the_owner_still_works(secret: Document) -> None:
    """Control: la matriz no pasa por romper la ruta para todos."""
    owner = Client()
    owner.post("/entrar/", {"email": "eva@empresa.mx", "password": PASSWORD})
    assert owner.get(f"/biblioteca/{secret.id}/").status_code == 200
    response = owner.get(f"/biblioteca/{secret.id}/descargar/")
    assert response.status_code == 200
    drain(response)
