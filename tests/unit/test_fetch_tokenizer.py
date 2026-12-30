"""La descarga del tokenizador se repite si el servidor deja de contestar."""

import hashlib
import io
from pathlib import Path

import pytest

from scripts import fetch_tokenizer as fetch

DATA = b"tokenizador de prueba"


class Stalled(io.BytesIO):
    def read(self, _size: int | None = -1, /) -> bytes:
        raise TimeoutError("The read operation timed out")


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "modelo" / "tokenizer.json"
    monkeypatch.setattr(fetch, "TARGET", path)
    monkeypatch.setattr(fetch, "SIZE", len(DATA))
    monkeypatch.setattr(fetch, "SHA256", hashlib.sha256(DATA).hexdigest())
    monkeypatch.setattr("time.sleep", lambda _seconds: None)
    return path


def answer_with(monkeypatch: pytest.MonkeyPatch, *responses: io.BytesIO) -> None:
    pending = iter(responses)
    monkeypatch.setattr("urllib.request.urlopen", lambda *_a, **_k: next(pending))


def test_tries_again_when_the_server_stalls(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    answer_with(monkeypatch, Stalled(), io.BytesIO(DATA))
    assert fetch.main() == 0
    assert target.read_bytes() == DATA


def test_gives_up_and_leaves_nothing_behind(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    answer_with(monkeypatch, *[Stalled() for _ in range(fetch.ATTEMPTS)])
    assert fetch.main() == 1
    assert list(target.parent.iterdir()) == []


def test_rejects_another_file(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    answer_with(monkeypatch, io.BytesIO(DATA[::-1]))
    assert fetch.main() == 1
    assert list(target.parent.iterdir()) == []
