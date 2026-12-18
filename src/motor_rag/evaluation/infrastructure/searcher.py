"""La búsqueda real, vista desde la evaluación: resultados traducidos a códigos del corpus."""

import time
from uuid import UUID

from motor_rag.access.api import department_names
from motor_rag.evaluation.application.ports import Found
from motor_rag.evaluation.domain.corpus import CorpusError, Organization, SourceDocument
from motor_rag.evaluation.domain.metrics import Hit
from motor_rag.identity.api import user_id_by_email
from motor_rag.retrieval.api import search

# Un resultado que no es del corpus: documentos propios de la base de desarrollo que la
# organización entera puede leer. Cuenta como resultado que no sirve.
OUTSIDE = "FUERA-DEL-CORPUS"


class RetrievalSearcher:
    def __init__(self, organization: Organization, documents: tuple[SourceDocument, ...]) -> None:
        names = {d.key: d.name for d in organization.departments}
        # El título no se repite en el corpus (lo revisa `check`); con el departamento
        # tampoco se confunde con un documento ajeno del mismo nombre.
        self._codes = {(names[d.department], d.title): d.code for d in documents}
        self._users: dict[str, UUID] = {}

    def _user(self, email: str) -> UUID:
        if email not in self._users:
            user_id = user_id_by_email(email)
            if user_id is None:
                raise CorpusError(f"{email} no existe: carga antes el corpus con cargar_corpus")
            self._users[email] = user_id
        return self._users[email]

    def ask(self, email: str, text: str, *, limit: int) -> Found:
        user_id = self._user(email)
        started = time.perf_counter()
        result = search(user_id, text, limit=limit)
        elapsed = (time.perf_counter() - started) * 1000
        names = department_names({p.department_id for p in result.passages})
        hits = tuple(
            Hit(self._codes.get((names.get(p.department_id, ""), p.title), OUTSIDE), p.pages)
            for p in result.passages
        )
        return Found(
            hits=hits,
            signals=result.signals.as_dict() if result.signals else {},
            milliseconds=elapsed,
            degradation=result.degradation.value if result.degradation else None,
            no_clear_answer=result.no_clear_answer,
        )
