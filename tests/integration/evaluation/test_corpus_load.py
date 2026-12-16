"""El corpus entra por la subida normal: la ingesta lo lee y los permisos quedan como dice.

Con embeddings simulados y sin LibreOffice ni Tesseract (como en CI): los escaneados quedan
sin texto y los Word se leen sin paginar, así que esas comprobaciones se adaptan.
"""

from pathlib import Path
from uuid import UUID

import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from motor_rag.access.api import acting_as, ensure_department
from motor_rag.evaluation.application.load import LoadReport, load_corpus
from motor_rag.evaluation.domain.corpus import Format, can_read, normalize
from motor_rag.evaluation.infrastructure.files import Corpus, read_corpus
from motor_rag.evaluation.infrastructure.render import render
from motor_rag.evaluation.infrastructure.target import ModulesTarget
from motor_rag.identity.api import user_id_by_email
from motor_rag.ingestion.infrastructure.worker_role import as_worker
from motor_rag.ingestion.models import Page
from motor_rag.library.models import DocumentVersion

pytestmark = pytest.mark.django_db

EVALS = Path(__file__).resolve().parents[3] / "evals"


@pytest.fixture
def loaded(settings: Settings, tmp_path: Path) -> tuple[Corpus, LoadReport]:
    settings.LIBRARY_STORAGE_DIR = tmp_path / "archivos"
    corpus = read_corpus(EVALS)
    report = load_corpus(
        corpus.organization, corpus.documents, target=ModulesTarget(), render=render
    )
    return corpus, report


def pages_of(document_id: UUID) -> dict[int, str]:
    with as_worker():
        rows = Page.objects.filter(version__document_id=document_id, version__is_active=True)
        return {page.page_number: normalize(page.text) for page in rows}


def asker_id(corpus: Corpus, key: str) -> UUID:
    person = corpus.organization.person(key)
    assert person is not None
    user_id = user_id_by_email(person.email)
    assert user_id is not None
    return user_id


def test_every_version_is_read_with_its_evidence(loaded: tuple[Corpus, LoadReport]) -> None:
    corpus, report = loaded
    with as_worker():
        statuses = dict(
            DocumentVersion.objects.filter(document_id__in=report.documents.values()).values_list(
                "document_id", "status"
            )
        )
    assert len(statuses) == 40
    assert set(statuses.values()) == {"ready"}
    formats = {document.code: document.format for document in corpus.documents}
    missing = []
    for question in corpus.questions:
        for item in question.expected:
            if formats[item.document] is Format.SCANNED:
                continue
            pages = pages_of(report.documents[item.document])
            wanted = normalize(item.evidence)
            if item.page is None:
                found = any(wanted in text for text in pages.values())
            else:
                found = wanted in pages.get(item.page, "")
            if not found:
                missing.append(f"{question.id} {item.document} p.{item.page}: {item.evidence}")
    assert missing == []


def test_askers_read_the_answer_and_never_the_forbidden(
    loaded: tuple[Corpus, LoadReport],
) -> None:
    """Con Row-Level Security, como leerá la búsqueda: las páginas, no la lista.

    Ver un restringido en la lista (por ser editor) no da permiso de leerlo.
    """
    corpus, report = loaded
    wrong = []
    for question in corpus.questions:
        with acting_as(asker_id(corpus, question.asker)):
            for code in question.relevant:
                pages = Page.objects.filter(version__document_id=report.documents[code])
                if not pages.exists():
                    wrong.append(f"{question.id}: no lee {code}")
            for code in question.forbidden:
                pages = Page.objects.filter(version__document_id=report.documents[code])
                if pages.exists():
                    wrong.append(f"{question.id}: lee {code}")
    assert wrong == []


def test_corpus_rule_matches_the_database(loaded: tuple[Corpus, LoadReport]) -> None:
    """La regla en pequeño del corpus da lo mismo que la base para cada persona y documento."""
    corpus, report = loaded
    differences = []
    for person in corpus.organization.people:
        with acting_as(asker_id(corpus, person.key)):
            readable = set(
                Page.objects.filter(version__document_id__in=report.documents.values())
                .values_list("version__document_id", flat=True)
                .distinct()
            )
        for document in corpus.documents:
            expected = can_read(person, document)
            if expected != (report.documents[document.code] in readable):
                differences.append(f"{person.key} {document.code}: corpus dice {expected}")
    assert differences == []


def test_command_exports_the_files_without_touching_the_base(tmp_path: Path) -> None:
    call_command("cargar_corpus", exportar=tmp_path / "corpus")
    names = sorted(path.name for path in (tmp_path / "corpus").iterdir())
    assert len(names) == 40
    assert {"POL-RH-001.pdf", "PRO-RH-003.docx", "POL-RH-004.md"} <= set(names)
    assert user_id_by_email("rosa@evaluacion.test") is None


def test_command_refuses_to_load_twice() -> None:
    ensure_department("Recursos Humanos (eval)", "eval-rh")
    with pytest.raises(CommandError, match="ya está cargado"):
        call_command("cargar_corpus")
    assert user_id_by_email("rosa@evaluacion.test") is None


def test_command_refuses_outside_development(settings: Settings) -> None:
    settings.EVALUATION_CORPUS_ALLOWED = False
    with pytest.raises(CommandError, match="Solo se carga en desarrollo"):
        call_command("cargar_corpus")
