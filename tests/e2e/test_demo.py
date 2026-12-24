"""Entrar a la demo sin cuenta, en computadora y en celular (ADR 0042)."""

from collections.abc import Iterator
from typing import Any

import pytest
from django.test import override_settings
from playwright.sync_api import expect

from tests.e2e.conftest import DESKTOP, PHONE, Visit


@pytest.fixture
def demo_on() -> Iterator[None]:
    with override_settings(DEMO_ENABLED=True):
        yield


@pytest.mark.usefixtures("demo_on")
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["computadora", "celular"])
def test_enter_ask_and_change_role(chromium: Any, site: str, size: dict[str, int]) -> None:
    context = chromium.new_context(viewport=size, locale="es-MX")
    context.set_default_timeout(15_000)
    guest = Visit(context.new_page(), site)
    guest.go("/entrar/")
    guest.check_accessibility()
    guest.check_fits()
    guest.page.get_by_role("button", name="Persona sin departamento").click()

    flag = guest.page.get_by_role("complementary", name="Demo")
    expect(flag).to_contain_text("Persona sin departamento")
    guest.check_accessibility()
    guest.check_fits()
    guest.page.get_by_role("button", name="¿Cuántos días de vacaciones").click()
    guest.page.locator("article.exchange").wait_for()
    expect(flag).to_be_visible()

    guest.page.get_by_role("button", name="Cambiar de rol").click()
    expect(guest.page.get_by_role("heading", name="Prueba Docta")).to_be_visible()
    guest.page.get_by_text("Tengo una cuenta").click()
    expect(guest.page.get_by_label("Correo de trabajo")).to_be_visible()
    guest.check_accessibility()
    assert (guest.outside, guest.problems) == ([], [])
    context.close()
