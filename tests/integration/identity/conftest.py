import time
from collections.abc import Callable

import pytest
from celery import current_app
from django.test import Client

from motor_rag.identity.domain import totp
from motor_rag.identity.domain.tokens import hash_secret
from motor_rag.identity.infrastructure.secret_box import seal
from motor_rag.identity.models import BackupCode, TotpDevice, User
from motor_rag.shared.infrastructure import queue

PASSWORD = "Prueba-larga-2026!"


@pytest.fixture(autouse=True)
def real_queue(monkeypatch: pytest.MonkeyPatch) -> Callable[..., bool]:
    """Las tareas corren en el momento, con sus reintentos. Devuelve la función original."""
    original = queue.send

    def run_now(task: str, *args: str) -> bool:
        if not queue.responds():
            return original(task, *args)
        current_app.tasks[task].apply(args=args)
        return True

    monkeypatch.setattr(queue, "send", run_now)
    return original


@pytest.fixture
def person(db: None) -> User:
    return User.objects.create_user("ana@empresa.mx", "Ana Ruiz", PASSWORD)


@pytest.fixture
def with_second_factor(person: User) -> Callable[[], str]:
    """Activa TOTP para `person` y devuelve una función que da el código vigente."""
    secret = totp.new_secret()
    TotpDevice.objects.create(user=person, secret=seal(secret), confirmed_at="2026-01-01T00:00Z")
    BackupCode.objects.create(user=person, code_hash=hash_secret("abcde-fghjk"))
    return lambda: totp.code_at(secret, int(time.time() // totp.STEP_SECONDS))


def log_in(client: Client, email: str = "ana@empresa.mx", password: str = PASSWORD) -> None:
    client.post("/entrar/", {"email": email, "password": password})
