"""Carga la organización ficticia y sus documentos, como si la gente los subiera a mano."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

from motor_rag.evaluation.application.ports import CorpusTarget
from motor_rag.evaluation.domain.corpus import CorpusError, Organization, SourceDocument, check
from motor_rag.shared.domain.errors import DomainError

SLUG_PREFIX = "eval-"


class CorpusAlreadyLoadedError(DomainError):
    code = "corpus_already_loaded"
    title = "El corpus de evaluación ya está cargado en esta base."
    status = 409


@dataclass(frozen=True, slots=True)
class LoadReport:
    departments: int
    people: int
    documents: dict[str, UUID]  # código del corpus -> documento en la base
    shares: int


def load_corpus(
    organization: Organization,
    documents: Sequence[SourceDocument],
    *,
    target: CorpusTarget,
    render: Callable[[SourceDocument], bytes],
) -> LoadReport:
    """Todo o nada: quien la llame debe abrir una transacción.

    Si los departamentos de evaluación ya existen, no toca nada: cargar dos veces
    duplicaría los documentos y cambiaría las métricas.
    """
    problems = check(organization, documents, ())
    if problems:
        raise CorpusError("; ".join(problems))
    departments: dict[str, UUID] = {}
    for department in organization.departments:
        department_id, created = target.department(
            department.name, f"{SLUG_PREFIX}{department.key}"
        )
        if not created:
            raise CorpusAlreadyLoadedError
        departments[department.key] = department_id
    people: dict[str, UUID] = {}
    for person in organization.people:
        people[person.key] = user_id = target.person(person.email, person.name)
        for department_key, role in person.roles:
            target.role(user_id, departments[department_key], role)
    loaded: dict[str, UUID] = {}
    shares = 0
    for document in documents:
        uploader = people[document.uploader]
        loaded[document.code] = target.upload(
            uploader, departments[document.department], document, render(document)
        )
        for key in document.shared_with:
            member = organization.person(key)
            if member is not None:
                target.share(uploader, loaded[document.code], member.email)
                shares += 1
    return LoadReport(len(departments), len(people), loaded, shares)
