"""Adaptadores de vectores. Cloudflare se prueba con respuestas grabadas: nunca con la red."""

import http.client
import io
import json
import math
import urllib.error
import urllib.request
from email.message import Message
from typing import Any

import pytest

from motor_rag.ai.api import (
    BGE_M3,
    DIMENSIONS,
    AINotConfiguredError,
    AIQuotaExceededError,
    AIResponseError,
    AIUnavailableError,
    FakeEmbeddings,
    vector_for,
)
from motor_rag.ai.infrastructure.cloudflare import CloudflareEmbeddings, classify


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


class TestFake:
    def test_is_deterministic_and_normalized(self) -> None:
        vector = vector_for("Los viáticos se comprueban")
        assert vector == vector_for("Los viáticos se comprueban")
        assert len(vector) == DIMENSIONS
        assert math.isclose(math.sqrt(sum(v * v for v in vector)), 1.0)

    def test_shared_words_are_closer(self) -> None:
        query = vector_for("comprobar viáticos")
        assert cosine(query, vector_for("los viáticos se comprueban en diez días")) > cosine(
            query, vector_for("la puerta se cierra a las ocho")
        )

    def test_text_without_words_still_gets_a_vector(self) -> None:
        assert any(vector_for("... ¡!"))

    def test_records_calls(self) -> None:
        fake = FakeEmbeddings()
        assert len(fake.embed(["a", "b"])) == 2
        assert fake.calls == [["a", "b"]]


class Response(io.BytesIO):
    def __enter__(self) -> "Response":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class Recorder:
    """Graba cada petición y responde con `answer`: un dict o una excepción."""

    def __init__(self) -> None:
        self.requests: list[Any] = []
        self.answer: object = None

    def urlopen(self, request: Any, timeout: int) -> Response:
        self.requests.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        if isinstance(self.answer, bytes):
            return Response(self.answer)
        return Response(json.dumps(self.answer).encode())


@pytest.fixture
def cf(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    recorder = Recorder()
    monkeypatch.setattr(urllib.request, "urlopen", recorder.urlopen)
    return recorder


def http_error(status: int, body: dict[str, Any]) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://api.cloudflare.com",
        status,
        "error",
        Message(),
        io.BytesIO(json.dumps(body).encode()),
    )


class TestCloudflare:
    def test_sends_texts_and_reads_vectors(self, cf: Recorder) -> None:
        cf.answer = {"result": {"shape": [2, 1024], "data": [[0.1] * 1024, [0.2] * 1024]}}
        vectors = CloudflareEmbeddings("cuenta", "token-secreto").embed(["uno", "dos"])
        assert [v[0] for v in vectors] == [0.1, 0.2]
        [request] = cf.requests
        assert request.full_url.endswith("/accounts/cuenta/ai/run/@cf/baai/bge-m3")
        assert json.loads(request.data) == {"text": ["uno", "dos"]}
        assert request.get_header("Authorization") == "Bearer token-secreto"

    def test_nothing_to_send(self, cf: Recorder) -> None:
        assert CloudflareEmbeddings("cuenta", "token").embed([]) == []
        assert cf.requests == []

    def test_without_credentials(self, cf: Recorder) -> None:
        with pytest.raises(AINotConfiguredError):
            CloudflareEmbeddings("", "").embed(["uno"])
        assert cf.requests == []

    @pytest.mark.parametrize(
        "result",
        [
            {"result": {"data": [[0.1] * 1024]}},  # un vector para dos textos
            {"result": {"data": [[0.1] * 10, [0.1] * 10]}},  # otras dimensiones
            {"result": {"data": [[float("nan")] * 1024, [0.1] * 1024]}},
            {"success": False},
        ],
    )
    def test_unusable_answer(self, cf: Recorder, result: dict[str, Any]) -> None:
        cf.answer = result
        with pytest.raises(AIResponseError):
            CloudflareEmbeddings("cuenta", "token").embed(["uno", "dos"])

    @pytest.mark.parametrize(
        "error",
        [
            urllib.error.URLError("sin red"),
            TimeoutError(),
            http.client.IncompleteRead(b"{", 100),  # la conexión se cortó a la mitad
            http.client.RemoteDisconnected("cerrada"),
        ],
    )
    def test_network_errors_are_transient(self, cf: Recorder, error: Exception) -> None:
        cf.answer = error
        with pytest.raises(AIUnavailableError):
            CloudflareEmbeddings("cuenta", "token").embed(["uno"])

    def test_answer_that_is_not_json(self, cf: Recorder) -> None:
        cf.answer = b"<html>error</html>"
        with pytest.raises(AIResponseError):
            CloudflareEmbeddings("cuenta", "token").embed(["uno"])

    def test_errors_never_carry_the_token(self, cf: Recorder) -> None:
        cf.answer = http_error(401, {"errors": [{"code": 10000, "message": "token-secreto"}]})
        with pytest.raises(AINotConfiguredError) as error:
            CloudflareEmbeddings("cuenta", "token-secreto").embed(["uno"])
        assert "token-secreto" not in str(error.value)

    def test_model(self) -> None:
        assert (BGE_M3.provider, BGE_M3.name, BGE_M3.dimensions) == (
            "cloudflare",
            "@cf/baai/bge-m3",
            1024,
        )


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (
            429,
            {"errors": [{"code": 4006, "message": "daily free allocation"}]},
            AIQuotaExceededError,
        ),
        (429, {"errors": [{"code": 3040}]}, AIUnavailableError),
        (503, {}, AIUnavailableError),
        (401, {}, AINotConfiguredError),
        (403, {}, AINotConfiguredError),
        (400, {"errors": [{"code": 5006}]}, AIResponseError),
    ],
)
def test_classify(status: int, body: dict[str, Any], expected: type[Exception]) -> None:
    assert isinstance(classify(status, json.dumps(body).encode()), expected)


def test_classify_survives_a_non_json_body() -> None:
    assert isinstance(classify(502, b"<html>Bad gateway</html>"), AIUnavailableError)
