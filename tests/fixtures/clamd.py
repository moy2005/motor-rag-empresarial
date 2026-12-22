"""Un clamd simulado: habla INSTREAM y responde según el contenido, sin firmas reales."""

import socket
import struct
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

# Marca inventada para simular una amenaza. No es la cadena EICAR: esa la pondría en
# cuarentena el antivirus del equipo de quien corre las pruebas.
THREAT = b"DOCTA-PRUEBA-AMENAZA"


@dataclass
class FakeClamd:
    address: str
    received: list[bytes] = field(default_factory=list)
    reply: bytes | None = None  # para forzar una respuesta, como un error de clamd


def _read_exact(conn: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        part = conn.recv(size - len(data))
        if not part:
            raise ConnectionError
        data += part
    return data


def _serve(server: socket.socket, state: FakeClamd) -> None:
    while True:
        try:
            conn, _ = server.accept()
        except OSError:
            return
        with conn:
            try:
                assert _read_exact(conn, 10) == b"zINSTREAM\0"
                body = b""
                while size := struct.unpack("!I", _read_exact(conn, 4))[0]:
                    body += _read_exact(conn, size)
            except (AssertionError, ConnectionError):
                continue
            state.received.append(body)
            if state.reply is not None:
                conn.sendall(state.reply)
            elif THREAT in body:
                conn.sendall(b"stream: Docta.Prueba-1 FOUND\0")
            else:
                conn.sendall(b"stream: OK\0")


@contextmanager
def fake_clamd() -> Iterator[FakeClamd]:
    server = socket.create_server(("127.0.0.1", 0))
    state = FakeClamd(address=f"127.0.0.1:{server.getsockname()[1]}")
    thread = threading.Thread(target=_serve, args=(server, state), daemon=True)
    thread.start()
    try:
        yield state
    finally:
        server.close()
        thread.join(5)


def closed_address() -> str:
    """Una dirección donde nadie escucha."""
    with socket.create_server(("127.0.0.1", 0)) as probe:
        port = probe.getsockname()[1]
    return f"127.0.0.1:{port}"
