"""Cifra en reposo el secreto de las apps de autenticación (fase 9).

Con una copia de la base sola no se pueden generar códigos: falta la llave, que sale de
`SECRET_KEY`. Para cambiarla sin romper el 2FA de nadie, la anterior se deja en
`SECRET_KEY_FALLBACKS`: se sigue pudiendo leer lo cifrado con ella.
"""

import base64

from cryptography.fernet import Fernet, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings

# Versión del formato: permite cambiar de cifrado sin adivinar qué hay guardado.
PREFIX = "f1:"
_PURPOSE = b"docta/identity/totp-secret"


class SealedSecretError(ValueError):
    """Lo guardado no está cifrado o no se puede abrir con ninguna llave."""


def _fernet(secret_key: str) -> Fernet:
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_PURPOSE).derive(
        secret_key.encode()
    )
    return Fernet(base64.urlsafe_b64encode(key))


def _box() -> MultiFernet:
    keys = [settings.SECRET_KEY, *getattr(settings, "SECRET_KEY_FALLBACKS", [])]
    return MultiFernet([_fernet(key) for key in keys])


def seal(secret: str) -> str:
    return PREFIX + _box().encrypt(secret.encode()).decode()


def unseal(value: str) -> str:
    if not value.startswith(PREFIX):
        raise SealedSecretError("el secreto no está cifrado")
    try:
        return _box().decrypt(value.removeprefix(PREFIX).encode()).decode()
    except Exception as error:  # InvalidToken y datos dañados
        raise SealedSecretError("no se pudo abrir el secreto") from error
