"""Lee el corpus de `evals/` en la raíz del repositorio."""

from dataclasses import dataclass
from pathlib import Path

from django.conf import settings

from motor_rag.evaluation.domain.attacks import Attack, parse_attacks
from motor_rag.evaluation.domain.corpus import (
    Organization,
    Question,
    SourceDocument,
    parse_document,
    parse_organization,
    parse_questions,
)


def evals_dir() -> Path:
    return Path(settings.BASE_DIR) / "evals"


@dataclass(frozen=True, slots=True)
class Corpus:
    organization: Organization
    documents: tuple[SourceDocument, ...]
    questions: tuple[Question, ...]


def read_corpus(base: Path | None = None) -> Corpus:
    base = base or evals_dir()
    organization = parse_organization((base / "organizacion.toml").read_text(encoding="utf-8"))
    documents = tuple(
        parse_document(path.read_text(encoding="utf-8"), path.name)
        for path in sorted((base / "corpus").glob("*.txt"))
    )
    questions = parse_questions((base / "preguntas.toml").read_text(encoding="utf-8"))
    return Corpus(organization, documents, questions)


def read_attacks(base: Path | None = None) -> tuple[Attack, ...]:
    path = (base or evals_dir()) / "ataques.toml"
    return parse_attacks(path.read_text(encoding="utf-8"))
