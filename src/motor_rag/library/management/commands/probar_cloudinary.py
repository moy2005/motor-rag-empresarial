"""Comprueba la cuenta de Cloudinary de `.env` con un archivo ficticio, que borra al
final. No toca los documentos ni la base: usa una carpeta aparte.

Uso: python manage.py probar_cloudinary
"""

import hashlib
import secrets
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from functools import partial
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from motor_rag.library.domain.files import FileStoreDownError
from motor_rag.library.infrastructure.cloudinary import CloudinaryClient
from motor_rag.library.infrastructure.storage import key_for
from motor_rag.library.infrastructure.wiring import cloudinary_account

DELIVERY = "https://res.cloudinary.com"


def is_private(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=20).close()  # noqa: S310 (dirección fija)
    except urllib.error.HTTPError as error:
        error.close()
        return True
    return False


class Command(BaseCommand):
    help = "Comprueba que Cloudinary guarda, protege, devuelve y borra un archivo ficticio."

    def handle(self, *_args: Any, **_options: Any) -> None:
        account = cloudinary_account()
        if not (account.cloud and account.key and account.secret):
            raise CommandError(
                "Faltan CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY o CLOUDINARY_API_SECRET en .env."
            )
        client = CloudinaryClient(account, f"{settings.CLOUDINARY_FOLDER}-prueba")
        # Ficticio y distinto cada vez, del tamaño de un PDF pequeño.
        data = b"%PDF-1.4 archivo ficticio de prueba\n" + secrets.token_bytes(200_000)
        key = key_for(hashlib.sha256(data).hexdigest())
        try:
            self._step("Se guarda", lambda: client.upload(key, data))
            try:
                self._step("Se encuentra", lambda: client.exists(key))
                self._step("Se lee igual a como se guardó", lambda: client.download(key) == data)
                for kind in ("authenticated", "upload"):
                    link = f"{DELIVERY}/{account.cloud}/raw/{kind}/{client.public_id(key)}"
                    self._step(f"No se abre sin firma ({kind})", partial(is_private, link))
            finally:
                self._step("Se borra", lambda: client.destroy(key))
            self._step("Ya no está", lambda: not client.exists(key))
        except (FileStoreDownError, OSError) as error:
            raise CommandError(
                "Cloudinary no respondió o rechazó la petición. Revisa las tres variables: "
                "completas y sin espacios."
            ) from error
        self.stdout.write(self.style.SUCCESS("Cloudinary está listo."))

    def _step(self, name: str, check: Callable[[], bool | None]) -> None:
        start = time.perf_counter()
        # Lo que no devuelve nada avisa de una falla con una excepción.
        if check() is False:
            raise CommandError(f"MAL  {name}")
        self.stdout.write(f"ok  {name} ({(time.perf_counter() - start) * 1000:.0f} ms)")
