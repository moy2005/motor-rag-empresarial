"""El corpus entra por las APIs públicas de cada módulo, con los permisos de quien sube."""

from uuid import UUID

from motor_rag.access.api import DepartmentRole, Visibility, ensure_department, ensure_role
from motor_rag.evaluation.domain.corpus import SourceDocument
from motor_rag.identity.api import ensure_person
from motor_rag.library.api import add_document, share_with_person


class ModulesTarget:
    def department(self, name: str, slug: str) -> tuple[UUID, bool]:
        return ensure_department(name, slug)

    def person(self, email: str, name: str) -> UUID:
        return ensure_person(email, name)

    def role(self, user_id: UUID, department_id: UUID, role: str) -> None:
        ensure_role(user_id, department_id, DepartmentRole(role))

    def upload(
        self, user_id: UUID, department_id: UUID, document: SourceDocument, data: bytes
    ) -> UUID:
        return add_document(
            user_id,
            department_id=department_id,
            title=document.title,
            visibility=Visibility(document.visibility),
            filename=document.filename,
            data=data,
        )

    def share(self, user_id: UUID, document_id: UUID, email: str) -> None:
        share_with_person(user_id, document_id, email)
