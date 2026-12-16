import csv
import io

import pytest
from django.test import Client

from motor_rag.audit.api import record_event
from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User

pytestmark = pytest.mark.django_db
PASSWORD = "Prueba-larga-2026!"


def logged(email: str, role: str) -> Client:
    User.objects.create_user(email, "Persona", PASSWORD, platform_role=role)
    client = Client()
    client.post("/entrar/", {"email": email, "password": PASSWORD})
    return client


@pytest.fixture
def auditor() -> Client:
    return logged("auditora@empresa.mx", "auditor")


def test_only_admins_and_auditors_see_the_log() -> None:
    member = logged("ana@empresa.mx", "member")
    assert member.get("/gestion/bitacora/").status_code == 404
    assert member.get("/gestion/bitacora.csv").status_code == 404
    assert logged("jefa@empresa.mx", "admin").get("/gestion/bitacora/").status_code == 200


def test_log_shows_people_by_name(auditor: Client) -> None:
    page = auditor.get("/gestion/bitacora/").content.decode()
    assert "Inició sesión" in page
    assert "auditora@empresa.mx" in page


def test_filters_by_type_and_person(auditor: Client) -> None:
    luis = User.objects.create_user("luis@empresa.mx", "Luis", PASSWORD)
    record_event("access.member_added", actor_id=None, metadata={"user_id": str(luis.id)})
    page = auditor.get("/gestion/bitacora/?accion=access.").content.decode()
    assert "Agregó a un miembro" in page
    assert "Inició sesión" not in page
    page = auditor.get("/gestion/bitacora/?persona=luis@empresa.mx").content.decode()
    assert "Agregó a un miembro" in page
    page = auditor.get("/gestion/bitacora/?persona=nadie@empresa.mx").content.decode()
    assert "No hay nadie con ese correo." in page
    assert "No hay registros con estos filtros" in page


def test_invalid_dates_are_reported(auditor: Client) -> None:
    response = auditor.get("/gestion/bitacora/?desde=2026-12-10&hasta=2026-12-01")
    assert "La fecha final debe ser igual o posterior" in response.content.decode()


def test_pagination_goes_back_in_time(auditor: Client) -> None:
    for _ in range(60):
        record_event("access.department_created")
    first = auditor.get("/gestion/bitacora/").content.decode()
    assert "Anteriores" in first
    oldest_shown = AuditEvent.objects.order_by("-id")[49].id
    second = auditor.get(f"/gestion/bitacora/?antes={oldest_shown}").content.decode()
    assert "Más recientes" in second
    assert "Anteriores" not in second


def test_export_is_csv_and_is_audited(auditor: Client) -> None:
    record_event("access.department_renamed", metadata={"role": '=HYPERLINK("x")'})
    response = auditor.get("/gestion/bitacora.csv?accion=access.")
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert "no-store" in response["Cache-Control"]
    body = b"".join(response.streaming_content).decode("utf-8-sig")  # type: ignore[attr-defined]
    rows = list(csv.reader(io.StringIO(body)))
    assert rows[0][:3] == ["fecha", "accion", "descripcion"]
    assert [row[1] for row in rows[1:]] == ["access.department_renamed"]
    assert rows[1][6] == 'Rol: =HYPERLINK("x")'
    assert all(not cell.startswith("=") for row in rows for cell in row)
    event = AuditEvent.objects.order_by("-id").first()
    assert event
    assert event.action == "audit.log_exported"
    assert event.metadata["action_prefix"] == "access."
