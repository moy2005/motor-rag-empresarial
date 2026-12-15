import pytest


@pytest.fixture(autouse=True)
def _no_external_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ninguna prueba debe llamar a servicios externos reales."""
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "")
