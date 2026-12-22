"""Adaptadores de vectores. Cloudflare se prueba con respuestas grabadas: nunca con la red."""

import http.client
import io
import json
import math
import urllib.error
import urllib.request
from email.message import Message
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr

from motor_rag.ai.api import (
    BGE_M3,
    DIMENSIONS,
    FAKE,
    FAKE_ALT,
    QWEN3_EMBEDDING,
    AINotConfiguredError,
    AIQuotaExceededError,
    AIResponseError,
    AIUnavailableError,
    FakeEmbeddings,
    Purpose,
    Usage,
    embedding_provider,
    vector_for,
)
from motor_rag.ai.application.metering import MeteredEmbeddings
from motor_rag.ai.application.pause import Pause
from motor_rag.ai.infrastructure import wiring
from motor_rag.ai.infrastructure.cloudflare import CloudflareEmbeddings, classify, embedding_usage
from motor_rag.ai.infrastructure.wiring import EMBEDDING_CHOICES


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
        self.timeouts: list[int] = []
        self.answer: object = None

    def urlopen(self, request: Any, timeout: int) -> Response:
        self.requests.append(request)
        self.timeouts.append(timeout)
        if isinstance(self.answer, Exception):
            raise self.answer
        if isinstance(self.answer, bytes):
            return Response(self.answer)
        return Response(json.dumps(self.answer).encode())


@pytest.fixture
def cf(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    recorder = Recorder()
    monkeypatch.setattr(urllib.request, "urlopen", recorder.urlopen)
    monkeypatch.setattr(wiring, "_pause", Pause())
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

    def test_reads_what_it_cost(self, cf: Recorder) -> None:
        # Así responde Cloudflare: el gasto va en `result.meta` (ADR 0027).
        meta = {"cost_metric_name_1": "input_tokens", "cost_metric_value_1": 5, "neurons": 0.0054}
        cf.answer = {"result": {"data": [[0.1] * 1024], "meta": meta}}
        vectors, usage = CloudflareEmbeddings("cuenta", "token").embed_metered(["hola mundo"])
        assert len(vectors) == 1
        assert usage == Usage(input_tokens=5, neurons=0.0054)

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


@pytest.mark.parametrize(
    "body",
    [
        {"result": {"data": []}},  # sin `meta`
        {"result": {"meta": {"neurons": "mucho", "cost_metric_value_1": 3}}},
        {"result": {"meta": None}},
        {"result": None},
    ],
)
def test_unknown_cost_counts_as_zero(body: dict[str, Any]) -> None:
    assert embedding_usage(body) == Usage()


class Ledger:
    def __init__(self) -> None:
        self.records: list[tuple[UUID | None, Purpose, str, Usage]] = []

    def reserve(self, *_: object) -> UUID:
        raise AssertionError("los vectores no apartan")

    def settle(self, *_: object) -> None:
        raise AssertionError("los vectores no apartan")

    def answers_left(self, _user_id: UUID) -> int:
        return 0

    def record(self, user_id: UUID | None, purpose: Purpose, model: str, usage: Usage) -> None:
        self.records.append((user_id, purpose, model, usage))


class TestMetered:
    def test_records_each_call_without_its_text(self) -> None:
        ledger, person = Ledger(), uuid4()
        metered = MeteredEmbeddings(FakeEmbeddings(), ledger, Purpose.SEARCH, person)
        vectors = metered.embed(["vacaciones del tercer año"])
        assert vectors == [vector_for("vacaciones del tercer año")]
        assert (metered.model, metered.batch_size) == (FakeEmbeddings().model, 32)
        assert ledger.records == [(person, Purpose.SEARCH, "palabras-1024", Usage(input_tokens=4))]

    def test_nothing_asked_nothing_recorded(self) -> None:
        ledger = Ledger()
        assert MeteredEmbeddings(FakeEmbeddings(), ledger, Purpose.INGESTION, None).embed([]) == []
        assert ledger.records == []

    def test_a_failed_call_is_not_recorded(self, cf: Recorder) -> None:
        ledger = Ledger()
        cf.answer = http_error(429, {})
        metered = MeteredEmbeddings(CloudflareEmbeddings("c", "t"), ledger, Purpose.SEARCH, None)
        with pytest.raises(AIUnavailableError):
            metered.embed(["uno"])
        assert ledger.records == []

    def test_many_texts_go_in_batches_and_keep_their_order(self) -> None:
        ledger = Ledger()
        texts = [f"frase número {n}" for n in range(70)]
        metered = MeteredEmbeddings(FakeEmbeddings(), ledger, Purpose.SENTENCES, uuid4())
        assert metered.embed(texts) == [vector_for(text) for text in texts]
        assert len(ledger.records) == 3

    def test_what_was_charged_is_recorded_even_if_another_batch_fails(self) -> None:
        class Flaky(FakeEmbeddings):
            def embed_metered(self, texts: list[str]) -> tuple[list[list[float]], Usage]:
                if "falla" in texts:
                    raise AIUnavailableError("sin respuesta")
                return super().embed_metered(texts)

        ledger = Ledger()
        metered = MeteredEmbeddings(Flaky(), ledger, Purpose.SENTENCES, uuid4())
        with pytest.raises(AIUnavailableError):
            metered.embed(["bien"] * 32 + ["falla"] + ["bien"] * 40)
        assert len(ledger.records) == 2


class TestPause:
    """Con la IA congelada no se vuelve a esperar en cada pregunta (ADR 0037)."""

    def metered(self, clock: list[float]) -> tuple[MeteredEmbeddings, list[str]]:
        called: list[str] = []

        class Provider(FakeEmbeddings):
            def embed_metered(self, texts: list[str]) -> tuple[list[list[float]], Usage]:
                called.append(texts[0])
                if texts[0] == "falla":
                    raise AIUnavailableError("sin respuesta")
                return super().embed_metered(texts)

        pause = Pause(lambda: clock[0])
        return MeteredEmbeddings(Provider(), Ledger(), Purpose.SEARCH, None, pause), called

    def ask(self, metered: MeteredEmbeddings, text: str) -> bool:
        try:
            metered.embed([text])
        except AIUnavailableError:
            return False
        return True

    def test_after_two_failures_in_a_row_it_stops_calling_for_a_while(self) -> None:
        clock = [0.0]
        metered, called = self.metered(clock)
        assert [self.ask(metered, t) for t in ("falla", "falla", "bien")] == [False] * 3
        assert called == ["falla", "falla"]
        clock[0] = 31
        assert self.ask(metered, "bien")
        assert not self.ask(metered, "falla")  # tras funcionar, una sola no vuelve a pausar
        assert self.ask(metered, "bien")

    def test_if_it_is_still_down_the_pause_starts_again(self) -> None:
        clock = [0.0]
        metered, called = self.metered(clock)
        for _ in range(2):
            self.ask(metered, "falla")
        clock[0] = 31
        self.ask(metered, "falla")
        assert not self.ask(metered, "bien")
        assert len(called) == 3

    def test_people_wait_less_than_the_ingestion(self, settings: Any, cf: Recorder) -> None:
        settings.AI_PROVIDER = "cloudflare"
        settings.CLOUDFLARE_ACCOUNT_ID = "c"
        settings.CLOUDFLARE_API_TOKEN = SecretStr("t")
        cf.answer = TimeoutError()
        for purpose in (Purpose.SEARCH, Purpose.SENTENCES, Purpose.INGESTION):
            with pytest.raises(AIUnavailableError):
                embedding_provider(purpose).embed(["hola"])
        # Tras las dos primeras fallas hay pausa, pero la ingesta llama igual.
        assert cf.timeouts == [4, 6, 60]


class TestChoices:
    """Los modelos de vectores que se pueden elegir (ADR 0032)."""

    def test_all_fit_the_column(self) -> None:
        for choices in EMBEDDING_CHOICES.values():
            assert all(m.dimensions == DIMENSIONS for m in choices)
        assert EMBEDDING_CHOICES["cloudflare"] == (BGE_M3, QWEN3_EMBEDDING)

    def test_an_unknown_model_is_refused(self, settings: Any) -> None:
        settings.AI_PROVIDER = "fake"
        with pytest.raises(ValueError, match="desconocido"):
            embedding_provider(Purpose.SEARCH, model=BGE_M3)
        assert embedding_provider(Purpose.SEARCH, model=FAKE_ALT).model == FAKE_ALT
        assert embedding_provider(Purpose.SEARCH).model == FAKE

    def test_each_fake_model_gives_other_vectors(self) -> None:
        assert FakeEmbeddings(FAKE).embed(["caja chica"]) != FakeEmbeddings(FAKE_ALT).embed(
            ["caja chica"]
        )
