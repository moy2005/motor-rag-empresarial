"""Entrar sin cuenta, y lo que una visita no puede hacer (ADR 0042)."""

import re
from uuid import uuid4

import pytest
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from pytest_django.fixtures import Settings

from motor_rag.access.api import DepartmentRole, ensure_department, scope_for
from motor_rag.access.models import Membership
from motor_rag.audit.models import AuditEvent
from motor_rag.demo.domain.roles import ROLES, VISITS_PER_IP
from motor_rag.demo.interface.middleware import _CAN_SEND
from motor_rag.identity.models import User, Visit
from tests.integration.library.support import PASSWORD, logged, person

pytestmark = pytest.mark.django_db


@pytest.fixture
def departments() -> None:
    for name, slug in (("RH", "eval-rh"), ("Finanzas", "eval-fin"), ("Operaciones", "eval-ops")):
        ensure_department(name, slug)


def come_in(role: str, ip: str = "10.0.0.1") -> Client:
    client = Client(REMOTE_ADDR=ip)
    response = client.post("/demo/entrar/", {"rol": role})
    assert response["Location"] == "/preguntar/", role
    return client


def visitor(role: str) -> User:
    return User.objects.get(visit__role=role)


@pytest.mark.usefixtures("departments")
class TestEntering:
    @pytest.mark.parametrize("role", ROLES, ids=lambda role: role.key)
    def test_only_reads_and_only_its_department(self, role) -> None:
        page = come_in(role.key).get("/preguntar/").content.decode()
        user = visitor(role.key)
        assert role.label in page
        assert all(r.question in page for r in ROLES)
        assert set(scope_for(user.id).roles.values()) <= {DepartmentRole.READER}
        assert Membership.objects.filter(user=user).count() == len(role.departments)
        assert (user.platform_role, user.has_usable_password()) == ("member", False)

    def test_the_door_shows_the_roles(self, client: Client) -> None:
        page = client.get("/entrar/").content.decode()
        assert all(f'value="{role.key}"' in page for role in ROLES)
        assert 'name="password"' in page

    def test_each_visit_is_another_account(self) -> None:
        come_in("rh")
        come_in("rh")
        assert Visit.objects.filter(role="rh").count() == 2

    def test_changing_role_leaves_the_other_account(self) -> None:
        client = come_in("rh")
        client.post("/demo/entrar/", {"rol": "finanzas"})
        page = client.get("/preguntar/").content.decode()
        assert "Lector de Finanzas" in page

    def test_someone_with_an_account_keeps_it(self) -> None:
        person("ana@empresa.mx")
        client = logged("ana@empresa.mx")
        client.post("/demo/entrar/", {"rol": "rh"})
        assert not Visit.objects.exists()
        assert "Demo con datos ficticios" not in client.get("/preguntar/").content.decode()

    def test_too_many_from_one_place(self) -> None:
        for _ in range(VISITS_PER_IP):
            come_in("general")
        blocked = Client(REMOTE_ADDR="10.0.0.1").post("/demo/entrar/", {"rol": "rh"}, follow=True)
        assert "ya recibió muchas visitas" in blocked.content.decode()
        come_in("general", ip="10.0.0.2")

    def test_too_many_today(self, settings: Settings) -> None:
        settings.DEMO_DAILY_VISITS = 1
        come_in("general")
        page = Client().post("/demo/entrar/", {"rol": "rh"}, follow=True).content.decode()
        assert "ya recibió muchas visitas" in page
        assert Visit.objects.count() == 1

    def test_stays_out_of_the_people_and_members_lists(self) -> None:
        come_in("rh")
        person("jefa@empresa.mx")
        User.objects.filter(email="jefa@empresa.mx").update(platform_role="admin")
        client = logged("jefa@empresa.mx")
        department = Membership.objects.get().department_id
        for path in ("/gestion/personas/", f"/gestion/departamentos/{department}/"):
            page = client.get(path)
            assert page.status_code == 200
            assert "Visita de Recursos Humanos" not in page.content.decode()
        assert AuditEvent.objects.filter(action="demo.entered").count() == 1


def test_without_documents_says_so(client: Client) -> None:
    page = client.post("/demo/entrar/", {"rol": "rh"}, follow=True).content.decode()
    assert "todavía no tiene sus documentos" in page
    assert not User.objects.exists()


class TestOff:
    @pytest.fixture(autouse=True)
    def off(self, settings: Settings) -> None:
        settings.DEMO_ENABLED = False

    def test_nobody_enters(self, client: Client) -> None:
        assert client.post("/demo/entrar/", {"rol": "general"}).status_code == 404
        assert "demo" not in client.get("/entrar/").content.decode().lower()

    def test_turning_it_off_ends_the_visits(self, settings: Settings) -> None:
        settings.DEMO_ENABLED = True
        client = come_in("general")
        settings.DEMO_ENABLED = False
        assert client.get("/preguntar/")["Location"] == "/entrar/"
        assert client.get("/preguntar/")["Location"].startswith("/entrar/?next=")


def routes(resolver: URLResolver, namespace: str = "") -> list[tuple[str, str]]:
    found = []
    for item in resolver.url_patterns:
        if isinstance(item, URLResolver):
            found += routes(item, item.namespace or namespace)
        elif isinstance(item, URLPattern) and namespace and item.name:
            found.append((f"{namespace}:{item.name}", f"/{item.pattern}"))
    return found


class TestOnlyReadsAndAsks:
    def test_nothing_else_can_be_sent(self) -> None:
        """Todas las pantallas de Docta, también las que se agreguen después."""
        client = come_in("general")
        checked = 0
        for name, pattern in routes(get_resolver()):
            if name in _CAN_SEND or name.startswith("prototype:"):
                continue
            path = re.sub(r"<uuid:\w+>", "00000000-0000-7000-8000-000000000000", pattern)
            path = re.sub(r"<int:\w+>", "1", re.sub(r"<str:\w+>", "x", path))
            response = client.post(path)
            assert (response.status_code, response.get("Location")) == (302, "/preguntar/"), name
            checked += 1
        assert checked > 30
        assert User.objects.count() == 1

    @pytest.mark.parametrize("path", ["seguridad", "contrasena", "verificacion/activar"])
    def test_the_account_is_not_managed(self, path: str) -> None:
        client = come_in("general")
        page = client.get(f"/cuenta/{path}/", follow=True).content.decode()
        assert "solo se puede leer y preguntar" in page
        assert "/cuenta/seguridad/" not in page

    def test_the_recovery_mail_never_reaches_anyone(self) -> None:
        come_in("general")
        assert visitor("general").email.endswith("@demo.invalid")

    def test_questions_run_out(self, settings: Settings) -> None:
        settings.DEMO_QUESTIONS = 2
        client = come_in("general")
        client.post("/preguntar/", {"pregunta": "¿Cuántos días de vacaciones hay?"})
        assert client.get("/buscar/", {"q": "vacaciones"}).status_code == 200
        assert client.get("/buscar/").status_code == 200  # sin pregunta no cuenta
        answer = client.post("/preguntar/", {"pregunta": "¿Y la prima?"}, follow=True)
        assert "Ya usaste todas las preguntas" in answer.content.decode()
        partial = client.get("/buscar/", {"q": "prima"}, headers={"HX-Request": "true"})
        assert (partial.status_code, partial["HX-Redirect"]) == (204, "/preguntar/")

    def test_a_written_answer_also_counts(self, settings: Settings) -> None:
        settings.DEMO_QUESTIONS = 1
        client = come_in("general")
        client.post("/preguntar/", {"pregunta": "¿Cuántos días de vacaciones hay?"})
        address = reverse("chat:write", kwargs={"question_id": uuid4()})
        response = client.post(address, follow=True)
        assert "Ya usaste todas las preguntas" in response.content.decode()

    def test_an_account_has_no_limit(self, settings: Settings) -> None:
        settings.DEMO_QUESTIONS = 1
        person("ana@empresa.mx")
        client = Client()
        client.post("/entrar/", {"email": "ana@empresa.mx", "password": PASSWORD})
        for _ in range(3):
            assert client.get("/buscar/", {"q": "vacaciones"}).status_code == 200
        assert client.get("/cuenta/seguridad/").status_code == 200
