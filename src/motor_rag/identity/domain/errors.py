"""Errores de identidad. Los mensajes no revelan si una cuenta existe."""

from motor_rag.shared.domain.errors import ConflictError, DomainError


class InvalidCredentialsError(DomainError):
    code = "invalid_credentials"
    title = "El correo o la contraseña no son correctos."


class TooManyAttemptsError(DomainError):
    code = "too_many_attempts"
    title = "Demasiados intentos. Espera 15 minutos e inténtalo de nuevo."
    status = 429


class InvalidSecondFactorError(DomainError):
    code = "invalid_second_factor"
    title = "El código no es válido o ya se usó."


class InvalidLinkError(DomainError):
    code = "invalid_link"
    title = "El enlace no es válido o ya venció. Pide uno nuevo."


class AccountExistsError(ConflictError):
    code = "account_exists"
    title = "Ya existe una cuenta con ese correo."


class OwnAccountError(ConflictError):
    """Evita que alguien se bloquee a sí mismo; además garantiza que quede un administrador."""

    code = "own_account"
    title = "No puedes desactivar tu propia cuenta ni cambiar tu propio rol."
