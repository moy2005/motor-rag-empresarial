from importlib.util import find_spec

import pytest
from django.core.cache import caches
from hypothesis import settings

from tests.fixtures.brevo import brevo  # noqa: F401
from tests.fixtures.cloudinary import cloudinary  # noqa: F401 (la usan varias carpetas)

# El recorrido en el navegador solo corre en la imagen `e2e`, que trae Playwright.
collect_ignore = [] if find_spec("playwright") else ["e2e"]

# Sin límite de tiempo por ejemplo: con la cobertura activa y el equipo ocupado, un ejemplo
# puede pasar de los 200 ms por defecto y la prueba fallaría sin que el código esté mal.
# print_blob deja en el error la forma de repetir el caso exacto.
settings.register_profile("motor_rag", deadline=None, print_blob=True)
settings.load_profile("motor_rag")


@pytest.fixture(autouse=True)
def _forget_query_vectors() -> None:
    """La memoria de búsquedas vive en el proceso: cada prueba empieza sin ella."""
    caches["query_vectors"].clear()


@pytest.fixture(autouse=True)
def _no_external_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ninguna prueba debe llamar a servicios externos reales."""
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "")
