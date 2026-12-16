"""El cargador crea todo en orden y se niega a cargar dos veces."""

from pathlib import Path
from uuid import UUID, uuid4

import pytest

from motor_rag.evaluation.application.load import CorpusAlreadyLoadedError, load_corpus
from motor_rag.evaluation.domain.corpus import SourceDocument
from motor_rag.evaluation.infrastructure.files import read_corpus

EVALS = Path(__file__).resolve().parents[3] / "evals"


class FakeTarget:
    def __init__(self, existing: frozenset[str] = frozenset()) -> None:
        self.existing = existing
        self.slugs: list[str] = []
        self.roles: list[tuple[UUID, UUID, str]] = []
        self.emails: dict[UUID, str] = {}
        self.uploads: list[tuple[UUID, str]] = []
        self.shares: list[tuple[UUID, str]] = []

    def department(self, name: str, slug: str) -> tuple[UUID, bool]:
        self.slugs.append(slug)
        return uuid4(), slug not in self.existing

    def person(self, email: str, name: str) -> UUID:
        user_id = uuid4()
        self.emails[user_id] = email
        return user_id

    def role(self, user_id: UUID, department_id: UUID, role: str) -> None:
        self.roles.append((user_id, department_id, role))

    def upload(
        self, user_id: UUID, department_id: UUID, document: SourceDocument, data: bytes
    ) -> UUID:
        self.uploads.append((user_id, document.code))
        return uuid4()

    def share(self, user_id: UUID, document_id: UUID, email: str) -> None:
        self.shares.append((user_id, email))


def test_loads_everything_with_the_uploader_of_each_document() -> None:
    corpus = read_corpus(EVALS)
    target = FakeTarget()
    report = load_corpus(
        corpus.organization, corpus.documents, target=target, render=lambda _: b"%PDF"
    )
    assert report.departments == 6
    assert report.people == len(corpus.organization.people)
    assert len(report.documents) == 40
    assert all(slug.startswith("eval-") for slug in target.slugs)
    rosa = next(p for p in corpus.organization.people if p.key == "rosa")
    by_email = {email: user_id for user_id, email in target.emails.items()}
    assert (by_email[rosa.email], "TAB-RH-006") in target.uploads
    assert (by_email[rosa.email], "diana@evaluacion.test") in target.shares
    assert report.shares == len(target.shares) == 5


def test_refuses_a_second_load() -> None:
    corpus = read_corpus(EVALS)
    target = FakeTarget(existing=frozenset({"eval-rh"}))
    with pytest.raises(CorpusAlreadyLoadedError):
        load_corpus(corpus.organization, corpus.documents, target=target, render=lambda _: b"")
    assert target.uploads == []
