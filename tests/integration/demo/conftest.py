"""El corpus ficticio cargado una vez, y la demo encendida."""

import pytest
from pytest_django.fixtures import Settings

from tests.fixtures.corpus import loaded_corpus  # noqa: F401 (fixture)


@pytest.fixture(autouse=True)
def demo_on(settings: Settings) -> None:
    settings.DEMO_ENABLED = True
    settings.DEMO_DAILY_VISITS = 100
    settings.DEMO_QUESTIONS = 30
