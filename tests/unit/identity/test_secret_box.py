"""Secreto de 2FA cifrado en reposo (fase 9)."""

import pytest
from pytest_django.fixtures import Settings

from motor_rag.identity.infrastructure.secret_box import PREFIX, SealedSecretError, seal, unseal

SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


def test_round_trip_without_the_secret_in_sight() -> None:
    sealed = seal(SECRET)
    assert sealed.startswith(PREFIX)
    assert SECRET not in sealed
    assert len(sealed) <= 255
    assert unseal(sealed) == SECRET
    assert seal(SECRET) != sealed  # cada vez con su propio vector inicial


def test_rotating_the_key_keeps_the_old_ones_readable(settings: Settings) -> None:
    sealed = seal(SECRET)
    settings.SECRET_KEY_FALLBACKS = [settings.SECRET_KEY]
    settings.SECRET_KEY = "otra-llave-" + "x" * 50
    assert unseal(sealed) == SECRET
    settings.SECRET_KEY_FALLBACKS = []
    with pytest.raises(SealedSecretError):
        unseal(sealed)


@pytest.mark.parametrize("stored", [SECRET, PREFIX + "basura", PREFIX])
def test_plain_or_damaged_values_are_refused(stored: str) -> None:
    with pytest.raises(SealedSecretError):
        unseal(stored)
