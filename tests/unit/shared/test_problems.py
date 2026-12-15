from rest_framework import exceptions
from rest_framework.test import APIRequestFactory

from motor_rag.shared.domain.errors import NotFoundError
from motor_rag.shared.interface.problems import CONTENT_TYPE, problem_exception_handler


def _context(path: str = "/api/v1/documentos/1") -> dict[str, object]:
    request = APIRequestFactory().get(path)
    request.request_id = "req-12345678"  # type: ignore[attr-defined]
    return {"request": request, "view": None}


def test_domain_error_becomes_problem_details() -> None:
    response = problem_exception_handler(NotFoundError(), _context())
    assert response.status_code == 404
    assert response.content_type == CONTENT_TYPE
    assert response.data["code"] == "not_found"
    assert response.data["type"] == "urn:motor-rag:error:not_found"
    assert response.data["request_id"] == "req-12345678"
    assert response.data["instance"] == "/api/v1/documentos/1"


def test_validation_error_keeps_field_details() -> None:
    error = exceptions.ValidationError({"title": ["Este campo es obligatorio."]})
    response = problem_exception_handler(error, _context())
    assert response.status_code == 400
    assert response.data["code"] == "validation_error"
    assert response.data["detail"] == {"title": ["Este campo es obligatorio."]}


def test_unexpected_error_hides_internal_message() -> None:
    response = problem_exception_handler(RuntimeError("password=abc"), _context())
    assert response.status_code == 500
    assert response.data["code"] == "internal_error"
    assert "password" not in str(response.data)
