import pytest
from django.test import Client
from pytest_django.fixtures import Settings


def test_live_does_not_touch_dependencies(client: Client) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response["X-Request-ID"]


def test_live_says_which_version_answers(client: Client, settings: Settings) -> None:
    settings.VERSION = "abc123"
    assert client.get("/health/live").json() == {"status": "ok", "version": "abc123"}


@pytest.mark.django_db
def test_ready_checks_database(client: Client) -> None:
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"]["database"].startswith("ok")


def test_request_id_is_propagated(client: Client) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "abc-123-def-456"})
    assert response["X-Request-ID"] == "abc-123-def-456"


def test_invalid_request_id_is_replaced(client: Client) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": "<script>"})
    assert response["X-Request-ID"] != "<script>"


def test_api_requires_authentication(client: Client) -> None:
    response = client.get("/api/v1/schema/")
    assert response.status_code == 403
    assert response["Content-Type"] == "application/problem+json"
