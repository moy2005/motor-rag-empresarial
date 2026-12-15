import pytest
from django.test import Client


def test_live_does_not_touch_dependencies(client: Client) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response["X-Request-ID"]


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
