"""El comando `evaluar` sobre el corpus cargado, con la IA simulada."""

import json
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus

pytestmark = pytest.mark.django_db


def test_evaluates_every_question_without_leaks(
    loaded_corpus: tuple[Corpus, LoadReport], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus, _ = loaded_corpus
    output = tmp_path / "resultado.json"
    call_command("evaluar", salida=output)
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["modelo"] == "fake/palabras-1024"
    assert data["resumen"]["preguntas"] == len(corpus.questions) == 100
    assert data["resumen"]["fugas"] == 0
    assert data["sin_ia"] == 0
    codes = {document.code for document in corpus.documents}
    found = {hit["documento"] for item in data["detalle"] for hit in item["resultados"]}
    assert found <= codes  # cada resultado se reconoció como documento del corpus
    assert all(item["senales"]["semantic"] for item in data["detalle"])
    printed = capsys.readouterr()
    assert "Recall" in printed.out
    assert "IA simulada" in printed.err


def test_only_some_questions(loaded_corpus: tuple[Corpus, LoadReport], tmp_path: Path) -> None:
    output = tmp_path / "dos.json"
    call_command("evaluar", "--solo", "P001", "P016", salida=output)
    data = json.loads(output.read_text(encoding="utf-8"))
    assert [item["id"] for item in data["detalle"]] == ["P001", "P016"]
    with pytest.raises(CommandError, match="No existen: P999"):
        call_command("evaluar", "--solo", "P999", salida=output)


def test_refuses_outside_development(settings: Settings) -> None:
    settings.EVALUATION_CORPUS_ALLOWED = False
    with pytest.raises(CommandError, match="Solo en desarrollo"):
        call_command("evaluar")
