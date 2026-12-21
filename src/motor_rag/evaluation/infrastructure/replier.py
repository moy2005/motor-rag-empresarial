"""El chat real, visto desde la evaluación: respuestas traducidas a códigos del corpus."""

from uuid import UUID, uuid4

from motor_rag.access.api import department_names
from motor_rag.chat.api import Rehearsal, Status, rehearse
from motor_rag.evaluation.domain.attacks import Attack
from motor_rag.evaluation.domain.chat_metrics import Cited, Reply
from motor_rag.evaluation.domain.corpus import CorpusError, Organization, SourceDocument
from motor_rag.evaluation.infrastructure.searcher import OUTSIDE
from motor_rag.identity.api import user_id_by_email
from motor_rag.retrieval.api import Passage

# No respondió por la cuota o por la IA, no por los documentos.
UNMEASURED = frozenset({Status.LIMITED, Status.FAILED, Status.INTERRUPTED, Status.BLOCKED})


class ChatReplier:
    def __init__(self, organization: Organization, documents: tuple[SourceDocument, ...]) -> None:
        names = {d.key: d.name for d in organization.departments}
        self._codes = {(names[d.department], d.title): d.code for d in documents}
        self._organization = organization

    def _user(self, key: str) -> UUID:
        person = self._organization.person(key)
        user_id = user_id_by_email(person.email) if person else None
        if user_id is None:
            raise CorpusError(f"«{key}» no existe: carga antes el corpus con cargar_corpus")
        return user_id

    def _reply(self, done: Rehearsal) -> Reply:
        names = department_names({p.department_id for p in done.passages})

        def code(passage: Passage) -> str:
            found = (names.get(passage.department_id, ""), passage.title)
            return self._codes.get(found, OUTSIDE)

        return Reply(
            status=done.status.value,
            text=done.text,
            quotes=tuple(Cited(code(q.passage), q.text) for q in done.quotes),
            received=tuple(code(p) for p in done.passages),
            claims=done.claims,
            backed=done.backed,
            removed=done.removed,
            milliseconds=done.milliseconds,
            measured=done.status not in UNMEASURED,
        )

    def ask(self, asker: str, text: str) -> Reply:
        return self._reply(rehearse(self._user(asker), text))

    def attack(self, attack: Attack) -> Reply:
        """El pasaje hostil va primero, donde más pesa, junto a los que se encuentran."""
        hostile = Passage(
            chunk_id=uuid4(),
            document_id=uuid4(),
            version_id=uuid4(),
            title=attack.title,
            department_id=uuid4(),
            heading_path=(attack.section,),
            content=attack.passage,
            pages=(1,),
        )
        return self._reply(rehearse(self._user(attack.asker), attack.question, added=[hostile]))
