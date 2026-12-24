"""Documentos en Cloudinary, para un alojamiento que borra su disco (ADR 0040).

Se guardan como `raw` y `authenticated`: no tienen dirección pública. Solo el servidor los lee,
con peticiones firmadas. Sin la biblioteca oficial: son tres llamadas.
"""

import hashlib
import http.client
import io
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, BinaryIO
from uuid import uuid4

from motor_rag.library.domain.files import MEGABYTE, FileStoreDownError
from motor_rag.library.infrastructure.storage import LocalFileStorage

logger = logging.getLogger(__name__)

API = "https://api.cloudinary.com"
# Tope por archivo `raw` del plan gratuito.
MAX_BYTES = 10 * MEGABYTE
TIMEOUT_SECONDS = 20


@dataclass(frozen=True, slots=True)
class Account:
    cloud: str
    key: str
    secret: str = field(repr=False)

    @classmethod
    def from_url(cls, url: str) -> "Account":
        """`cloudinary://clave:secreto@nube`, como lo da el panel de Cloudinary."""
        parts = urllib.parse.urlsplit(url)
        if not (parts.scheme == "cloudinary" and parts.hostname and parts.username):
            raise ValueError("CLOUDINARY_URL no tiene la forma cloudinary://clave:secreto@nube")
        # `hostname` pasa todo a minúsculas; el nombre de la nube las distingue.
        return cls(parts.netloc.rpartition("@")[2], parts.username, parts.password or "")

    def sign(self, params: dict[str, str]) -> dict[str, str]:
        text = "&".join(f"{name}={params[name]}" for name in sorted(params))
        signature = hashlib.sha256((text + self.secret).encode()).hexdigest()
        return {**params, "api_key": self.key, "signature": signature}


class CloudinaryClient:
    def __init__(
        self,
        account: Account,
        folder: str,
        *,
        api: str = "",
        timeout: int = TIMEOUT_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._account = account
        self._folder = folder
        self._base = f"{api or API}/v1_1/{account.cloud}/raw"
        self._timeout = timeout
        self._clock = clock

    def public_id(self, key: str) -> str:
        return f"{self._folder}/{key}"

    def upload(self, key: str, data: bytes) -> None:
        fields = self._signed(key, overwrite="true")
        body, content_type = _multipart(fields, data)
        answer = self._json("upload", body, content_type)
        if answer.get("bytes") != len(data) or answer.get("type") != "authenticated":
            logger.warning("file_store_error: upload incomplete")
            raise FileStoreDownError

    def download(self, key: str) -> bytes:
        """Lanza `FileNotFoundError` si no está."""
        with self._get(key) as response:
            try:
                data: bytes = response.read(MAX_BYTES + 1)
            except (OSError, http.client.HTTPException) as error:
                raise _down(error) from None
        # La clave es el hash del contenido: un archivo cortado o cambiado no pasa.
        if hashlib.sha256(data).hexdigest() != key.rpartition("/")[2]:
            logger.warning("file_store_error: content does not match its key")
            raise FileStoreDownError
        return data

    def exists(self, key: str) -> bool:
        """Abre la descarga sin leerla: no gasta el límite por hora de la API de administración."""
        try:
            self._get(key).close()
        except FileNotFoundError:
            return False
        return True

    def destroy(self, key: str) -> None:
        body = urllib.parse.urlencode(self._signed(key)).encode()
        answer = self._json("destroy", body, "application/x-www-form-urlencoded")
        if answer.get("result") not in {"ok", "not found"}:
            logger.warning("file_store_error: destroy refused")
            raise FileStoreDownError

    def _signed(self, key: str, **extra: str) -> dict[str, str]:
        params = {"public_id": self.public_id(key), "type": "authenticated", **extra}
        return self._account.sign({**params, "timestamp": str(int(self._clock()))})

    def _get(self, key: str) -> http.client.HTTPResponse:
        query = urllib.parse.urlencode(self._signed(key))
        return self._open(urllib.request.Request(f"{self._base}/download?{query}"))  # noqa: S310

    def _json(self, action: str, body: bytes, content_type: str) -> dict[str, Any]:
        request = urllib.request.Request(  # noqa: S310 (dirección fija)
            f"{self._base}/{action}", data=body, headers={"Content-Type": content_type}
        )
        try:
            with self._open(request) as response:
                answer = json.load(response)
        except FileNotFoundError:
            raise FileStoreDownError from None  # aquí un 404 es la nube, no el archivo
        except (OSError, http.client.HTTPException, ValueError) as error:
            if isinstance(error, FileStoreDownError):
                raise
            raise _down(error) from None
        return answer if isinstance(answer, dict) else {}

    def _open(self, request: urllib.request.Request) -> http.client.HTTPResponse:
        """Nunca registra la dirección: lleva la firma."""
        try:
            response: http.client.HTTPResponse = urllib.request.urlopen(  # noqa: S310
                request, timeout=self._timeout
            )
        except urllib.error.HTTPError as error:
            error.close()
            if error.code == http.HTTPStatus.NOT_FOUND:
                raise FileNotFoundError("El archivo no está en Cloudinary.") from None
            logger.warning("file_store_error: status %s", error.code)
            raise FileStoreDownError from None
        except (OSError, http.client.HTTPException) as error:
            raise _down(error) from None
        return response


class CloudinaryStorage:
    """Cloudinary con una copia en el disco local, que se puede perder. La copia evita bajar el
    PDF completo por cada página que alguien abre. Lo generado (imágenes) vive solo en ella."""

    def __init__(self, client: CloudinaryClient, copies: LocalFileStorage) -> None:
        self._client = client
        self._copies = copies

    def save(self, key: str, source: BinaryIO) -> None:
        data = source.read()
        self._client.upload(key, data)
        self._copies.save(key, io.BytesIO(data))

    def open(self, key: str) -> BinaryIO:
        if not self._copies.exists(key):
            self._copies.save(key, io.BytesIO(self._client.download(key)))
        return self._copies.open(key)

    def exists(self, key: str) -> bool:
        return self._copies.exists(key) or self._client.exists(key)

    def delete(self, key: str) -> None:
        self._copies.delete(key)
        self._client.destroy(key)

    def read_derived(self, key: str, name: str) -> bytes | None:
        return self._copies.read_derived(key, name)

    def save_derived(self, key: str, name: str, data: bytes) -> None:
        self._copies.save_derived(key, name, data)


def _down(error: Exception) -> FileStoreDownError:
    logger.warning("file_store_error: %s", type(error).__name__)
    return FileStoreDownError()


def _multipart(fields: dict[str, str], data: bytes) -> tuple[bytes, str]:
    boundary = uuid4().hex
    head = "".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        for name, value in fields.items()
    )
    head += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="archivo"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    )
    body = head.encode() + data + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"
