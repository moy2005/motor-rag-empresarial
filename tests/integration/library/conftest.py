from pathlib import Path

import pytest
from django.test import Client
from pytest_django.fixtures import Settings

from motor_rag.access.models import Department
from tests.integration.library.support import logged, person


@pytest.fixture(autouse=True)
def storage_dir(settings: Settings, tmp_path: Path) -> Path:
    settings.LIBRARY_STORAGE_DIR = tmp_path / "archivos"
    settings.LIBRARY_MAX_UPLOAD_BYTES = 1024 * 1024
    return tmp_path / "archivos"


@pytest.fixture
def legal() -> Department:
    return Department.objects.create(name="Legal", slug="legal")


@pytest.fixture
def editor(legal: Department) -> Client:
    person("eva@empresa.mx", legal, "editor")
    return logged("eva@empresa.mx")
