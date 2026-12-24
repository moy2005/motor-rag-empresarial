from typing import Any, ClassVar

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.contrib.sessions.backends.base import SessionBase
from django.contrib.sessions.base_session import AbstractBaseSession
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from motor_rag.identity.domain.roles import PlatformRole
from motor_rag.shared.domain.ids import uuid7


def normalize_email(email: str) -> str:
    return email.strip().lower()


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    def create_user(
        self, email: str, full_name: str, password: str | None = None, **extra: Any
    ) -> "User":
        if not email:
            raise ValueError("El correo es obligatorio.")
        user = self.model(email=normalize_email(email), full_name=full_name.strip(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(
        self, email: str, full_name: str, password: str | None = None, **extra: Any
    ) -> "User":
        extra.update(is_staff=True, is_superuser=True, platform_role=PlatformRole.ADMIN)
        return self.create_user(email, full_name, password, **extra)

    def get_by_natural_key(self, username: str | None) -> "User":
        return self.get(email=normalize_email(username or ""))


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        MEMBER = PlatformRole.MEMBER, "Miembro"
        ADMIN = PlatformRole.ADMIN, "Administrador"
        AUDITOR = PlatformRole.AUDITOR, "Auditor"

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    email = models.EmailField("correo", max_length=254)
    full_name = models.CharField("nombre completo", max_length=150)
    platform_role = models.CharField(
        "rol de plataforma", max_length=20, choices=Role.choices, default=Role.MEMBER
    )
    is_active = models.BooleanField("activo", default=True)
    is_staff = models.BooleanField("acceso al admin de Django", default=False)
    date_joined = models.DateTimeField("alta", default=timezone.now)

    objects: ClassVar[UserManager] = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = ["full_name"]

    class Meta:
        db_table = "identity_user"
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(Lower("email"), name="identity_user_email_ci_uniq"),
            models.CheckConstraint(
                condition=models.Q(platform_role__in=[role.value for role in PlatformRole]),
                name="identity_user_platform_role_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(email=""), name="identity_user_email_not_empty"
            ),
        ]

    def __str__(self) -> str:
        return self.full_name

    def clean(self) -> None:
        super().clean()
        self.email = normalize_email(self.email)


class Visit(models.Model):
    """Marca una cuenta como visita temporal de la demo (ADR 0042)."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True)
    role = models.CharField("rol en la demo", max_length=20)
    ends_at = models.DateTimeField("termina", db_index=True)
    questions = models.PositiveIntegerField("preguntas hechas", default=0)

    class Meta:
        db_table = "identity_visit"
        verbose_name = "visita de la demo"
        verbose_name_plural = "visitas de la demo"

    def __str__(self) -> str:
        return f"{self.user_id} · {self.role}"


class UserSession(AbstractBaseSession):
    """Sesión de Django ligada a la persona, para listarla y cerrarla a distancia (ADR 0006).

    `public_id` identifica la sesión en la interfaz: la llave de sesión nunca sale del servidor.
    """

    public_id = models.UUIDField(default=uuid7, unique=True, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True, related_name="sessions"
    )
    created_at = models.DateTimeField("inicio", default=timezone.now)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)
    user_agent = models.CharField("navegador", max_length=200, blank=True)

    class Meta:
        db_table = "identity_session"
        verbose_name = "sesión"
        verbose_name_plural = "sesiones"
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["user", "expire_date"], name="identity_session_user_idx"),
        ]

    @classmethod
    def get_session_store_class(cls) -> type[SessionBase]:
        from motor_rag.identity.infrastructure.sessions import SessionStore

        return SessionStore


class Invitation(models.Model):
    """Invitación de un solo uso. Solo se guarda el hash del enlace."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    email = models.EmailField("correo", max_length=254)
    full_name = models.CharField("nombre completo", max_length=150)
    platform_role = models.CharField(
        "rol de plataforma", max_length=20, choices=User.Role.choices, default=User.Role.MEMBER
    )
    token_hash = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField("vence")
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "identity_invitation"
        verbose_name = "invitación"
        verbose_name_plural = "invitaciones"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            # Una sola invitación pendiente por correo.
            models.UniqueConstraint(
                Lower("email"),
                condition=models.Q(accepted_at__isnull=True, revoked_at__isnull=True),
                name="identity_invitation_pending_email_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(platform_role__in=[role.value for role in PlatformRole]),
                name="identity_invitation_platform_role_valid",
            ),
            models.CheckConstraint(
                condition=~(
                    models.Q(accepted_at__isnull=False) & models.Q(revoked_at__isnull=False)
                ),
                name="identity_invitation_single_outcome",
            ),
        ]

    def __str__(self) -> str:
        return self.email


class TotpDevice(models.Model):
    """App de autenticación de una persona. Activa solo cuando `confirmed_at` tiene fecha."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="totp_device")
    # Cifrado con `secret_box` (fase 9): nunca en claro en la base.
    secret = models.CharField(max_length=255)
    created_at = models.DateTimeField(default=timezone.now)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    # Último paso de 30 s aceptado: impide reutilizar un código.
    last_used_step = models.BigIntegerField(null=True, blank=True)

    class Meta:
        db_table = "identity_totp_device"
        verbose_name = "app de autenticación"
        verbose_name_plural = "apps de autenticación"

    def __str__(self) -> str:
        return f"TOTP de {self.user_id}"


class BackupCode(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="backup_codes")
    code_hash = models.CharField(max_length=64)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "identity_backup_code"
        verbose_name = "código de respaldo"
        verbose_name_plural = "códigos de respaldo"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "code_hash"], name="identity_backup_code_uniq"),
        ]

    def __str__(self) -> str:
        return f"Código de {self.user_id}"
