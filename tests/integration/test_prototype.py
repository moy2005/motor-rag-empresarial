"""Prototipo de la fase 2: responde con datos ficticios y nunca se publica sin DEBUG."""

import json
from pathlib import Path

import pytest
from django.test import Client
from django.urls import clear_url_caches

pytestmark = pytest.mark.django_db

PAGES = [
    "/dev/prototipo/",
    *[
        f"/dev/prototipo/?estado={s}"
        for s in ("escribiendo", "sin-evidencia", "revocada", "interrumpida", "cuota", "vacia")
    ],
    "/dev/prototipo/visor/2/",
    "/dev/prototipo/visor/1/?pagina=13&texto=1",
    "/dev/prototipo/biblioteca/",
    "/dev/prototipo/biblioteca/?q=viaticos&estado=listo",
    *[
        f"/dev/prototipo/biblioteca/RH-014/?tab={t}"
        for t in ("vista", "versiones", "accesos", "procesamiento")
    ],
    "/dev/prototipo/biblioteca/FIN-012/",
    "/dev/prototipo/pendiente/buscar/",
    "/dev/prototipo/catalogo/",
    "/dev/prototipo/entrar/",
]


@pytest.mark.urls("tests.integration.prototype_urls")
@pytest.mark.parametrize("url", PAGES)
def test_pages_render(client: Client, url: str) -> None:
    response = client.get(url)
    assert response.status_code == 200
    assert "datos ficticios" in response.content.decode() or url.startswith("/dev/prototipo/visor/")


@pytest.mark.urls("tests.integration.prototype_urls")
def test_opening_a_source_marks_it_reviewed(client: Client) -> None:
    client.get("/dev/prototipo/visor/1/")
    body = client.get("/dev/prototipo/visor/2/").content.decode()
    assert 'id="visor"' in body
    assert '<mark class="evidence" id="pasaje">' in body
    assert body.count('hx-swap-oob="true"') == 2
    assert "Abierta" in body
    assert "Revisada" in body


@pytest.mark.urls("tests.integration.prototype_urls")
def test_library_filters_on_server(client: Client) -> None:
    body = client.get(
        "/dev/prototipo/biblioteca/?q=RH-014", headers={"HX-Request": "true"}
    ).content.decode()
    assert "1 de 12 documentos" in body
    assert "RH-022" not in body


@pytest.mark.urls("tests.integration.prototype_urls")
def test_unknown_pages_are_404(client: Client) -> None:
    assert client.get("/dev/prototipo/biblioteca/NO-000/").status_code == 404
    assert client.get("/dev/prototipo/visor/9/").status_code == 404


@pytest.mark.urls("tests.integration.prototype_urls")
def test_empty_question_is_rejected(client: Client) -> None:
    assert client.post("/dev/prototipo/preguntar/", {"pregunta": "  "}).status_code == 422


@pytest.mark.urls("tests.integration.prototype_urls")
def test_axe_is_served_for_accessibility_review(client: Client) -> None:
    response = client.get("/dev/prototipo/axe.js")
    assert response.status_code == 200
    assert response["Content-Type"] == "text/javascript"
    assert b"axe v4.14.1" in response.getvalue()


@pytest.mark.urls("tests.integration.prototype_urls")
def test_login_asks_for_missing_fields(client: Client) -> None:
    response = client.post("/dev/prototipo/entrar/", {"correo": "", "contrasena": ""})
    assert response.status_code == 422
    assert "Escribe tu correo de trabajo." in response.content.decode()


@pytest.mark.urls("tests.integration.prototype_urls")
def test_login_enters_the_chat(client: Client) -> None:
    response = client.post(
        "/dev/prototipo/entrar/", {"correo": "ana@ejemplo.test", "contrasena": "x"}
    )
    assert response.status_code == 302
    assert response["Location"] == "/dev/prototipo/"


def test_brand_icons_exist() -> None:
    brand = Path(__file__).resolve().parents[2] / "ui" / "static" / "brand"
    manifest = json.loads((brand / "docta.webmanifest").read_text(encoding="utf-8"))
    assert manifest["name"] == "Docta"
    for icon in manifest["icons"]:
        assert (brand / icon["src"]).is_file()
    assert (brand / "docta-icono-apple-180.png").is_file()


def test_prototype_is_not_routed_without_debug(client: Client) -> None:
    clear_url_caches()
    assert client.get("/dev/prototipo/").status_code == 404
