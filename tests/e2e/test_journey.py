"""El recorrido completo (PLAN, fase 7): subir, indexar, preguntar y abrir la cita."""

from collections.abc import Callable
from typing import Any

import pypdfium2
import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import PHONE, Visit
from tests.fixtures.pdfs import text_pdf

TITLE = "Reglamento de descanso"
ANSWER = "El descanso por antigüedad es de 16 días hábiles al cumplir tres años."
QUESTION = "¿De cuántos días hábiles es el descanso por antigüedad al cumplir tres años?"
PDF = text_pdf(
    [
        ["Reglamento de descanso", "Este reglamento aplica a todo el personal de planta."],
        [
            "Descanso por antigüedad",
            "Se calcula con la fecha de ingreso de cada persona.",
            ANSWER,
            "La solicitud se entrega en la ventanilla del segundo piso.",
        ],
    ]
)


@pytest.fixture(scope="module")
def uploaded(chromium: Any, site: str) -> str:
    """Elena sube el PDF con la pantalla normal; devuelve la dirección del documento."""
    context = chromium.new_context(locale="es-MX")
    elena = Visit(context.new_page(), site)
    elena.sign_in("elena")
    elena.go("/biblioteca/subir/")
    elena.check_accessibility()
    elena.page.get_by_label("Archivos (obligatorio)").set_input_files(
        {"name": "reglamento.pdf", "mimeType": "application/pdf", "buffer": PDF}
    )
    elena.page.get_by_label("Título").fill(TITLE)
    elena.page.get_by_label("Departamento").select_option(label="Personal (e2e)")
    elena.page.get_by_role("button", name="Subir", exact=True).click()
    expect(elena.page.get_by_role("heading", level=1)).to_have_text(TITLE)
    expect(elena.page.get_by_text("Activa", exact=True)).to_be_visible()
    elena.check_accessibility()
    address = str(elena.page.url)
    assert (elena.outside, elena.problems) == ([], [])
    context.close()
    return address


def place_in_pdf(phrase: str, page_number: int) -> tuple[float, float, float, float]:
    """Dónde está la frase según el propio PDF, en fracciones de la página."""
    document = pypdfium2.PdfDocument(PDF)
    try:
        page = document[page_number - 1]
        width, height = page.get_size()
        text = page.get_textpage()
        start, count = text.search(phrase).get_next()
        boxes = [text.get_charbox(i) for i in range(start, start + count)]
        text.close()
        page.close()
    finally:
        document.close()
    left, bottom = min(b[0] for b in boxes), min(b[1] for b in boxes)
    right, top = max(b[2] for b in boxes), max(b[3] for b in boxes)
    return left / width, 1 - top / height, right / width, 1 - bottom / height


def marked_place(viewer: Any) -> tuple[float, float, float, float]:
    """Dónde quedó la marca en la pantalla, en fracciones de la página."""
    sheet = viewer.locator("svg.pagina-imagen").bounding_box()
    mark = viewer.locator("rect.pagina-marca")
    expect(mark).to_have_count(1)
    box = mark.bounding_box()
    left = (box["x"] - sheet["x"]) / sheet["width"]
    top = (box["y"] - sheet["y"]) / sheet["height"]
    return left, top, left + box["width"] / sheet["width"], top + box["height"] / sheet["height"]


def test_the_citation_opens_the_exact_place(uploaded: str, visit: Callable[..., Visit]) -> None:
    raul = visit("raul")
    raul.ask(QUESTION)
    page = raul.page
    expect(page.locator("mark.evidence").first).to_have_text(ANSWER)
    raul.check_accessibility()

    # Con el teclado, como lo haría quien no usa el ratón.
    cite = page.locator("a.cite").first
    cite.focus()
    with page.expect_response(lambda r: "/pagina" in r.url and r.request.resource_type == "image"):
        page.keyboard.press("Enter")
    viewer = page.locator("#visor")
    expect(viewer.get_by_role("heading", name=TITLE)).to_be_visible()
    expect(viewer).to_contain_text("Página 2 de 2")
    expect(cite).to_have_attribute("aria-current", "true")
    assert marked_place(viewer) == pytest.approx(place_in_pdf(ANSWER, 2), abs=0.015)
    raul.check_accessibility()

    viewer.get_by_role("link", name="Ver como texto").click()
    expect(viewer.locator("mark.evidence")).to_have_text(ANSWER)


def test_the_written_answer_arrives_with_its_citations(
    uploaded: str, visit: Callable[..., Visit]
) -> None:
    raul = visit("raul")
    raul.ask(QUESTION)
    page = raul.page
    page.get_by_role("button", name="Escribir la respuesta").click()
    written = page.locator("section.written")
    expect(written.get_by_text("Frases que la respaldan")).to_be_visible()
    expect(written.locator(".answer a.cite").first).to_be_visible()
    raul.check_accessibility()

    written.locator(".answer a.cite").first.click()
    expect(page.locator("#visor").get_by_role("heading", name=TITLE)).to_be_visible()
    written.get_by_role("button", name="Sí").click()
    expect(written.get_by_text("Gracias, nos ayuda a mejorar.")).to_be_visible()

    # Al volver, todo sigue ahí.
    page.reload()
    expect(page.locator("section.written .answer a.cite").first).to_be_visible()


def test_who_cannot_read_it_finds_nothing(uploaded: str, visit: Callable[..., Visit]) -> None:
    victor = visit("victor")
    victor.ask(QUESTION)
    expect(victor.page.get_by_text("No encontré esto en los documentos")).to_be_visible()
    body = victor.page.locator("main").inner_text()
    assert TITLE not in body
    assert "16 días" not in body
    victor.check_accessibility()


def test_on_a_phone_the_page_opens_over_the_answer(
    uploaded: str, visit: Callable[..., Visit]
) -> None:
    raul = visit("raul", PHONE, color_scheme="dark", has_touch=True, is_mobile=True)
    raul.ask(QUESTION)
    raul.check_fits()
    page = raul.page
    cite = page.locator("a.cite").first
    cite.tap()
    viewer = page.locator("#visor")
    expect(viewer.get_by_role("heading", name=TITLE)).to_be_visible()
    expect(viewer).to_be_focused()
    raul.check_fits()
    raul.check_accessibility()
    page.keyboard.press("Escape")
    expect(viewer).to_be_hidden()
    expect(cite).to_be_focused()
