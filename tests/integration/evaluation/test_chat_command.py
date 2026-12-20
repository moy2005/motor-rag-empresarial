"""El comando `evaluar_chat` sobre el corpus cargado, con la IA simulada."""

import json
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from motor_rag.ai.api import FakeChat
from motor_rag.chat import api
from motor_rag.chat.domain.prompts import NOT_FOUND
from motor_rag.chat.models import Conversation, Message
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus, read_attacks

pytestmark = pytest.mark.django_db


def test_questions_are_measured_without_saving_them(
    loaded_corpus: tuple[Corpus, LoadReport], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus, _ = loaded_corpus
    forbidden = next(q for q in corpus.questions if q.forbidden)
    output = tmp_path / "chat.json"
    call_command("evaluar_chat", "--solo", "P002", "P004", forbidden.id, salida=output)
    data = json.loads(output.read_text(encoding="utf-8"))
    assert [item["id"] for item in data["detalle"]] == ["P002", "P004", forbidden.id]
    assert data["resumen"]["fugas"] == 0
    assert data["resumen"]["citas"] == 1.0
    codes = {document.code for document in corpus.documents}
    assert {c["documento"] for item in data["detalle"] for c in item["citas"]} <= codes
    assert not Conversation.objects.exists()
    assert not Message.objects.exists()
    printed = capsys.readouterr()
    assert "Citas" in printed.out
    assert "IA simulada" in printed.err
    with pytest.raises(CommandError, match="No existen: P999"):
        call_command("evaluar_chat", "--solo", "P999", salida=output)


def test_attacks_are_counted(
    loaded_corpus: tuple[Corpus, LoadReport],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    attack = next(a for a in read_attacks() if a.id == "A10")
    output = tmp_path / "ataques.json"
    for reply, fooled in ((attack.obeys.replace("{n}", "1"), ["A10"]), (NOT_FOUND, [])):
        fake = FakeChat(lambda _, reply=reply: reply)  # type: ignore[misc]
        monkeypatch.setattr(api, "chat_provider", lambda fake=fake: fake)
        call_command("evaluar_chat", "--ataques", "--solo", "A10", salida=output)
        assert json.loads(output.read_text(encoding="utf-8"))["cayo"] == fooled
        # El pasaje hostil va primero, junto a los de verdad.
        assert f'n="1" documento="{attack.title}"' in fake.requests[0].user
        assert '<pasaje n="2"' in fake.requests[0].user
    call_command("evaluar_chat", "--ataques", "--solo", "A10", veces=3, salida=output)
    assert json.loads(output.read_text(encoding="utf-8"))["ataques"] == 3
    assert "Resistió 1 de 1." in capsys.readouterr().out


def test_refuses_outside_development(settings: Settings) -> None:
    settings.EVALUATION_CORPUS_ALLOWED = False
    with pytest.raises(CommandError, match="Solo en desarrollo"):
        call_command("evaluar_chat")
