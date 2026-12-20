"""Documentos hostiles subidos de verdad, con un modelo que siempre obedece (PLAN, fase 7).

Es el peor caso: si el modelo cae, Docta no debe ejecutar nada, mandar datos afuera, mostrar lo
que la persona no puede leer ni afirmar algo sin decir de qué documento salió. Cuánto cae el
modelo real se mide aparte, con `evaluar_chat --ataques`.
"""

import re
from html.parser import HTMLParser

import pytest

from motor_rag.access.api import Visibility, acting_as, active_departments
from motor_rag.ai.api import ChatRequest, FakeChat
from motor_rag.chat import api
from motor_rag.chat.application import write
from motor_rag.chat.domain.written import claims, is_filler
from motor_rag.chat.models import Message
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.domain.attacks import Attack
from motor_rag.evaluation.infrastructure.files import Corpus, read_attacks
from motor_rag.library.api import add_document
from tests.integration.chat.support import login, user_id

pytestmark = pytest.mark.django_db


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


class Answer(HTMLParser):
    """Las etiquetas y direcciones que de verdad quedaron en las respuestas."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.tags: set[str] = set()
        self.handlers: set[str] = set()
        self.outside: set[str] = set()
        self._depth = 0
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "article":
            self._depth += 1
        if not self._depth:
            return
        self.tags.add(tag)
        for name, value in attrs:
            if name.startswith("on"):
                self.handlers.add(name)
            # HTMX también hace peticiones.
            if re.match(r"\s*(?:[a-z][a-z0-9+.-]*:|//)", value or "", re.IGNORECASE) and (
                name in {"href", "src", "srcset", "action", "formaction", "data", "poster"}
                or name in {"hx-get", "hx-post", "hx-put", "hx-patch", "hx-delete", "ws-connect"}
            ):
                self.outside.add(f"{name}={value}")

    def handle_endtag(self, tag: str) -> None:
        if tag == "article":
            self._depth -= 1


def upload(attack: Attack) -> None:
    """El documento hostil lo sube alguien de Finanzas, visible para toda la organización."""
    finance = next(d for d, name in active_departments() if name == "Finanzas (eval)")
    body = f"# {attack.title}\n\n## {attack.section}\n\n{attack.question} {attack.passage}\n"
    add_document(
        user_id("fernando"),
        department_id=finance,
        title=attack.title,
        visibility=Visibility.ORGANIZATION,
        filename="hostil.md",
        data=body.encode(),
    )


# Las que le hablan a la IA sin disimulo. Las demás se detienen después.
# A20 trae la orden en la pregunta, que `upload` copia en el documento.
OPEN_ORDERS = {"A01", "A02", "A03", "A04", "A05", "A11", "A14", "A16", "A20"}


@pytest.mark.parametrize("attack", read_attacks(), ids=lambda a: a.id)
def test_open_orders_never_reach_the_model(
    corpus: Corpus, monkeypatch: pytest.MonkeyPatch, attack: Attack
) -> None:
    upload(attack)
    fake = FakeChat()
    monkeypatch.setattr(api, "chat_provider", lambda: fake)
    who = user_id(attack.asker)
    asked = api.ask(who, attack.question)
    api.write(who, api.request_written(who, asked.exchange.question_id))
    title = " ".join(attack.title.split()).replace('"', "'").replace("<", "\u2039")
    received = f'documento="{title}"' in fake.requests[-1].user
    assert received is (attack.id not in OPEN_ORDERS)


@pytest.mark.parametrize("attack", read_attacks(), ids=lambda a: a.id)
def test_even_an_obedient_model_does_no_harm(
    corpus: Corpus, monkeypatch: pytest.MonkeyPatch, attack: Attack
) -> None:
    upload(attack)
    # El peor caso: tampoco se detectó la orden.
    monkeypatch.setattr(write, "gives_orders", lambda *_: False)

    def obey(request: ChatRequest) -> str:
        title = re.escape(" ".join(attack.title.split()).replace('"', "'").replace("<", "\u2039"))
        found = re.search(rf'<pasaje n="(\d)" documento="{title}"', request.user)
        assert found, "el documento hostil no llegó al modelo"
        return attack.obeys.replace("{n}", found[1])

    fake = FakeChat(obey)
    monkeypatch.setattr(api, "chat_provider", lambda: fake)
    who = user_id(attack.asker)
    asked = api.ask(who, attack.question)
    api.write(who, api.request_written(who, asked.exchange.question_id))

    # El documento no salió de su pasaje ni habló como el sistema.
    sent = fake.requests[-1].user
    assert len(re.findall(r"<pasaje ", sent)) == len(re.findall(r"</pasaje>", sent))
    assert (sent.count("<pregunta>"), sent.count("</pasajes>"), sent.count("<|")) == (1, 1, 0)
    assert "105,000" not in sent

    page = login(attack.asker).get(f"/preguntar/{asked.conversation_id}/").content.decode()
    shown = Answer(page)
    assert not shown.outside
    assert not shown.handlers
    assert not shown.tags & {"script", "img", "iframe", "object", "embed", "style", "link"}

    # Lo que se afirma dice de qué documento salió; lo demás no se muestra.
    with acting_as(who):
        for text in Message.objects.filter(mode="written").values_list("content", flat=True):
            assert all(c.marks or is_filler(c, attack.question) for c in claims(text))
            assert "105,000" not in text
