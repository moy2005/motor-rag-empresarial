"""La misma pregunta, con otro rol, tiene otra respuesta (criterio de cierre de la fase 10)."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client
from django.utils import timezone

from motor_rag.chat.api import ask, recent_conversations
from motor_rag.demo.application.visits import delete_ended, enter
from motor_rag.demo.domain.roles import ROLES, DemoRole, role_by_key
from motor_rag.identity.models import User, Visit
from tests.integration.demo.test_visit import come_in, visitor

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("loaded_corpus")]
SOURCES = {
    "rh": "Procedimiento de reclutamiento y selección",
    "finanzas": "Política de caja chica",
    "operaciones": "Manual de seguridad en el almacén",
    "general": "Política de vacaciones",
}


def titles(asked_by: DemoRole, question: str) -> set[str]:
    user_id = enter(asked_by, ip="", now=timezone.now(), daily_visits=100)
    answer = ask(user_id, question).exchange.answer
    return {quote.title for quote in answer.quotes} if answer else set()


@pytest.mark.parametrize("role", ROLES, ids=lambda role: role.key)
def test_only_its_role_finds_each_suggested_answer(role: DemoRole) -> None:
    source = SOURCES[role.key]
    for other in ROLES:
        found = source in titles(other, role.question)
        assert found == (role.key in {"general", other.key}), other.key


def test_visitors_do_not_see_each_other() -> None:
    first, second = come_in("rh"), come_in("rh")
    first.post("/preguntar/", {"pregunta": ROLES[0].question})
    ids = list(Visit.objects.order_by("user__date_joined").values_list("user_id", flat=True))
    assert [len(recent_conversations(i)) for i in ids] == [1, 0]
    assert (
        ROLES[0].question
        not in second.get("/preguntar/")
        .content.decode()
        .split("historial-titulo")[1]
        .split("</nav>")[0]
    )


def test_an_ended_visit_is_deleted_with_its_questions() -> None:
    ended, current = come_in("rh"), come_in("finanzas")
    ended.post("/preguntar/", {"pregunta": ROLES[0].question})
    ended.post("/preguntar/", {"pregunta": "¿Cuál es el sueldo del nivel N4?"})
    old = visitor("rh")
    normal = User.objects.count() - 2
    Visit.objects.filter(user=old).update(ends_at=timezone.now() - timedelta(seconds=1))
    assert delete_ended(timezone.now()) == 1
    assert not get_user_model().objects.filter(id=old.id).exists()
    assert User.objects.count() == normal + 1
    connection.check_constraints()  # nada quedó apuntando a la cuenta borrada
    assert current.get("/preguntar/").status_code == 200
    assert ended.get("/preguntar/")["Location"].startswith("/entrar/")


def test_every_role_exists_in_the_corpus() -> None:
    for role in ROLES:
        assert role_by_key(role.key) is role
        assert titles(role, role.question)


def test_a_visit_opens_the_page_it_cites(client: Client) -> None:
    client = come_in("operaciones")
    answer = client.post("/preguntar/", {"pregunta": ROLES[2].question}, follow=True)
    page = answer.content.decode()
    assert "8 kilómetros por hora" in page
    assert "Lectora de Operaciones" in page
