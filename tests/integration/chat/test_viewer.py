"""El visor de página: la frase marcada, y nada para quien no puede leer el documento."""

import re
from uuid import UUID, uuid4

import pytest
from django.test import Client

from motor_rag.access.api import acting_as
from motor_rag.access.models import Membership
from motor_rag.chat import api
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.ingestion.application.viewer import PageImageUnavailableError
from motor_rag.ingestion.models import ChunkRegion, Page
from motor_rag.library.models import DocumentVersion
from tests.integration.chat.support import login, user_id

pytestmark = pytest.mark.django_db

HTMX = {"HX-Request": "true"}
PETTY_CASH = "¿Cuál es el máximo de un gasto pagado con caja chica?"


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def cite(person: str, *, drawn: bool) -> tuple[UUID, str, api.CitedPage]:
    """Una cita real de esa persona, en una página con imagen o solo con texto."""
    who = user_id(person)
    for question in (PETTY_CASH, "¿Para qué sirve el formato FIN-07?", "vacaciones", "contraseña"):
        asked = api.ask(who, question)
        answer = asked.exchange.answer
        assert answer is not None
        for quote in answer.quotes:
            _, found = api.cited_page(who, answer.id, quote.marker, image=False)
            if found is not None and found.has_image is drawn:
                url = f"/preguntar/cita/{answer.id}/{quote.marker}/"
                return asked.conversation_id, url, found
    raise AssertionError("ninguna cita de ese tipo")


def test_the_page_shows_next_to_the_answer(corpus: Corpus) -> None:
    conversation, url, found = cite("carmen", drawn=True)
    client = login("carmen")
    partial = client.get(url, headers=HTMX)
    body = partial.content.decode()
    assert partial.status_code == 200
    assert body.lstrip().startswith('<aside class="viewer" id="visor"')
    assert found.passage.title in body
    assert f"Página {found.page.number} de {found.page.total}" in body
    assert 'class="pagina-marca"' in body
    assert "Ver como texto" in body
    image = re.search(r'<image href="([^"]+)"', body)
    assert image is not None
    png = client.get(image[1])
    assert png.status_code == 200
    assert png["Content-Type"] == "image/png"
    assert png["Cache-Control"] == "private, no-store"
    assert png.content.startswith(b"\x89PNG")
    # Sin JavaScript, la misma dirección trae la conversación completa con el visor abierto.
    whole = client.get(url)
    page = whole.content.decode()
    assert "<html" in page
    assert 'class="exchange"' in page
    assert 'class="pagina-marca"' in page
    assert f'href="/preguntar/{conversation}/"' in page
    assert "HX-Request" in whole["Vary"]


def test_the_answer_links_to_the_viewer(corpus: Corpus) -> None:
    conversation, url, _ = cite("carmen", drawn=True)
    page = login("carmen").get(f"/preguntar/{conversation}/").content.decode()
    assert page.count(f'hx-get="{url}"') == 2  # el número en la frase y la fuente
    assert "Aquí verás la página citada" in page


def test_text_view_marks_the_sentence(corpus: Corpus) -> None:
    _, url, _ = cite("carmen", drawn=True)
    body = login("carmen").get(f"{url}?texto=1", headers=HTMX).content.decode()
    assert "<svg class=" not in body.split('class="viewer-body"')[1].split("viewer-foot")[0]
    assert '<mark class="evidence" id="pasaje">' in body
    assert "Ver la página" in body


def test_a_document_without_pages_shows_only_text(corpus: Corpus) -> None:
    _, url, _ = cite("carmen", drawn=False)
    body = login("carmen").get(url, headers=HTMX).content.decode()
    assert 'class="pagina-texto"' in body
    assert "Solo tiene texto" in body
    assert "Ver como texto" not in body


def test_without_the_image_it_falls_back_to_the_text(
    corpus: Corpus, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, url, found = cite("carmen", drawn=True)

    def fail(*_args: object) -> bytes:
        raise PageImageUnavailableError

    monkeypatch.setattr("motor_rag.ingestion.infrastructure.page_images.read_derived", fail)
    body = login("carmen").get(url, headers=HTMX).content.decode()
    assert "No se pudo mostrar la imagen de la página" in body
    assert 'class="pagina-texto"' in body
    image = f"/paginas/{found.page.version_id}/{found.page.number}.png"
    assert login("carmen").get(image).status_code == 503


@pytest.mark.parametrize("page", ["0", "999999", "99999999999999", "x", "-1", "²"])
def test_strange_page_numbers(corpus: Corpus, page: str) -> None:
    _, url, _ = cite("carmen", drawn=True)
    status = login("carmen").get(f"{url}?pagina={page}", headers=HTMX).status_code
    # Lo que no es un número se ignora y se abre la página citada.
    assert status == (404 if page in {"0", "999999"} else 200)


def test_someone_elses_citation_does_not_exist(corpus: Corpus) -> None:
    _, url, _ = cite("carmen", drawn=True)
    assert login("lucia").get(url).status_code == 404
    assert login("lucia").get(url, headers=HTMX).status_code == 404
    assert Client().get(url).status_code == 302
    assert login("carmen").get(f"/preguntar/cita/{uuid4()}/1/").status_code == 404


def test_the_image_of_an_unreadable_document_is_the_same_as_none(corpus: Corpus) -> None:
    """Nadie ve la imagen de una página que no puede leer, aunque conozca su dirección."""
    readable: dict[str, set[UUID]] = {}
    for key in ("lucia", "carmen", "fernando"):
        with acting_as(user_id(key)):
            readable[key] = set(
                Page.objects.filter(width__isnull=False).values_list("version_id", flat=True)
            )
    client = login("lucia")
    hidden = (readable["carmen"] | readable["fernando"]) - readable["lucia"]
    assert hidden
    missing = client.get(f"/paginas/{uuid4()}/1.png")
    for version_id in hidden:
        refused = client.get(f"/paginas/{version_id}/1.png")
        assert (refused.status_code, refused.content) == (404, missing.content)
    assert Client().get(f"/paginas/{next(iter(hidden))}/1.png").status_code == 302


def test_losing_access_closes_the_page_and_its_image(corpus: Corpus) -> None:
    """Aunque la imagen ya esté guardada: el permiso se revisa en cada petición (A3)."""
    who = user_id("carmen")
    with acting_as(who):
        open_to_all = set(
            DocumentVersion.objects.filter(document__visibility="organization").values_list(
                "id", flat=True
            )
        )
    asked = api.ask(who, PETTY_CASH)
    answer = asked.exchange.answer
    assert answer is not None
    for quote in answer.quotes:
        _, found = api.cited_page(who, answer.id, quote.marker)
        if found is not None and found.page.version_id not in open_to_all:
            break
    else:
        raise AssertionError("ninguna cita es de un documento del departamento")
    client = login("carmen")
    image = f"/paginas/{found.page.version_id}/{found.page.number}.png"
    before = client.get(image).status_code
    assert before == (200 if found.has_image else 503)
    Membership.objects.filter(user_id=who).delete()
    assert client.get(image).status_code == 404
    body = client.get(f"/preguntar/cita/{answer.id}/{quote.marker}/", headers=HTMX)
    assert "Esta fuente ya no está disponible" in body.content.decode()
    assert found.passage.title not in body.content.decode()


def test_an_old_version_has_no_image(corpus: Corpus) -> None:
    _, _, found = cite("carmen", drawn=True)
    with acting_as(user_id("carmen")):
        assert ChunkRegion.objects.filter(page__version_id=found.page.version_id).exists()
    image = f"/paginas/{found.page.version_id}/{found.page.number}.png"
    client = login("carmen")
    assert client.get(image).status_code == 200
    from motor_rag.ingestion.infrastructure.worker_role import as_worker

    with as_worker():
        DocumentVersion.objects.filter(id=found.page.version_id).update(is_active=False)
    assert client.get(image).status_code == 404
