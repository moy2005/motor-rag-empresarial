"""Subir, descargar y eliminar con los archivos en Cloudinary, también cuando se cae."""

import io
import shutil
from pathlib import Path
from typing import Any

import pytest
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import Client
from pydantic import SecretStr
from pytest_django.fixtures import Settings

from motor_rag.access.models import Department
from motor_rag.library.infrastructure import cloudinary as adapter
from motor_rag.library.infrastructure.models import FileBlob, FileDeletion
from motor_rag.library.interface.tasks import delete_pending_files
from motor_rag.library.management.commands import probar_cloudinary
from tests.fixtures.cloudinary import CLOUD, KEY, SECRET, FakeCloudinary
from tests.integration.library.support import (
    all_documents,
    drain,
    logged,
    pdf_bytes,
    person,
    send,
)

pytestmark = pytest.mark.django_db
DOWN = "El almacén de archivos no responde"


@pytest.fixture(autouse=True)
def online(settings: Settings, cloudinary: FakeCloudinary, monkeypatch: pytest.MonkeyPatch) -> None:
    settings.LIBRARY_STORAGE = "cloudinary"
    settings.CLOUDINARY_CLOUD_NAME = CLOUD
    settings.CLOUDINARY_API_KEY = KEY
    settings.CLOUDINARY_API_SECRET = SecretStr(SECRET)
    monkeypatch.setattr(adapter, "API", cloudinary.url)


@pytest.fixture
def manager(legal: Department) -> Client:
    person("mario@empresa.mx", legal, "manager")
    return logged("mario@empresa.mx")


def upload(client: Client, legal: Department, data: bytes) -> str:
    """Devuelve la dirección del documento."""
    return str(send(client, legal, data, title="Política")["Location"])


def purge(client: Client, url: str) -> Any:
    client.post(f"{url}archivar/")
    return client.post(f"{url}eliminar/", {"confirm": "on"}, follow=True)


def test_reads_after_losing_the_disk(
    manager: Client, legal: Department, cloudinary: FakeCloudinary, storage_dir: Path
) -> None:
    data = pdf_bytes(2)
    url = upload(manager, legal, data)
    assert list(cloudinary.files.values()) == [data]
    shutil.rmtree(storage_dir)
    assert drain(manager.get(f"{url}descargar/")) == data


def test_down_while_uploading_saves_nothing(
    manager: Client, legal: Department, cloudinary: FakeCloudinary
) -> None:
    cloudinary.status = 503
    response = send(manager, legal, pdf_bytes())
    assert DOWN in response.content.decode()
    assert not all_documents("mario@empresa.mx")
    assert not FileBlob.objects.exists()


def test_down_while_downloading_says_so(
    manager: Client, legal: Department, cloudinary: FakeCloudinary, storage_dir: Path
) -> None:
    url = upload(manager, legal, pdf_bytes())
    shutil.rmtree(storage_dir)
    cloudinary.status = 503
    assert DOWN in manager.get(f"{url}descargar/", follow=True).content.decode()


def test_down_while_purging_deletes_the_file_later(
    manager: Client,
    legal: Department,
    cloudinary: FakeCloudinary,
    django_capture_on_commit_callbacks: Any,
) -> None:
    url = upload(manager, legal, pdf_bytes())
    cloudinary.status = 503
    with django_capture_on_commit_callbacks(execute=True):
        page = purge(manager, url)
    assert "para siempre" in page.content.decode()
    assert len(cloudinary.files) == 1
    assert delete_pending_files() == 0
    assert FileDeletion.objects.count() == 1

    cloudinary.status = 0
    assert delete_pending_files() == 1
    assert not cloudinary.files
    assert not FileDeletion.objects.exists()


def test_uploading_it_again_cancels_the_deletion(
    manager: Client, legal: Department, cloudinary: FakeCloudinary
) -> None:
    data = pdf_bytes()
    purge(manager, upload(manager, legal, data))  # sin confirmar la transacción: queda pendiente
    assert FileDeletion.objects.count() == 1
    upload(manager, legal, data)
    assert delete_pending_files() == 0
    assert list(cloudinary.files.values()) == [data]


def test_the_worker_only_reads_and_deletes_the_list() -> None:
    def allowed(action: str) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT has_table_privilege('motor_worker', 'file_deletion', %s)", [action]
            )
            return bool(cursor.fetchone()[0])

    granted = {a for a in ("SELECT", "INSERT", "UPDATE", "DELETE") if allowed(a)}
    assert granted == {"SELECT", "DELETE"}


def test_the_command_checks_the_account_and_leaves_nothing(
    cloudinary: FakeCloudinary, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setattr(probar_cloudinary, "DELIVERY", cloudinary.url)
    out = io.StringIO()
    call_command("probar_cloudinary", stdout=out)
    assert "Cloudinary está listo" in out.getvalue()
    assert not cloudinary.files

    settings.CLOUDINARY_API_SECRET = SecretStr("")
    with pytest.raises(CommandError, match="CLOUDINARY_API_SECRET"):
        call_command("probar_cloudinary", stdout=out)
    settings.CLOUDINARY_API_SECRET = SecretStr("otro")
    with pytest.raises(CommandError, match="rechazó"):
        call_command("probar_cloudinary", stdout=out)
