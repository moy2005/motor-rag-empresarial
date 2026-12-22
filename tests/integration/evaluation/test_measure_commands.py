"""Los comandos que miden tiempos. Aquí solo que funcionen y no dejen nada: los tiempos se miden
a mano, con la base de carga o con la IA de verdad (docs/operacion/carga.md)."""

import pypdfium2
import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from motor_rag.chat.models import Conversation
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.evaluation.management.commands.medir_ingesta import long_pdf

pytestmark = pytest.mark.django_db


def test_the_chat_is_measured_without_saving_anything(
    loaded_corpus: tuple[Corpus, LoadReport], capsys: pytest.CaptureFixture[str]
) -> None:
    call_command("medir_chat", preguntas=2)
    printed = capsys.readouterr().out
    assert "Primer texto escrito" in printed
    assert "cumple" in printed
    assert not Conversation.objects.exists()


@pytest.mark.parametrize("command", ["medir_busqueda", "medir_pantallas", "medir_ingesta"])
def test_the_rest_only_run_on_the_load_database(command: str) -> None:
    with pytest.raises(CommandError, match="Solo en la base de carga"):
        call_command(command)


def test_the_chat_is_not_measured_outside_development(settings: Settings) -> None:
    settings.EVALUATION_CORPUS_ALLOWED = False
    with pytest.raises(CommandError, match="Solo en desarrollo"):
        call_command("medir_chat")


def test_the_long_document_has_full_pages_and_is_never_the_same() -> None:
    first, second = long_pdf(3), long_pdf(3)
    assert first != second
    document = pypdfium2.PdfDocument(first)
    try:
        assert len(document) == 3
        assert len(document[2].get_textpage().get_text_range().split()) > 300
    finally:
        document.close()
