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
from tests.fixtures.cloudinary import SECRET, URL, FakeCloudinary

DATA = b"%PDF-1.4\r\n--contenido\x00\xff\r\n"
KEY = key_for(hashlib.sha256(DATA).hexdigest())


def client_for(server: FakeCloudinary, url: str = URL) -> CloudinaryClient:
    return CloudinaryClient(Account.from_url(url), "docta", api=server.url, timeout=1)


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
    assert SECRET not in repr(Account.from_url(URL))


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
        client_for(cloudinary, URL.replace(SECRET, "otro")).upload(KEY, DATA)
    unreachable = CloudinaryClient(Account.from_url(URL), "docta", api="http://127.0.0.1:1")
    with pytest.raises(FileStoreDownError):
        unreachable.download(KEY)
    assert "signature" not in caplog.text
    assert SECRET not in caplog.text


def env_with(url: str) -> Env:
    return Env.model_validate(
        {
            "django_secret_key": "x",
            "database_url": "postgres://x",
            "library_storage": "cloudinary",
            "cloudinary_url": url,
        }
    )


def test_accepts_what_the_panel_gives() -> None:
    assert env_with(URL).cloudinary_url.get_secret_value() == URL


@pytest.mark.parametrize(
    "url", ["", "CLOUDINARY_URL=" + URL, "cloudinary://<clave>:x@nube", "https://nube"]
)
def test_says_what_is_wrong_without_showing_it(url: str) -> None:
    with pytest.raises(ValidationError, match="CLOUDINARY_URL") as error:
        env_with(url)
    assert SECRET not in str(error.value)
