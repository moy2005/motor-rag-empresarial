"""Subir un documento nuevo. La validación ocurre antes de guardar nada."""

from datetime import datetime
from uuid import UUID

from motor_rag.access.api import AccessScope, DocumentAccessPolicy, Visibility
from motor_rag.audit.api import record_event
from motor_rag.library.application.ports import (
    FileInspector,
    FileStorage,
    IncomingFile,
    IngestionQueue,
    KeyBuilder,
    Library,
    NewDocument,
    VirusScanner,
)
from motor_rag.library.domain.documents import (
    Actions,
    DocumentSummary,
    clean_title,
    safe_filename,
)
from motor_rag.library.domain.files import QUOTA_WINDOW, UploadLimits, check_quota
from motor_rag.shared.domain.errors import NotFoundError


def upload_document(
    actor: AccessScope,
    *,
    department_id: UUID,
    title: str,
    visibility: Visibility,
    incoming: IncomingFile,
    limits: UploadLimits,
    now: datetime,
    ip: str,
    inspector: FileInspector,
    scanner: VirusScanner,
    storage: FileStorage,
    library: Library,
    key_for: KeyBuilder,
    queue: IngestionQueue,
) -> DocumentSummary:
    """Solo editores y responsables del departamento. Debe correr dentro de `acting_as`.

    Si el contenido ya existe en el sistema, se reutiliza en silencio: nunca se avisa,
    porque revelaría que otro departamento tiene el mismo archivo.
    """
    if not DocumentAccessPolicy.can_edit_documents(actor, department_id):
        raise NotFoundError
    filename = safe_filename(incoming.filename)
    clean = clean_title(title, filename)
    facts = inspector.inspect(incoming, limits)
    check_quota(limits, library.uploads_since(actor.user_id, now - QUOTA_WINDOW), facts.size_bytes)
    scanner.scan(incoming.path)
    key = library.blob_key(facts.sha256)
    if key is None or not storage.exists(key):
        key = key_for(facts.sha256)
        with incoming.path.open("rb") as source:
            storage.save(key, source)
        library.add_blob(facts, key)
    document = library.create_document(
        NewDocument(
            title=clean,
            department_id=department_id,
            visibility=visibility,
            created_by=actor.user_id,
            original_filename=filename,
        ),
        facts,
    )
    if visibility is Visibility.RESTRICTED:
        library.grant_user(document.id, actor.user_id, granted_by=actor.user_id)
    if document.version_id is not None:
        queue.request(document.version_id, actor.user_id)
    record_event(
        Actions.DOCUMENT_UPLOADED,
        actor_id=actor.user_id,
        object_type="document",
        object_id=str(document.id),
        metadata={
            "department_id": str(department_id),
            "visibility": visibility.value,
            "kind": facts.kind.value,
            "size_bytes": facts.size_bytes,
            "pages": facts.page_count,
        },
        ip=ip or None,
    )
    return document
