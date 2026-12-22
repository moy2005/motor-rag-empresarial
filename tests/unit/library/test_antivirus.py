"""El cliente de clamd nunca da por limpio lo que no pudo revisar (ADR 0034)."""

from pathlib import Path

import pytest

from motor_rag.library.domain.files import InfectedFileError, ScannerUnavailableError
from motor_rag.library.infrastructure.antivirus import CHUNK_BYTES, ClamdScanner
from tests.fixtures.clamd import THREAT, closed_address, fake_clamd


def scanner(address: str) -> ClamdScanner:
    host, port = address.rsplit(":", 1)
    return ClamdScanner(host, int(port))


def write(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "archivo"
    path.write_bytes(data)
    return path


def test_a_clean_file_passes_whole(tmp_path: Path) -> None:
    data = b"x" * (CHUNK_BYTES * 3 + 17)  # varios trozos
    with fake_clamd() as clamd:
        scanner(clamd.address).scan(write(tmp_path, data))
    assert clamd.received == [data]


def test_a_threat_is_refused_and_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with fake_clamd() as clamd, pytest.raises(InfectedFileError):
        scanner(clamd.address).scan(write(tmp_path, b"inicio " + THREAT))
    assert "antivirus_found: Docta.Prueba-1" in caplog.text


@pytest.mark.parametrize(
    "reply",
    [b"INSTREAM size limit exceeded. ERROR\0", b"stream: algo raro\0", b""],
)
def test_anything_else_is_not_clean(tmp_path: Path, reply: bytes) -> None:
    with fake_clamd() as clamd:
        clamd.reply = reply
        with pytest.raises(ScannerUnavailableError):
            scanner(clamd.address).scan(write(tmp_path, b"hola"))


def test_no_answer_is_not_clean(tmp_path: Path) -> None:
    with pytest.raises(ScannerUnavailableError):
        scanner(closed_address()).scan(write(tmp_path, b"hola"))
