"""Pantalla de búsqueda: sin JavaScript, con HTMX y sin mostrar nada ajeno."""

import pytest
from django.test import Client

from motor_rag.access.api import ensure_department
from motor_rag.ai.api import AIQuotaExceededError
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.identity.models import User
from motor_rag.retrieval import api
from motor_rag.retrieval.api import ABSTENTION_FEATURES, AbstentionModel
from tests.integration.library.support import PASSWORD, logged
from tests.integration.retrieval.test_search import Exhausted

pytestmark = pytest.mark.django_db

URL = "/buscar/"


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def login(key: str) -> Client:
    email = f"{key}@evaluacion.test"
    user = User.objects.get(email=email)
    user.set_password(PASSWORD)
    user.save()
    return logged(email)


def test_anonymous_goes_to_login() -> None:
    response = Client().get(URL, {"q": "vacaciones"})
    assert response.status_code == 302
    assert "/entrar/" in response["Location"]


def test_home_and_menu_lead_to_search(corpus: Corpus) -> None:
    client = login("lucia")
    assert client.get("/")["Location"] == URL
    page = client.get(URL).content.decode()
    assert 'href="/buscar/" aria-current="page"' in page
    assert "¿Qué necesitas encontrar?" in page


def test_results_without_javascript(corpus: Corpus) -> None:
    page = login("lucia").get(URL, {"q": "politica de vacaciones"}).content.decode()
    assert "<html" in page
    assert "Política de vacaciones" in page
    assert "Página 1" in page
    assert "pasajes para «politica de vacaciones»" in page
    assert 'href="/biblioteca/' in page


def test_never_shows_what_the_person_cannot_read(corpus: Corpus) -> None:
    page = login("lucia").get(URL, {"q": "tabulador de sueldos nivel N4 máximo"}).content
    assert b"Tabulador de sueldos" not in page
    assert b"105,000" not in page


def test_htmx_gets_only_the_results(corpus: Corpus) -> None:
    client = login("lucia")
    partial = client.get(URL, {"q": "vacaciones"}, headers={"HX-Request": "true"})
    body = partial.content.decode()
    assert "HX-Request" in partial["Vary"]
    assert "no-store" in partial["Cache-Control"]
    assert body.lstrip().startswith("<title>vacaciones · Buscar · ")
    assert '<section id="resultados"' in body
    assert "Política de vacaciones" in body
    restore = client.get(
        URL,
        {"q": "vacaciones"},
        headers={"HX-Request": "true", "HX-History-Restore-Request": "true"},
    )
    assert "<html" in restore.content.decode()


def test_errors_and_empty_results(corpus: Corpus) -> None:
    client = login("lucia")
    too_long = client.get(URL, {"q": "a" * 501}).content.decode()
    assert 'aria-invalid="true"' in too_long
    partial = client.get(URL, {"q": "a" * 501}, headers={"HX-Request": "true"}).content.decode()
    assert 'class="notice notice--err"' in partial
    # La búsqueda por significado siempre trae lo más cercano; el umbral para decir «no hay»
    # se calibra con la evaluación real. Un departamento sin documentos sí queda vacío.
    empty, _ = ensure_department("Compras (prueba)", "compras-prueba")
    nothing = client.get(URL, {"q": "vacaciones", "departamento": str(empty)}).content.decode()
    assert "No encontramos nada para «vacaciones»" in nothing
    tampered = client.get(URL, {"q": "vacaciones", "departamento": "no-es-un-id"})
    assert tampered.status_code == 200


def test_department_filter_and_more_results(corpus: Corpus) -> None:
    client = login("ernesto")
    first = client.get(URL, {"q": "política procedimiento de la empresa"}).content.decode()
    assert "Mostrar más resultados" in first
    more = client.get(URL, {"q": "política procedimiento de la empresa", "limite": "30"})
    assert more.content.decode().count('class="pasaje"') > 10
    page = first
    department = page.split('<option value="', 2)[2].split('"', 1)[0]  # el primero tras «Todos»
    only = client.get(URL, {"q": "política", "departamento": department}).content.decode()
    assert f'value="{department}" selected' in only


def test_quota_notice(corpus: Corpus, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "embedding_provider", lambda: Exhausted(AIQuotaExceededError()))
    page = login("lucia").get(URL, {"q": "prima vacacional"}).content.decode()
    assert "Se agotó la cuota diaria de la IA" in page
    assert "La cuota se renueva a las 18:00" in page
    assert "Política de vacaciones" in page


def test_no_clear_answer_notice_keeps_the_results(
    corpus: Corpus, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La neurona (ADR 0020) solo avisa: los pasajes se muestran igual."""
    always = AbstentionModel(
        embedding_model="fake/palabras-1024",
        features=ABSTENTION_FEATURES,
        mean=(0.0, 0.0, 0.0),
        scale=(1.0, 1.0, 1.0),
        weights=(0.0, 0.0, 0.0),
        bias=5.0,
        threshold=0.5,
    )
    client = login("lucia")
    assert "respondan claramente" not in client.get(URL, {"q": "prima vacacional"}).content.decode()
    monkeypatch.setattr(api, "abstention_model", lambda: always)
    page = client.get(URL, {"q": "prima vacacional"}).content.decode()
    assert "No encontré pasajes que respondan claramente" in page
    assert "Política de vacaciones" in page
    # Sin la IA no hay señales de significado: no avisa. Otra pregunta: la repetida usaría
    # el vector guardado en la memoria y no le haría falta la IA.
    monkeypatch.setattr(api, "embedding_provider", lambda: Exhausted(AIQuotaExceededError()))
    page = client.get(URL, {"q": "prima vacacional anual"}).content.decode()
    assert "Se agotó la cuota" in page
    assert "respondan claramente" not in page
