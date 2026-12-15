from typing import Any, ClassVar

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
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
