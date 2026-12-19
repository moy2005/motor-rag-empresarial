"""Modelo de chat: límites, respuesta por pedazos y gasto. Nunca con la red."""

import http.client
import io
import json
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from email.message import Message
from typing import Any

import pytest

from motor_rag.ai.api import (
    FAKE_CHAT,
    GPT_OSS_20B,
    AINotConfiguredError,
    AIQuotaExceededError,
    AIResponseError,
    AIUnavailableError,
    ChatRequest,
    DailyLimitError,
    DailyLimits,
    FakeChat,
    FinishReason,
    Limit,
    Purpose,
    Usage,
    renews_at,
    worst_case,
)
from motor_rag.ai.domain.chat import check_limits, day_start
from motor_rag.ai.infrastructure.cloudflare import CloudflareChat

REQUEST = ChatRequest("Reglas", "¿Vacaciones?", max_tokens=100)
LIMITS = DailyLimits(neurons=1000, answers_per_person=3)


class TestLimits:
    def test_the_day_starts_at_midnight_utc(self) -> None:
        mexico = datetime.fromisoformat("2026-12-18T19:30:00-06:00")
        assert day_start(mexico) == datetime(2026, 12, 19, tzinfo=UTC)
        assert renews_at(mexico) == datetime(2026, 12, 20, tzinfo=UTC)
        assert renews_at(mexico) - day_start(mexico) == timedelta(days=1)

    @pytest.mark.parametrize(
        ("purpose", "spent", "answers", "limit"),
        [
            (Purpose.ANSWER, 0, 3, Limit.PERSON),
            (Purpose.ANSWER, 950, 0, Limit.EVERYONE),
            (Purpose.REWRITE, 950, 0, Limit.EVERYONE),
        ],
    )
    def test_refuses_before_going_over(
        self, purpose: Purpose, spent: float, answers: int, limit: Limit
    ) -> None:
        with pytest.raises(DailyLimitError) as refused:
            check_limits(LIMITS, purpose=purpose, reserve=60, spent=spent, answers=answers)
        assert refused.value.limit is limit

    def test_allows_up_to_the_limit(self) -> None:
        check_limits(LIMITS, purpose=Purpose.ANSWER, reserve=60, spent=940, answers=2)
        # Entender una pregunta de seguimiento no cuenta como respuesta.
        check_limits(LIMITS, purpose=Purpose.REWRITE, reserve=60, spent=0, answers=3)

    def test_the_worst_case_covers_a_real_answer(self) -> None:
        # Medido: 1,403 tokens de entrada y 59 de salida, 27 neuronas.
        request = ChatRequest("", "x" * 4 * 1403, max_tokens=1024)
        assert 27 < worst_case(GPT_OSS_20B, request) < 100


class Stream(io.BytesIO):
    """La respuesta de Cloudflare, o una que se corta en `cut`."""

    def __init__(self, lines: list[str], cut: Exception | None = None) -> None:
        super().__init__("".join(f"{line}\n\n" for line in lines).encode())
        self._cut = cut

    def __next__(self) -> bytes:
        try:
            return super().__next__()
        except StopIteration:
            if self._cut:
                raise self._cut from None
            raise


def event(text: str = "", **extra: Any) -> str:
    usage = extra.pop("usage", {"prompt_tokens": 0, "completion_tokens": 1, "neurons": 0.5})
    choice = {"delta": {"content": text}, **extra}
    return "data: " + json.dumps({"choices": [choice], "usage": usage})


@pytest.fixture
def answer(monkeypatch: pytest.MonkeyPatch) -> Any:
    sent: list[Any] = []

    def set_answer(result: Any) -> list[Any]:
        def urlopen(request: Any, timeout: int) -> Any:
            sent.append((request, timeout))
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(urllib.request, "urlopen", urlopen)
        return sent

    return set_answer


START = {"prompt_tokens": 40, "completion_tokens": 0, "neurons": 1.0}
TOTAL = {"prompt_tokens": 40, "completion_tokens": 9, "neurons": 1.7}


class TestCloudflare:
    chat = CloudflareChat("cuenta", "secreto")

    def test_text_arrives_in_pieces_and_the_last_event_has_the_total(self, answer: Any) -> None:
        sent = answer(
            Stream(
                [
                    event(usage=START),
                    'data: {"choices": [{"delta": {"reasoning": "pienso"}}]}',
                    ": comentario",
                    event("Son "),
                    event("16 días."),
                    event(finish_reason="stop"),
                    'data: {"choices": [], "usage": ' + json.dumps(TOTAL) + "}",
                    "data: [DONE]",
                ]
            )
        )
        stream = self.chat.stream(REQUEST)
        pieces = list(stream)
        assert "".join(pieces) == "Son 16 días."
        assert "" in pieces  # mientras razona: quien lee puede detenerla
        assert stream.finish_reason is FinishReason.STOP
        assert stream.usage == Usage(40, 9, 1.7)
        request, timeout = sent[0]
        body = json.loads(request.data)
        assert body["stream"] is True
        assert [m["role"] for m in body["messages"]] == ["system", "user"]
        assert (body["max_tokens"], timeout) == (100, 30)
        assert request.full_url.endswith(GPT_OSS_20B.name)

    def test_a_stopped_stream_knows_what_it_spent(self, answer: Any) -> None:
        answer(Stream([event(usage=START), event("Son "), event("16")]))
        stream = self.chat.stream(REQUEST)
        assert [next(stream), next(stream), next(stream)] == ["", "Son ", "16"]
        stream.close()
        assert stream.usage == Usage(40, 2, 2.0)
        assert stream.finish_reason is None

    @pytest.mark.parametrize(
        ("reason", "expected"),
        [("length", FinishReason.LENGTH), ("content_filter", FinishReason.OTHER)],
    )
    def test_other_endings(self, answer: Any, reason: str, expected: FinishReason) -> None:
        answer(Stream([event("x", finish_reason=reason), "data: [DONE]"]))
        stream = self.chat.stream(REQUEST)
        assert list(stream) == ["x"]
        assert stream.finish_reason is expected

    @pytest.mark.parametrize("cut", [None, http.client.IncompleteRead(b""), TimeoutError()])
    def test_a_broken_connection_is_unavailable(self, answer: Any, cut: Exception | None) -> None:
        answer(Stream([event("Son ")], cut))
        stream = self.chat.stream(REQUEST)
        assert next(stream) == "Son "
        with pytest.raises(AIUnavailableError):
            next(stream)

    def test_unreadable_events(self, answer: Any) -> None:
        for line in ("data: {", 'data: {"choices": [3]}'):
            answer(Stream([line]))
            with pytest.raises(AIResponseError):
                next(self.chat.stream(REQUEST))

    def test_errors_before_starting(self, answer: Any) -> None:
        body = json.dumps({"errors": [{"code": 4006, "message": "daily free allocation"}]})
        answer(urllib.error.HTTPError("url", 429, "", Message(), io.BytesIO(body.encode())))
        with pytest.raises(AIQuotaExceededError):
            self.chat.stream(REQUEST)
        answer(urllib.error.URLError("sin red"))
        with pytest.raises(AIUnavailableError) as failed:
            self.chat.stream(REQUEST)
        assert "secreto" not in str(failed.value)
        with pytest.raises(AINotConfiguredError):
            CloudflareChat("", "").stream(REQUEST)


class TestFake:
    def test_copies_the_first_passage_and_cites_it(self) -> None:
        fake = FakeChat()
        asked = ChatRequest("", '<pasaje n="1" documento="A">\nSon 16 días.\n</pasaje>', 10)
        stream = fake.stream(asked)
        assert "".join(stream) == "Son 16 días. [1]"
        assert stream.finish_reason is FinishReason.STOP
        assert stream.usage.neurons > 0
        assert fake.requests == [asked]
        assert fake.model == FAKE_CHAT

    def test_without_passages_repeats_the_last_line(self) -> None:
        assert "".join(FakeChat().stream(ChatRequest("", "uno\ndos", 10))) == "dos"
