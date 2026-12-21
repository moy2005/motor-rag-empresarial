"""Búsqueda híbrida sobre el corpus de evaluación, con la base real y embeddings simulados.

Lo principal: nadie encuentra un fragmento de un documento que no puede leer. Se prueba con
las 100 preguntas de referencia y las 12 personas, incluidas las de alcance más estrecho, y
cada barrera (el SQL y RLS) por separado.
"""

from typing import Any
from uuid import UUID

import pytest

from motor_rag.access.api import DocumentAccessPolicy, ReadFilter, acting_as, scope_for
from motor_rag.ai.api import AIQuotaExceededError, AIUnavailableError, FakeEmbeddings
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.domain.corpus import can_read
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.identity.api import user_id_by_email
from motor_rag.retrieval import api
from motor_rag.retrieval.api import Degradation, Source, search
from motor_rag.retrieval.infrastructure.queries import PostgresChunkIndex

pytestmark = pytest.mark.django_db


class Loaded:
    def __init__(self, corpus: Corpus, report: LoadReport) -> None:
        self.corpus = corpus
        self.ids = report.documents
        self.codes = {document_id: code for code, document_id in report.documents.items()}
        self.documents = {document.code: document for document in corpus.documents}

    def user(self, key: str) -> UUID:
        person = self.corpus.organization.person(key)
        assert person is not None
        user_id = user_id_by_email(person.email)
        assert user_id is not None
        return user_id

    def found(self, key: str, text: str, **options: Any) -> list[str]:
        result = search(self.user(key), text, **options)
        return [self.codes[passage.document_id] for passage in result.passages]

    def read_filter(self, key: str) -> ReadFilter:
        return DocumentAccessPolicy.read_filter(scope_for(self.user(key)))


@pytest.fixture
def loaded(loaded_corpus: tuple[Corpus, LoadReport]) -> Loaded:
    return Loaded(*loaded_corpus)


def test_nobody_finds_what_they_cannot_read(loaded: Loaded) -> None:
    """Cada pregunta, con 50 resultados, y una búsqueda amplia por persona."""
    leaks = []
    asks = [(q.asker, q.text, q.forbidden) for q in loaded.corpus.questions]
    broad = "política procedimiento contrato reporte informe presupuesto sueldo acta"
    asks += [(person.key, broad, ()) for person in loaded.corpus.organization.people]
    for key, text, forbidden in asks:
        person = loaded.corpus.organization.person(key)
        assert person is not None
        for code in loaded.found(key, text, limit=50):
            if code in forbidden or not can_read(person, loaded.documents[code]):
                leaks.append(f"{key} «{text}» -> {code}")
    assert leaks == []


def test_answers_codes_accents_and_filters(loaded: Loaded) -> None:
    # Sin acentos encuentra lo que tiene acentos.
    assert loaded.found("lucia", "politica de vacaciones")[0] == "POL-RH-001"
    # Códigos exactos, aunque el diccionario los parta.
    assert loaded.found("lucia", "¿Cuándo se usa el formato RH-11?")[0] == "PRO-RH-003"
    assert loaded.found("diana", "expediente JL-0915/2026")[0] == "LIT-LEG-005"
    assert loaded.found("tomas", "VPN error 809")[0] == "GUI-TI-006"
    result = search(loaded.user("lucia"), "formato RH11")
    ranked = result.passages[0].ranked
    assert ranked is not None
    assert ranked.rank_in(Source.CODE) == 1
    # La página sale de las coordenadas del PDF.
    [first, *_] = search(loaded.user("sofia"), "prima vacacional 35 por ciento").passages
    assert loaded.codes[first.document_id] == "POL-RH-001"
    assert first.pages == (1,)
    assert first.title == "Política de vacaciones"
    # La sección sale de los títulos del documento, completos.
    broad = search(loaded.user("ernesto"), "presupuesto política acta", limit=50).passages
    paths = [p.heading_path for p in broad]
    assert any(paths)
    assert all(len(heading) > 1 for path in paths for heading in path)
    # Solo de un departamento, si se pide.
    finance = {loaded.ids["POL-FIN-001"]}
    with acting_as(loaded.user("ernesto")):
        [department] = {loaded.documents[c].department for c in ("POL-FIN-001",)}
    fin_ids = frozenset(
        p.department_id
        for p in search(loaded.user("ernesto"), "viáticos").passages
        if p.document_id in finance
    )
    only = loaded.found("ernesto", "política", department_ids=fin_ids, limit=50)
    assert only
    assert {loaded.documents[code].department for code in only} == {department}
    # Diversidad: como mucho dos fragmentos seguidos del mismo documento al inicio.
    codes = loaded.found("sofia", "vacaciones días antigüedad prima", limit=6)
    assert max(codes.count(code) for code in set(codes)) <= 2


class Exhausted(FakeEmbeddings):
    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error = error

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise self.error


@pytest.mark.parametrize(
    ("error", "degradation"),
    [
        (AIQuotaExceededError(), Degradation.AI_QUOTA),
        (AIUnavailableError(), Degradation.AI_UNAVAILABLE),
    ],
)
def test_without_ai_the_lexical_search_still_works(
    loaded: Loaded, monkeypatch: pytest.MonkeyPatch, error: Exception, degradation: Degradation
) -> None:
    monkeypatch.setattr(api, "embedding_provider", lambda *_, **__: Exhausted(error))
    result = search(loaded.user("lucia"), "prima vacacional")
    assert result.degradation is degradation
    assert loaded.codes[result.passages[0].document_id] == "POL-RH-001"
    assert all(p.ranked and p.ranked.rank_in(Source.SEMANTIC) is None for p in result.passages)
    assert result.signals is not None
    assert not result.signals.semantic
    assert result.signals.semantic_top == 0


def test_signals_come_from_the_real_lists(loaded: Loaded) -> None:
    result = search(loaded.user("lucia"), "¿Cuándo se usa el formato RH-11?")
    signals = result.signals
    assert signals is not None
    assert signals.semantic
    assert 0 < signals.semantic_top <= 1
    assert signals.semantic_gap >= 0
    assert signals.lexical_top > 0
    assert signals.lexical_count > 0
    assert signals.code_count > 0
    assert signals.query_codes == 1
    # Sin códigos en la pregunta no hay lista de códigos.
    plain = search(loaded.user("lucia"), "politica de vacaciones").signals
    assert plain is not None
    assert (plain.code_count, plain.query_codes) == (0, 0)


def test_each_barrier_holds_alone(loaded: Loaded) -> None:
    """TAB-RH-006 es restringido y compartido con Diana; Lucía no lo puede leer."""
    index = PostgresChunkIndex()
    text = "sueldo máximo nivel N4 tabulador"
    tabulator = loaded.ids["TAB-RH-006"]

    def lexical(acting: str, scope: str) -> set[UUID]:
        with acting_as(loaded.user(acting)):
            found = index.lexical(loaded.read_filter(scope), text, limit=50, department_ids=None)
        return {candidate.document_id for candidate in found}

    assert tabulator in lexical("diana", "diana")  # control: sí existe y se encuentra
    assert tabulator not in lexical("diana", "lucia")  # el SQL lo filtra aunque RLS deje
    assert tabulator not in lexical("lucia", "diana")  # RLS lo filtra aunque el SQL deje


def test_inactive_or_empty_scope_finds_nothing(loaded: Loaded) -> None:
    from motor_rag.identity.models import User

    User.objects.filter(id=loaded.user("sofia")).update(is_active=False)
    assert search(loaded.user("sofia"), "vacaciones").passages == ()
