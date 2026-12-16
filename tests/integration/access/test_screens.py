from uuid import uuid4

import pytest
from django.test import Client

from motor_rag.access.models import Department, Membership
from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User

pytestmark = pytest.mark.django_db
PASSWORD = "Prueba-larga-2026!"


def person(email: str, **extra: str) -> User:
    return User.objects.create_user(email, email.split("@")[0].title(), PASSWORD, **extra)


def logged(email: str) -> Client:
    client = Client()
    client.post("/entrar/", {"email": email, "password": PASSWORD})
    return client


@pytest.fixture
def legal() -> Department:
    return Department.objects.create(name="Legal", slug="legal")


@pytest.fixture
def admin() -> Client:
    person("jefa@empresa.mx", platform_role="admin")
    return logged("jefa@empresa.mx")


def test_admin_creates_a_department(admin: Client) -> None:
    response = admin.post("/gestion/departamentos/", {"name": "Recursos Humanos"})
    created = Department.objects.get()
    assert response["Location"] == f"/gestion/departamentos/{created.id}/"
    assert created.slug == "recursos-humanos"


def test_duplicate_name_shows_the_error(admin: Client, legal: Department) -> None:
    response = admin.post("/gestion/departamentos/", {"name": "legal"})
    assert response.status_code == 422
    assert "Ya existe un departamento con ese nombre." in response.content.decode()


def test_people_without_departments_to_manage_get_404(legal: Department) -> None:
    reader = person("ana@empresa.mx")
    Membership.objects.create(user=reader, department=legal, role="editor")
    client = logged("ana@empresa.mx")
    assert client.get("/gestion/departamentos/").status_code == 404
    assert client.get(f"/gestion/departamentos/{legal.id}/").status_code == 404
    assert client.post("/gestion/departamentos/", {"name": "X"}).status_code == 404


def test_manager_sees_and_manages_only_their_departments(legal: Department) -> None:
    hr = Department.objects.create(name="RH", slug="rh")
    manager = person("ana@empresa.mx")
    Membership.objects.create(user=manager, department=legal, role="manager")
    client = logged("ana@empresa.mx")
    page = client.get("/gestion/departamentos/").content.decode()
    assert "Legal" in page
    assert ">RH<" not in page
    assert "Nuevo departamento" not in page
    assert client.get(f"/gestion/departamentos/{hr.id}/").status_code == 404
    assert client.post("/gestion/departamentos/", {"name": "Compras"}).status_code == 404
    assert client.post(f"/gestion/departamentos/{legal.id}/archivar/").status_code == 404
    assert (
        client.post(f"/gestion/departamentos/{legal.id}/renombrar/", {"name": "Y"}).status_code
        == 404
    )


def test_add_change_and_remove_a_member(admin: Client, legal: Department) -> None:
    luis = person("luis@empresa.mx")
    url = f"/gestion/departamentos/{legal.id}/"
    admin.post(url, {"email": "LUIS@empresa.mx", "role": "reader"})
    assert Membership.objects.get(user=luis).role == "reader"
    admin.post(f"{url}miembros/{luis.id}/rol/", {"role": "manager"})
    assert Membership.objects.get(user=luis).role == "manager"
    admin.post(f"{url}miembros/{luis.id}/quitar/")
    assert not Membership.objects.filter(user=luis).exists()
    actions = list(AuditEvent.objects.order_by("id").values_list("action", flat=True))
    assert actions[-3:] == [
        "access.member_added",
        "access.member_role_changed",
        "access.member_removed",
    ]


def test_unknown_email_is_explained(admin: Client, legal: Department) -> None:
    response = admin.post(
        f"/gestion/departamentos/{legal.id}/", {"email": "nadie@empresa.mx", "role": "reader"}
    )
    assert response.status_code == 422
    assert "Invítala primero" in response.content.decode()


def test_rename_and_archive(admin: Client, legal: Department) -> None:
    admin.post(f"/gestion/departamentos/{legal.id}/renombrar/", {"name": "Jurídico"})
    legal.refresh_from_db()
    assert legal.name == "Jurídico"
    response = admin.post(f"/gestion/departamentos/{legal.id}/archivar/")
    assert response["Location"] == "/gestion/departamentos/"
    assert admin.get(f"/gestion/departamentos/{legal.id}/").status_code == 404


def test_unknown_department_is_404(admin: Client) -> None:
    assert admin.get(f"/gestion/departamentos/{uuid4()}/").status_code == 404


class TestNavigation:
    def test_member_sees_no_management_links(self) -> None:
        person("ana@empresa.mx")
        page = logged("ana@empresa.mx").get("/cuenta/seguridad/").content.decode()
        assert "/biblioteca/" in page
        for link in ("/gestion/departamentos/", "/gestion/personas/", "/gestion/bitacora/"):
            assert link not in page

    def test_admin_sees_every_section(self, admin: Client) -> None:
        page = admin.get("/cuenta/seguridad/").content.decode()
        for link in ("/gestion/departamentos/", "/gestion/personas/", "/gestion/bitacora/"):
            assert link in page

    def test_auditor_sees_only_the_log(self) -> None:
        person("ana@empresa.mx", platform_role="auditor")
        page = logged("ana@empresa.mx").get("/cuenta/seguridad/").content.decode()
        assert "/gestion/bitacora/" in page
        assert "/gestion/personas/" not in page

    def test_manager_sees_departments(self, legal: Department) -> None:
        manager = person("ana@empresa.mx")
        Membership.objects.create(user=manager, department=legal, role="manager")
        page = logged("ana@empresa.mx").get("/cuenta/seguridad/").content.decode()
        assert "/gestion/departamentos/" in page
        assert "/gestion/bitacora/" not in page
