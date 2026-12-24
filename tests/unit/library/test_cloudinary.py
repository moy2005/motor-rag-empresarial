"""El adaptador de Cloudinary contra un servidor de mentira (ADR 0040)."""

import hashlib
import io
from pathlib import Path

import pytest
from pydantic import ValidationError

from config.settings.env import Env
from motor_rag.library.domain.files import FileStoreDownError
from motor_rag.library.infrastructure.cloudinary import (
    Account,
    CloudinaryClient,
    CloudinaryStorage,
)
from motor_rag.library.infrastructure.storage import LocalFileStorage, key_for
from tests.fixtures.cloudinary import CLOUD, SECRET, FakeCloudinary
from tests.fixtures.cloudinary import KEY as API_KEY

DATA = b"%PDF-1.4\r\n--contenido\x00\xff\r\n"
KEY = key_for(hashlib.sha256(DATA).hexdigest())


ACCOUNT = Account(CLOUD, API_KEY, SECRET)


def client_for(server: FakeCloudinary, account: Account = ACCOUNT) -> CloudinaryClient:
    return CloudinaryClient(account, "docta", api=server.url, timeout=1)


@pytest.fixture
def storage(cloudinary: FakeCloudinary, tmp_path: Path) -> CloudinaryStorage:
    return CloudinaryStorage(client_for(cloudinary), LocalFileStorage(tmp_path))


def test_signs_like_the_example_in_the_documentation() -> None:
    signed = Account("nube", "1234", "abcd").sign(
        {"timestamp": "1315060510", "public_id": "sample_image"}
    )
    text = b"public_id=sample_image&timestamp=1315060510abcd"
    assert signed["signature"] == hashlib.sha256(text).hexdigest()
    assert signed["api_key"] == "1234"


def test_the_secret_is_not_shown() -> None:
    assert SECRET not in repr(ACCOUNT)


def test_survives_losing_the_disk(
    cloudinary: FakeCloudinary, storage: CloudinaryStorage, tmp_path: Path
) -> None:
    storage.save(KEY, io.BytesIO(DATA))
    assert cloudinary.files == {f"docta/{KEY}": DATA}
    after_sleeping = CloudinaryStorage(client_for(cloudinary), LocalFileStorage(tmp_path / "otro"))
    assert after_sleeping.exists(KEY)
    with after_sleeping.open(KEY) as file:
        assert file.read() == DATA
    # La segunda vez sale de la copia.
    before = len(cloudinary.requests)
    with after_sleeping.open(KEY) as file:
        assert file.read() == DATA
    assert after_sleeping.exists(KEY)
    assert len(cloudinary.requests) == before


def test_deletes_the_file_its_copy_and_its_images(
    cloudinary: FakeCloudinary, storage: CloudinaryStorage, tmp_path: Path
) -> None:
    storage.save(KEY, io.BytesIO(DATA))
    storage.save_derived(KEY, "1.png", b"imagen")
    assert storage.read_derived(KEY, "1.png") == b"imagen"
    storage.delete(KEY)
    storage.delete(KEY)  # repetirlo no falla
    assert not storage.exists(KEY)
    assert not cloudinary.files
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]
    with pytest.raises(FileNotFoundError):
        storage.open(KEY)


def test_a_changed_file_is_never_served(
    cloudinary: FakeCloudinary, storage: CloudinaryStorage
) -> None:
    cloudinary.files[f"docta/{KEY}"] = DATA[:-1]
    with pytest.raises(FileStoreDownError):
        storage.open(KEY)


@pytest.mark.parametrize("status", [400, 401, 420, 500, 503])
def test_every_failure_can_be_retried(
    cloudinary: FakeCloudinary, storage: CloudinaryStorage, status: int
) -> None:
    cloudinary.status = status
    for action in (
        lambda: storage.save(KEY, io.BytesIO(DATA)),
        lambda: storage.open(KEY),
        lambda: storage.exists(KEY),
        lambda: storage.delete(KEY),
    ):
        with pytest.raises(FileStoreDownError):
            action()
    assert issubclass(FileStoreDownError, ConnectionError)


def test_a_missing_cloud_is_not_a_missing_file(
    cloudinary: FakeCloudinary, storage: CloudinaryStorage
) -> None:
    cloudinary.status = 404
    with pytest.raises(FileStoreDownError):
        storage.save(KEY, io.BytesIO(DATA))
    with pytest.raises(FileStoreDownError):
        storage.delete(KEY)


def test_wrong_secret_and_no_network(
    cloudinary: FakeCloudinary, caplog: pytest.LogCaptureFixture
) -> None:
    with pytest.raises(FileStoreDownError):
        client_for(cloudinary, Account(CLOUD, API_KEY, "otro")).upload(KEY, DATA)
    unreachable = CloudinaryClient(ACCOUNT, "docta", api="http://127.0.0.1:1")
    with pytest.raises(FileStoreDownError):
        unreachable.download(KEY)
    assert "signature" not in caplog.text
    assert SECRET not in caplog.text


def env_with(**values: str) -> Env:
    account = {
        "cloudinary_cloud_name": CLOUD,
        "cloudinary_api_key": API_KEY,
        "cloudinary_api_secret": SECRET,
    }
    base = {"django_secret_key": "x", "database_url": "postgres://x"}
    return Env.model_validate({**base, "library_storage": "cloudinary", **account, **values})


def test_the_account_must_be_complete() -> None:
    assert env_with().cloudinary_api_secret.get_secret_value() == SECRET
    for name in ("cloudinary_cloud_name", "cloudinary_api_key", "cloudinary_api_secret"):
        with pytest.raises(ValidationError, match="CLOUDINARY_API_SECRET") as error:
            env_with(**{name: ""})
        assert SECRET not in str(error.value)
        assert env_with(**{name: "", "library_storage": "disk"}).library_storage == "disk"
