"""Qué ve la persona cuando se cae un servicio (ADR 0037)."""

import asyncio
import re
from typing import Any

import pytest
from channels.layers import channel_layers
from channels_redis.core import RedisChannelLayer
from django.conf import settings as django_settings
from django.db import OperationalError
from django.test import Client
from pytest_django.fixtures import Settings

from config.settings.base import REDIS_TIMEOUTS
from motor_rag.chat.interface.consumers import WrittenAnswerConsumer
from motor_rag.identity.interface import asgi
from motor_rag.ingestion.infrastructure.operations import queue_status
from motor_rag.shared.infrastructure import queue

NOWHERE = "redis://127.0.0.1:1/0"  # nadie escucha en ese puerto


def test_settings_limit_how_long_the_database_can_hang() -> None:
    options = django_settings.DATABASES["default"]["OPTIONS"]
    assert options["connect_timeout"] <= 5
    assert options["tcp_user_timeout"] <= 10_000


def test_live_connections_outlast_each_wait_for_news() -> None:
    """redis-py 8 corta la lectura a los 5 s, lo mismo que Channels espera por turno."""
    assert REDIS_TIMEOUTS["socket_timeout"] > RedisChannelLayer.brpop_timeout


def test_the_written_answer_does_not_need_valkey() -> None:
    layer = channel_layers[WrittenAnswerConsumer.channel_layer_alias]
    assert type(layer).__name__ == "InMemoryChannelLayer"


class TestQueueDown:
    @pytest.fixture(autouse=True)
    def down(self, settings: Settings) -> None:
        settings.CELERY_BROKER_URL = NOWHERE

    def test_sending_does_not_raise(self) -> None:
        assert queue.send("ingestion.run", "x") is False

    def test_the_operation_panel_does_not_wait_for_workers(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "motor_rag.ingestion.infrastructure.operations._workers", lambda: pytest.fail("esperó")
        )
        status = queue_status()
        assert (status.waiting, status.workers) == (None, None)

    @pytest.mark.django_db
    def test_ready_says_it_but_keeps_serving(self, client: Client) -> None:
        response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json()["status"] == "degraded"
        assert response.json()["checks"]["redis"] == "error"


class TestDatabaseDown:
    @pytest.fixture(autouse=True)
    def down(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fail(*_: Any, **__: Any) -> None:
            raise OperationalError("la base no responde en db:5432")

        monkeypatch.setattr("django.db.backends.utils.CursorWrapper.execute", fail)
        monkeypatch.setattr("django.db.backends.base.base.BaseDatabaseWrapper.connect", fail)
        monkeypatch.setattr("django.db.backends.base.base.BaseDatabaseWrapper.cursor", fail)

    def test_the_page_says_so_without_details(self) -> None:
        client = Client(raise_request_exception=False)
        client.cookies[django_settings.SESSION_COOKIE_NAME] = "x" * 32
        response = client.get("/biblioteca/")
        page = response.content.decode()
        assert response.status_code == 503
        assert response["Retry-After"] == "30"
        assert "Docta no está disponible por ahora" in page
        assert response["X-Request-ID"] in page
        assert "Content-Security-Policy" in response.headers
        assert "db:5432" not in page

    def test_ready_takes_it_out(self) -> None:
        assert Client().get("/health/ready").status_code == 503

    def test_an_upload_is_not_cut_before_django(self) -> None:
        cookie = f"{django_settings.SESSION_COOKIE_NAME}={'x' * 32}".encode()
        scope = {"headers": [(b"cookie", cookie)]}
        assert asyncio.run(asgi.has_session(scope)) is False


def test_an_unknown_address_has_a_page(client: Client) -> None:
    response = client.get("/no-existe/")
    assert response.status_code == 404
    assert "No encontramos esta página" in response.content.decode()


@pytest.mark.django_db
def test_every_page_can_show_a_failed_request(client: Client) -> None:
    """HTMX no muestra nada si una petición falla; `app.js` usa este lugar."""
    page = client.get("/entrar/").content.decode()
    box = re.search(r'<p class="aviso-falla" id="aviso-falla" role="alert"[^>]*></p>', page)
    assert box
    assert all(f"data-{why}=" in box[0] for why in ("red", "caida", "error"))
