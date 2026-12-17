import pytest
from hypothesis import settings

# Sin límite de tiempo por ejemplo: con la cobertura activa y el equipo ocupado, un ejemplo
# puede pasar de los 200 ms por defecto y la prueba fallaría sin que el código esté mal.
# print_blob deja en el error la forma de repetir el caso exacto.
settings.register_profile("motor_rag", deadline=None, print_blob=True)
settings.load_profile("motor_rag")


@pytest.fixture(autouse=True)
def _no_external_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ninguna prueba debe llamar a servicios externos reales."""
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "")
