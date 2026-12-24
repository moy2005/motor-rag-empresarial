"""Administrar un documento. Cada caso revisa el permiso con `DocumentAccessPolicy`
y debe correr dentro de `acting_as`, para que la base aplique la segunda barrera."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import date, datetime, tzinfo
from uuid import UUID

from motor_rag.access.api import AccessScope, DocumentAccessPolicy, DocumentFacts, Visibility
from motor_rag.audit.api import MetadataValue, record_event
from motor_rag.library.application.files import delete_files, store_file
from motor_rag.library.application.ports import (
    FileInspector,
    FileStorage,
    IncomingFile,
    IngestionQueue,
    KeyBuilder,
    Library,
    VirusScanner,
)
from motor_rag.library.domain.documents import (
    Actions,
    DocumentDetail,
    DocumentPage,
    Download,
    NoRecipientError,
    NotArchivedError,
    RecipientNotFoundError,
    clean_tags,
    clean_title,
    expiry_end_of_day,
    safe_filename,
)
from motor_rag.library.domain.files import QUOTA_WINDOW, FileKind, UploadLimits, check_quota
from motor_rag.shared.domain.errors import DomainError, NotFoundError

type AfterCommit = Callable[[Callable[[], None]], None]
type FindPerson = Callable[[str], UUID | None]


def _load(
    actor: AccessScope, document_id: UUID, library: Library, now: datetime
) -> tuple[DocumentDetail, DocumentFacts]:
    """Quien no puede ver el documento en la lista recibe lo mismo que si no existiera."""
    found = library.detail(document_id, now)
    if found is None or not DocumentAccessPolicy.can_list(actor, found[1]):
        raise NotFoundError
    return found


def can_see(actor: AccessScope, document_id: UUID, *, library: Library, now: datetime) -> bool:
    """Si la persona ve el documento en la lista. Para quien solo muestra su estado."""
    try:
        _load(actor, document_id, library, now)
    except NotFoundError:
        return False
    return True


def _editable(
    actor: AccessScope, document_id: UUID, library: Library, now: datetime
) -> DocumentDetail:
    detail, _ = _load(actor, document_id, library, now)
    if not DocumentAccessPolicy.can_edit_documents(actor, detail.department_id):
        raise NotFoundError
    return detail


def _manageable(
    actor: AccessScope, document_id: UUID, library: Library, now: datetime
) -> DocumentDetail:
    detail, _ = _load(actor, document_id, library, now)
    if not DocumentAccessPolicy.can_manage_access(actor, detail.department_id):
        raise NotFoundError
    return detail


def _record(
    actor: AccessScope, action: str, detail: DocumentDetail, ip: str, **extra: MetadataValue
) -> None:
    record_event(
        action,
        actor_id=actor.user_id,
        object_type="document",
        object_id=str(detail.id),
        metadata={"department_id": str(detail.department_id), **extra},
        ip=ip or None,
    )


def document_page(
    actor: AccessScope, document_id: UUID, *, library: Library, now: datetime
) -> DocumentPage:
    detail, facts = _load(actor, document_id, library, now)
    can_manage = DocumentAccessPolicy.can_manage_access(actor, detail.department_id)
    return DocumentPage(
        document=detail,
        versions=library.versions(document_id),
        grants=library.grants(document_id) if can_manage else [],
        can_read=DocumentAccessPolicy.can_read(actor, facts),
        can_edit=DocumentAccessPolicy.can_edit_documents(actor, detail.department_id),
        can_manage=can_manage,
    )


def prepare_download(
    actor: AccessScope,
    document_id: UUID,
    version_number: int | None,
    *,
    now: datetime,
    ip: str,
    library: Library,
) -> Download:
    """Solo quien puede leer el contenido. Administrar no basta.

    Las dos barreras deciden por separado: la política en Python y la función de la base.
    Ver una versión anterior también es leer el documento.
    """
    detail, facts = _load(actor, document_id, library, now)
    if not DocumentAccessPolicy.can_read(actor, facts):
        raise NotFoundError
    if not library.readable_in_database(document_id):
        raise NotFoundError
    found = library.download(document_id, version_number)
    if found is None:
        raise NotFoundError
    _record(
        actor,
        Actions.DOCUMENT_DOWNLOADED,
        detail,
        ip,
        version=found.version_number,
        kind=kind.value if (kind := FileKind.from_mime_type(found.mime_type)) else "",
    )
    return found


def upload_version(
    actor: AccessScope,
    document_id: UUID,
    *,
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
) -> int:
    """La versión nueva se activa al terminar de procesarse; la anterior sigue respondiendo
    mientras tanto."""
    detail = _editable(actor, document_id, library, now)
    if detail.archived_at is not None:
        raise NotFoundError
    filename = safe_filename(incoming.filename)
    facts = inspector.inspect(incoming, limits)
    check_quota(limits, library.uploads_since(actor.user_id, now - QUOTA_WINDOW), facts.size_bytes)
    scanner.scan(incoming.path)
    store_file(facts, incoming, storage=storage, library=library, key_for=key_for)
    number, version_id = library.add_version(document_id, facts, filename, actor.user_id)
    queue.request(version_id, actor.user_id)
    _record(
        actor,
        Actions.VERSION_UPLOADED,
        detail,
        ip,
        version=number,
        kind=facts.kind.value,
        size_bytes=facts.size_bytes,
        pages=facts.page_count,
    )
    return number


def retry_version(
    actor: AccessScope,
    document_id: UUID,
    number: int,
    *,
    now: datetime,
    ip: str,
    library: Library,
    queue: IngestionQueue,
) -> None:
    """Vuelve a procesar una versión que falló: por ejemplo, cuando se agotó la cuota de IA."""
    detail = _editable(actor, document_id, library, now)
    if detail.archived_at is not None:
        raise NotFoundError
    version_id = library.retry_version(document_id, number)
    if version_id is None:
        raise DomainError("Solo se puede reintentar una versión que no se pudo procesar.")
    queue.request(version_id, actor.user_id)
    _record(actor, Actions.VERSION_RETRIED, detail, ip, version=number)


def update_details(
    actor: AccessScope,
    document_id: UUID,
    *,
    title: str,
    tags: str,
    now: datetime,
    ip: str,
    library: Library,
) -> None:
    detail = _editable(actor, document_id, library, now)
    new_title = clean_title(title, "")
    new_tags = clean_tags(tags)
    if new_title != detail.title:
        library.rename(document_id, new_title)
        _record(actor, Actions.DOCUMENT_RENAMED, detail, ip)
    if sorted(new_tags) != sorted(detail.tags):
        library.set_tags(document_id, new_tags)
        _record(actor, Actions.TAGS_CHANGED, detail, ip, tags=len(new_tags))


def change_visibility(
    actor: AccessScope,
    document_id: UUID,
    visibility: Visibility,
    *,
    now: datetime,
    ip: str,
    library: Library,
) -> None:
    detail = _manageable(actor, document_id, library, now)
    if visibility.value == detail.visibility:
        return
    library.set_visibility(document_id, visibility)
    _record(
        actor,
        Actions.VISIBILITY_CHANGED,
        detail,
        ip,
        visibility=visibility.value,
        previous_visibility=detail.visibility,
    )


def grant_access(
    actor: AccessScope,
    document_id: UUID,
    *,
    email: str,
    department_id: UUID | None,
    expires_on: date | None,
    now: datetime,
    zone: tzinfo,
    ip: str,
    library: Library,
    find_person: FindPerson,
    department_exists: Callable[[UUID], bool],
) -> None:
    """A una persona (por su correo) o a un departamento, hasta el final del día elegido."""
    detail = _manageable(actor, document_id, library, now)
    email = email.strip()
    if bool(email) == (department_id is not None):
        raise NoRecipientError
    user_id = find_person(email) if email else None
    if email and user_id is None:
        raise RecipientNotFoundError
    if department_id is not None and not department_exists(department_id):
        raise NoRecipientError
    expires_at = expiry_end_of_day(expires_on, now.astimezone(zone).date(), zone)
    library.grant(
        document_id,
        user_id=user_id,
        department_id=department_id,
        expires_at=expires_at,
        granted_by=actor.user_id,
    )
    recipient = {"user_id": str(user_id)} if user_id else {"to_department_id": str(department_id)}
    _record(
        actor,
        Actions.ACCESS_GRANTED,
        detail,
        ip,
        **recipient,
        expires_on=expires_on.isoformat() if expires_on else "",
    )


def revoke_access(
    actor: AccessScope,
    document_id: UUID,
    grant_id: UUID,
    *,
    now: datetime,
    ip: str,
    library: Library,
) -> None:
    detail = _manageable(actor, document_id, library, now)
    removed = library.revoke(document_id, grant_id)
    if removed is None:
        raise NotFoundError
    recipient = (
        {"user_id": str(removed.user_id)}
        if removed.user_id
        else {"to_department_id": str(removed.department_id)}
    )
    _record(actor, Actions.ACCESS_REVOKED, detail, ip, **recipient)


def archive(
    actor: AccessScope, document_id: UUID, *, now: datetime, ip: str, library: Library
) -> None:
    detail = _manageable(actor, document_id, library, now)
    if detail.archived_at is None:
        library.set_archived(document_id, now)
        _record(actor, Actions.DOCUMENT_ARCHIVED, detail, ip)


def restore(
    actor: AccessScope, document_id: UUID, *, now: datetime, ip: str, library: Library
) -> None:
    detail = _manageable(actor, document_id, library, now)
    if detail.archived_at is not None:
        library.set_archived(document_id, None)
        _record(actor, Actions.DOCUMENT_RESTORED, detail, ip)


def purge(
    actor: AccessScope,
    document_id: UUID,
    *,
    now: datetime,
    ip: str,
    library: Library,
    storage: FileStorage,
    after_commit: AfterCommit,
    transaction: Callable[[], AbstractContextManager[None]],
) -> str:
    """Elimina para siempre un documento archivado. Los archivos se borran del almacén
    solo si la transacción se confirma y ningún otro documento los usa. Si el almacén no
    responde, quedan anotados y se borran después."""
    detail = _manageable(actor, document_id, library, now)
    if detail.archived_at is None:
        raise NotArchivedError
    versions = len(library.versions(document_id))
    keys = library.purge(document_id)
    _record(actor, Actions.DOCUMENT_PURGED, detail, ip, versions=versions, files_deleted=len(keys))

    def delete() -> None:
        delete_files(keys, deletions=library, storage=storage, transaction=transaction)

    after_commit(delete)
    return detail.title


def archive_many(
    actor: AccessScope,
    document_ids: list[UUID],
    *,
    restore_them: bool,
    now: datetime,
    ip: str,
    library: Library,
) -> tuple[int, int]:
    """Archiva o restaura cada documento que la persona administra. Devuelve (hechos, omitidos).

    Cada uno pasa por la misma regla que la acción individual; los que no administra se omiten
    sin decir por qué, igual que si no existieran.
    """
    action = restore if restore_them else archive
    done = skipped = 0
    for document_id in dict.fromkeys(document_ids):
        try:
            action(actor, document_id, now=now, ip=ip, library=library)
        except NotFoundError:
            skipped += 1
        else:
            done += 1
    return done, skipped
