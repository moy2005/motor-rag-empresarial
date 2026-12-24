"""El comando `cargar_corpus`, sin cargar el corpus completo."""

from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from motor_rag.access.api import ensure_department
from motor_rag.evaluation.infrastructure.files import read_corpus
from motor_rag.identity.api import user_id_by_email

pytestmark = pytest.mark.django_db
EVALS = Path(__file__).resolve().parents[3] / "evals"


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
    with pytest.raises(CommandError, match="solo en desarrollo"):
        call_command("cargar_corpus")


def test_the_demo_only_loads_where_it_is_on(settings: Settings) -> None:
    settings.EVALUATION_CORPUS_ALLOWED = False
    with pytest.raises(CommandError, match="DEMO_ENABLED"):
        call_command("cargar_corpus", demo=True)
    settings.DEMO_ENABLED = True
    ensure_department("Recursos Humanos", "eval-rh")
    with pytest.raises(CommandError, match="ya está cargado"):  # pasó el permiso
        call_command("cargar_corpus", demo=True)


def test_the_demo_departments_have_clean_names() -> None:
    organization = read_corpus(EVALS).organization
    demo = organization.for_demo()
    names = [department.name for department in demo.departments]
    assert "Recursos Humanos" in names
    assert not any("eval" in name for name in names)
    assert [d.key for d in demo.departments] == [d.key for d in organization.departments]
