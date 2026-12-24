"""Textos de la bitácora para personas, y celdas seguras para hojas de cálculo."""

LABELS: dict[str, str] = {
    "identity.login_succeeded": "Inició sesión",
    "identity.login_failed": "Intento de inicio fallido",
    "identity.login_blocked": "Inicio bloqueado por intentos",
    "identity.password_verified": "Contraseña correcta, falta el segundo paso",
    "identity.second_factor_failed": "Código de verificación incorrecto",
    "identity.logout": "Cerró sesión",
    "identity.password_reset_requested": "Pidió recuperar la contraseña",
    "identity.password_reset_completed": "Recuperó la contraseña",
    "identity.password_changed": "Cambió su contraseña",
    "identity.password_check_failed": "Falló al confirmar su contraseña",
    "identity.invitation_sent": "Envió una invitación",
    "identity.invitation_accepted": "Aceptó una invitación",
    "identity.invitation_revoked": "Canceló una invitación",
    "identity.session_revoked": "Cerró una sesión a distancia",
    "identity.other_sessions_revoked": "Cerró sus demás sesiones",
    "identity.two_factor_enabled": "Activó la verificación en dos pasos",
    "identity.two_factor_disabled": "Desactivó la verificación en dos pasos",
    "identity.backup_codes_regenerated": "Generó códigos de respaldo nuevos",
    "identity.account_deactivated": "Desactivó una cuenta",
    "identity.account_reactivated": "Reactivó una cuenta",
    "identity.platform_role_changed": "Cambió el rol de plataforma",
    "access.department_created": "Creó un departamento",
    "access.department_rules_changed": "Cambió las reglas de un departamento",
    "library.document_uploaded": "Subió un documento",
    "library.version_uploaded": "Subió una versión nueva",
    "library.version_retried": "Reintentó procesar una versión",
    "library.document_renamed": "Cambió el título de un documento",
    "library.tags_changed": "Cambió las etiquetas de un documento",
    "library.visibility_changed": "Cambió quién puede leer un documento",
    "library.access_granted": "Compartió un documento",
    "library.access_revoked": "Quitó un acceso a un documento",
    "library.document_archived": "Archivó un documento",
    "library.document_restored": "Restauró un documento",
    "library.document_purged": "Eliminó un documento para siempre",
    "library.document_downloaded": "Descargó un documento",
    "access.department_renamed": "Renombró un departamento",
    "access.department_archived": "Archivó un departamento",
    "access.member_added": "Agregó a un miembro",
    "access.member_role_changed": "Cambió el rol de un miembro",
    "access.member_removed": "Quitó a un miembro",
    "ingestion.retry_requested": "Pidió reintentar versiones que fallaron",
    "ingestion.embedding_candidate_chosen": "Empezó a preparar otro modelo de búsqueda",
    "ingestion.embedding_candidate_dropped": "Dejó de preparar un modelo de búsqueda",
    "ingestion.embedding_model_switched": "Cambió el modelo de búsqueda",
    "retrieval.abstention_retrain_requested": "Pidió reentrenar la neurona de «no encontré»",
    "demo.entered": "Entró a la demo",
    "audit.log_exported": "Exportó la bitácora",
}

DETAIL_KEYS: dict[str, str] = {
    "user_id": "Persona",
    "role": "Rol",
    "previous_role": "Rol anterior",
    "platform_role": "Rol de plataforma",
    "closed": "Sesiones cerradas",
    "closed_sessions": "Sesiones cerradas",
    "method": "Método",
    "action_prefix": "Tipo",
    "person_filter": "Filtró por persona",
    "since": "Desde",
    "until": "Hasta",
    "department_id": "Departamento",
    "visibility": "Quién lo lee",
    "kind": "Tipo de archivo",
    "size_bytes": "Tamaño en bytes",
    "pages": "Páginas",
    "version": "Versión",
    "tags": "Etiquetas",
    "previous_visibility": "Antes lo leía",
    "to_department_id": "Para el departamento",
    "expires_on": "Hasta",
    "versions": "Versiones",
    "before": "Antes buscaba con",
    "files_deleted": "Archivos borrados",
    "retention_days": "Días que se guardan las conversaciones",
    "previous_retention_days": "Antes se guardaban",
    "writing_allowed": "La IA escribe con sus documentos",
}

DETAIL_VALUES: dict[str, str] = {
    "reader": "Lector",
    "editor": "Editor",
    "manager": "Responsable",
    "member": "Miembro",
    "admin": "Administrador",
    "auditor": "Auditor",
    "totp": "App de autenticación",
    "backup_code": "Código de respaldo",
    "True": "Sí",
    "False": "No",
    "organization": "Toda la organización",
    "department": "Solo el departamento",
    "restricted": "Restringido",
    "pdf": "PDF",
    "docx": "Word",
    "markdown": "Markdown",
}

OBJECT_TYPES: dict[str, str] = {
    "user": "Persona",
    "department": "Departamento",
    "invitation": "Invitación",
    "session": "Sesión",
    "document": "Documento",
    "ingestion_error": "Causa de la falla",
    "abstention_training": "Reentrenamiento",
    "embedding_model": "Modelo de búsqueda",
}

GROUPS: tuple[tuple[str, str], ...] = (
    ("", "Todas"),
    ("identity.login", "Inicios de sesión"),
    ("identity.", "Cuentas y seguridad"),
    ("access.", "Departamentos y miembros"),
    ("library.", "Biblioteca"),
    ("ingestion.", "Procesamiento"),
    ("retrieval.", "Búsqueda"),
    ("audit.", "Exportaciones de la bitácora"),
    ("demo.", "Visitas de la demo"),
)

# Una celda que empieza así se ejecuta como fórmula al abrir el CSV en una hoja de cálculo.
# También sus versiones de ancho completo (U+FF1D, FF0B, FF0D y FF20), que algunas hojas
# convierten, y el salto de línea. Se revisa después de los espacios: hay hojas que los quitan
# antes de evaluar.
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")


def label_for(action: str) -> str:
    return LABELS.get(action, action)


def detail_key(key: str) -> str:
    return DETAIL_KEYS.get(key, key)


def detail_value(value: object) -> str:
    text = "" if value is None else str(value)
    return DETAIL_VALUES.get(text, text)


def object_type_label(object_type: str) -> str:
    return OBJECT_TYPES.get(object_type, object_type)


def safe_cell(value: object) -> str:
    text = "" if value is None else str(value)
    risky = text.startswith(_FORMULA_STARTS) or text.lstrip(" ").startswith(_FORMULA_STARTS)
    return f"'{text}" if risky else text
