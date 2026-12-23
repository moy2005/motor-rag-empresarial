"""Docta de verdad en un navegador de verdad: servidor, WebSocket, base y Chromium.

docker compose --profile test run --rm e2e

Fuera de esa imagen se omite (tests/conftest.py): no hay navegador. La IA es la simulada. Lo
que se guarda se queda en la base de pruebas, que se borra al terminar: por eso corre aparte.
"""

import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler
from django.db import connections
from django.test import override_settings
from django.test.utils import setup_databases, teardown_databases
from playwright.sync_api import sync_playwright

from motor_rag.access.models import Department
from tests.integration.library.support import PASSWORD, person

AXE = next((Path(__file__).resolve().parents[1] / "a11y").glob("axe-*.min.js"))
RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
DESKTOP = {"width": 1440, "height": 900}
PHONE = {"width": 375, "height": 812}


@pytest.fixture(scope="session")
def database(django_test_environment: None, django_db_blocker: Any) -> Iterator[None]:
    """Una base nueva, que se borra al final.

    No usa `django_db_setup`: solo crea la base si alguna prueba lleva la marca `django_db`, y
    sin ella esto escribiría en la de desarrollo.
    """
    with django_db_blocker.unblock():
        created = setup_databases(verbosity=0, interactive=False)
        name = str(connections["default"].settings_dict["NAME"])
        if not name.startswith("test_"):
            pytest.exit(f"«{name}» no es una base de pruebas: no se escribe en ella.", 1)
        # Sin conexiones guardadas: si no, al final no se puede borrar.
        connections["default"].settings_dict["CONN_MAX_AGE"] = 0
        yield
        teardown_databases(created, verbosity=0)


@pytest.fixture(scope="session")
def site(
    database: None,
    django_db_blocker: Any,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[str]:
    """La dirección de Docta con dos departamentos y tres personas."""
    from config.asgi import application

    with (
        django_db_blocker.unblock(),
        override_settings(LIBRARY_STORAGE_DIR=tmp_path_factory.mktemp("archivos")),
    ):
        people = Department.objects.create(name="Personal (e2e)", slug="e2e-personal")
        sales = Department.objects.create(name="Ventas (e2e)", slug="e2e-ventas")
        person("elena@prueba.test", people, "editor")
        person("raul@prueba.test", people, "reader")
        person("victor@prueba.test", sales, "reader")
        connections.close_all()

        listening = socket.create_server(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(ASGIStaticFilesHandler(application), lifespan="off", log_level="warning")
        )
        thread = threading.Thread(target=server.run, args=([listening],), daemon=True)
        thread.start()
        limit = time.monotonic() + 20
        while not server.started:
            assert thread.is_alive(), "el servidor no arrancó"
            assert time.monotonic() < limit, "el servidor tardó demasiado"
            time.sleep(0.05)
        yield f"http://localhost:{listening.getsockname()[1]}"
        server.should_exit = True
        thread.join(20)
        assert not thread.is_alive(), "el servidor no se detuvo"


@pytest.fixture(scope="session")
def chromium(site: str) -> Iterator[Any]:
    """Depende de `site` para cerrarse antes: con Playwright abierto, Django no usa la base."""
    with sync_playwright() as tools:
        browser = tools.chromium.launch()
        yield browser
        browser.close()


@dataclass
class Visit:
    """La pantalla de una persona y todo lo que su navegador pidió."""

    page: Any
    site: str
    outside: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    # axe y las fotos agregan estilos en línea; la CSP los bloquea, como debe. Mientras
    # trabajan, esos avisos son de la herramienta y no de Docta.
    auditing: bool = False

    def __post_init__(self) -> None:
        own = (f"{self.site}/", f"{self.site.replace('http', 'ws', 1)}/", "data:", "blob:")

        def asked(address: str) -> None:
            if not address.startswith(own):
                self.outside.append(address)

        self.page.on("request", lambda request: asked(request.url))
        self.page.on("websocket", lambda ws: asked(ws.url))
        self.page.on("pageerror", lambda error: self.problems.append(str(error)))

        def logged(message: Any) -> None:
            from_axe = self.auditing and message.text.startswith("Applying inline style violates")
            if message.type == "error" and not from_axe:
                self.problems.append(message.text)

        self.page.on("console", logged)

    def go(self, path: str) -> None:
        self.page.goto(f"{self.site}{path}")

    def sign_in(self, name: str) -> None:
        self.go("/entrar/")
        self.page.get_by_label("Correo de trabajo").fill(f"{name}@prueba.test")
        self.page.get_by_label("Contraseña").fill(PASSWORD)
        self.page.get_by_role("button", name="Entrar").click()
        self.page.wait_for_url(lambda address: "/entrar" not in address)

    def ask(self, question: str) -> None:
        self.go("/preguntar/")
        self.page.get_by_label("Tu pregunta").fill(question)
        self.page.get_by_role("button", name="Preguntar", exact=True).click()
        self.page.locator("article.exchange").wait_for()

    @contextmanager
    def tool(self) -> Iterator[None]:
        self.auditing = True
        try:
            yield
            # Los avisos de la consola llegan después: se espera uno propio, que va detrás.
            with self.page.expect_console_message(lambda m: m.text == "fin"):
                self.page.evaluate(
                    "requestAnimationFrame(() => setTimeout(() => console.log('fin'), 50))"
                )
        finally:
            self.auditing = False

    def accessibility_problems(self) -> list[str]:
        with self.tool():
            self.page.evaluate(AXE.read_text(encoding="utf-8"))
            found = self.page.evaluate(
                "rules => axe.run(document, {runOnly: rules}).then(r => r.violations.map("
                "v => `${v.id}: ${v.nodes.map(n => n.target.join(' ')).join(', ')}`))",
                RULES,
            )
        return list(found)

    def check_accessibility(self) -> None:
        assert self.accessibility_problems() == []

    def check_fits(self) -> None:
        """Nada obliga a mover la pantalla de lado."""
        assert self.page.evaluate(
            "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        )


@pytest.fixture
def visit(chromium: Any, site: str) -> Iterator[Callable[..., Visit]]:
    contexts, visits = [], []

    def start(name: str, size: dict[str, int] = DESKTOP, **options: Any) -> Visit:
        context = chromium.new_context(viewport=size, locale="es-MX", **options)
        context.set_default_timeout(15_000)
        contexts.append(context)
        opened = Visit(context.new_page(), site)
        visits.append(opened)
        opened.sign_in(name)
        return opened

    yield start
    for context in contexts:
        context.close()
    # Ninguna pantalla pide nada fuera de Docta ni deja errores en la consola.
    assert [address for v in visits for address in v.outside] == []
    assert [problem for v in visits for problem in v.problems] == []
