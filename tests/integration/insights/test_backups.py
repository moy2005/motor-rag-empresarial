"""Si Operación avisa cuando no hay un respaldo reciente (ADR 0038)."""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from django.test import Client
from django.utils import timezone
from pytest_django.fixtures import Settings

from tests.integration.insights.test_usage import logged as logged_with_role

pytestmark = pytest.mark.django_db
PAGE = "/gestion/operacion/"
TITLE = "¿Hay un respaldo reciente?"


@pytest.fixture
def admin() -> Client:
    return logged_with_role("ada@empresa.mx", "admin")


@pytest.fixture
def status_file(settings: Settings, tmp_path: Path) -> Path:
    settings.BACKUP_STATUS_FILE = tmp_path / "respaldos.json"
    return tmp_path / "respaldos.json"


def write(path: Path, *, hours: float | None = 5, **changes: Any) -> None:
    taken = None if hours is None else (timezone.now() - timedelta(hours=hours)).isoformat()
    data = {"error": "", "last_backup": taken, "bytes": 55 * 1024**2, "missing": 0, "copies": 3}
    path.write_text(json.dumps(data | changes), encoding="utf-8")


def page(client: Client) -> str:
    response = client.get(PAGE)
    assert response.status_code == 200
    return response.content.decode()


def test_a_recent_backup_shows_its_age_and_size(admin: Client, status_file: Path) -> None:
    write(status_file)
    html = page(admin)
    assert "hace 5" in html
    assert "55" in html
    assert "Se conservan 3 copias, cifradas." in html
    assert "36 horas" not in html


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"hours": 40}, "No hay un respaldo de las últimas 36 horas"),
        ({"hours": None, "copies": 0}, "No hay un respaldo de las últimas 36 horas"),
        ({"error": "key", "hours": None}, "Los respaldos están apagados"),
        ({"error": "space"}, "No hay espacio suficiente"),
        ({"error": "verify"}, "hay un archivo dañado"),
        ({"error": "otra-cosa"}, "El último intento no terminó"),
        ({"missing": 2}, "Faltan 2 archivos en el almacén"),
    ],
)
def test_problems_are_shown(
    admin: Client, status_file: Path, changes: dict[str, Any], expected: str
) -> None:
    write(status_file, **changes)
    assert expected in page(admin)


def test_a_service_that_never_ran_is_a_problem(admin: Client, status_file: Path) -> None:
    assert "No hay un respaldo de las últimas 36 horas" in page(admin)


@pytest.mark.parametrize("content", ["", "{", "[]", '{"error": ""}', '{"last_backup": 3}'])
def test_a_broken_status_does_not_break_the_page(
    admin: Client, status_file: Path, content: str
) -> None:
    status_file.write_text(content, encoding="utf-8")
    assert "El último respaldo falló" in page(admin)


def test_without_local_backups_the_page_says_nothing(admin: Client, settings: Settings) -> None:
    settings.BACKUP_STATUS_FILE = None
    assert TITLE not in page(admin)


def test_only_administrators_see_it(status_file: Path) -> None:
    write(status_file)
    assert logged_with_role("eva@empresa.mx", "member").get(PAGE).status_code == 404
