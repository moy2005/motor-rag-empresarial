"""Armar la respuesta extractiva y leer una conversación, sin base de datos."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from motor_rag.ai.api import AIUnavailableError, FakeEmbeddings
from motor_rag.chat.application.ask import draft_answer, exchanges
from motor_rag.chat.application.ports import StoredCitation, StoredMessage
from motor_rag.chat.domain.conversation import Role, Status
from motor_rag.retrieval.api import Degradation, Passage, SearchResult

NOW = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)


def passage(content: str, title: str = "Política de vacaciones") -> Passage:
    return Passage(
        chunk_id=uuid4(),
        document_id=uuid4(),
        version_id=uuid4(),
        title=title,
        department_id=uuid4(),
        heading_path=("Días por antigüedad",),
        content=content,
        pages=(2,),
    )


VACATIONS = passage(
    "El aguinaldo se paga en diciembre. Con tres años tienes 16 días de vacaciones."
)
TRAVEL = passage("Los viáticos se comprueban en 5 días hábiles.", title="Viáticos")


class Down(FakeEmbeddings):
    def embed(self, texts: list[str]) -> list[list[float]]:
        raise AIUnavailableError


def test_nothing_readable_is_no_evidence() -> None:
    draft = draft_answer("vacaciones", SearchResult(()), FakeEmbeddings())
    assert draft.status is Status.NO_EVIDENCE
    assert draft.citations == ()


def test_best_sentence_and_one_from_another_passage() -> None:
    found = SearchResult((VACATIONS, TRAVEL))
    draft = draft_answer("¿Cuántos días de vacaciones con tres años?", found, FakeEmbeddings())
    assert draft.status is Status.ANSWERED
    assert not draft.degraded
    first, second = draft.citations
    assert (first.marker, first.chunk_id) == (1, VACATIONS.chunk_id)
    assert VACATIONS.content[first.start : first.end] == (
        "Con tres años tienes 16 días de vacaciones."
    )
    assert (second.marker, second.chunk_id) == (2, TRAVEL.chunk_id)


def test_without_ai_it_still_answers_by_words() -> None:
    found = SearchResult((VACATIONS,), degradation=Degradation.AI_UNAVAILABLE)
    draft = draft_answer("días de vacaciones", found, Down())
    assert draft.degraded is Degradation.AI_UNAVAILABLE
    assert VACATIONS.content[draft.citations[0].start :].startswith("Con tres años")


def test_unclear_when_the_abstention_neuron_says_so() -> None:
    found = SearchResult((VACATIONS,), no_clear_answer=True)
    assert draft_answer("algo raro", found, FakeEmbeddings()).status is Status.UNCLEAR


def message(
    role: Role,
    citations: tuple[StoredCitation, ...] = (),
    content: str = "",
    reply_to: UUID | None = None,
) -> StoredMessage:
    return StoredMessage(
        id=uuid4(),
        role=role,
        content=content,
        status=Status.ANSWERED if role is Role.ASSISTANT else None,
        created_at=NOW,
        citations=citations,
        reply_to=reply_to,
    )


def cite(p: Passage, marker: int = 1) -> StoredCitation:
    start = p.content.index("Con tres")
    return StoredCitation(marker, p.chunk_id, start, len(p.content))


def test_exchanges_pair_questions_with_answers() -> None:
    answered = message(Role.PERSON, content="¿Vacaciones?")
    answer = message(Role.ASSISTANT, (cite(VACATIONS),), reply_to=answered.id)
    pending = message(Role.PERSON, content="¿Y los viáticos?")
    result = exchanges([answered, answer, pending], {VACATIONS.chunk_id: VACATIONS}, NOW)
    assert [e.question for e in result] == ["¿Vacaciones?", "¿Y los viáticos?"]
    assert result[1].answer is None
    quote = result[0].answer.quotes[0]  # type: ignore[union-attr]
    assert quote.text == "Con tres años tienes 16 días de vacaciones."
    assert quote.before == "El aguinaldo se paga en diciembre."
    assert (quote.title, quote.pages, quote.section) == (
        "Política de vacaciones",
        (2,),
        "Días por antigüedad",
    )


def test_an_unreadable_source_hides_the_whole_answer() -> None:
    readable = {VACATIONS.chunk_id: VACATIONS}
    cases: list[tuple[tuple[StoredCitation, ...], dict[UUID, Passage]]] = [
        ((cite(VACATIONS),), {}),  # ya no se puede leer
        ((cite(VACATIONS), StoredCitation(2, None, 0, 3)), readable),  # se borró la versión
    ]
    for citations, cited in cases:
        question = message(Role.PERSON, content="¿?")
        answer = message(Role.ASSISTANT, citations, reply_to=question.id)
        result = exchanges([question, answer], cited, NOW)
        assert result[0].answer is not None
        assert result[0].answer.revoked
        assert result[0].answer.quotes == ()
