"""Antivirus opcional: clamd por TCP con su protocolo INSTREAM (ADR 0034)."""

import logging
import socket
import struct
from pathlib import Path

from motor_rag.library.domain.files import InfectedFileError, ScannerUnavailableError

logger = logging.getLogger(__name__)

CHUNK_BYTES = 64 * 1024
CONNECT_SECONDS = 3.0
# Un archivo de 50 MB con muchos documentos dentro puede tardar; más que esto es una falla.
SCAN_SECONDS = 120.0
MAX_REPLY_BYTES = 4096


class NoScanner:
    """Sin antivirus configurado."""

    def scan(self, _path: Path) -> None:
        return None


class ClamdScanner:
    """Si clamd no responde o no puede revisar el archivo, nunca lo da por limpio."""

    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = port

    def scan(self, path: Path) -> None:
        try:
            reply = self._send(path)
        except OSError as error:
            logger.warning("antivirus_unavailable: %s", type(error).__name__)
            raise ScannerUnavailableError from error
        if reply == "stream: OK":
            return
        if reply.startswith("stream: ") and reply.endswith(" FOUND"):
            logger.warning("antivirus_found: %s", reply[8:-6])
            raise InfectedFileError
        logger.warning("antivirus_error: %s", reply[:200])
        raise ScannerUnavailableError

    def _send(self, path: Path) -> str:
        with socket.create_connection((self.host, self.port), timeout=CONNECT_SECONDS) as conn:
            conn.settimeout(SCAN_SECONDS)
            conn.sendall(b"zINSTREAM\0")
            with path.open("rb") as source:
                while chunk := source.read(CHUNK_BYTES):
                    conn.sendall(struct.pack("!I", len(chunk)) + chunk)
            conn.sendall(struct.pack("!I", 0))
            reply = b""
            while not reply.endswith(b"\0") and len(reply) < MAX_REPLY_BYTES:
                part = conn.recv(MAX_REPLY_BYTES)
                if not part:
                    break
                reply += part
        return reply.rstrip(b"\0").decode("utf-8", "replace").strip()
