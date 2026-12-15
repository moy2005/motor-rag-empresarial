import pytest
from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError, transaction

pytestmark = pytest.mark.django_db
User = get_user_model()


def test_email_is_normalized_on_creation() -> None:
    user = User.objects.create_user("  Ana.Lopez@Empresa.MX ", "Ana López", "clave-segura-123")
    assert user.email == "ana.lopez@empresa.mx"
    assert user.id.version == 7


def test_email_is_unique_regardless_of_case() -> None:
    User.objects.create_user("ana@empresa.mx", "Ana", "clave-segura-123")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email="ANA@empresa.mx", full_name="Otra Ana")


def test_invalid_platform_role_is_rejected_by_database() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email="x@empresa.mx", full_name="X", platform_role="root")


def test_login_ignores_email_case() -> None:
    User.objects.create_user("luis@empresa.mx", "Luis", "clave-segura-123")
    assert authenticate(username="LUIS@Empresa.mx", password="clave-segura-123") is not None
    assert authenticate(username="luis@empresa.mx", password="incorrecta") is None


def test_inactive_user_cannot_log_in() -> None:
    User.objects.create_user("baja@empresa.mx", "Baja", "clave-segura-123", is_active=False)
    assert authenticate(username="baja@empresa.mx", password="clave-segura-123") is None


def test_superuser_is_platform_admin() -> None:
    admin = User.objects.create_superuser("admin@empresa.mx", "Admin", "clave-segura-123")
    assert admin.platform_role == User.Role.ADMIN
    assert admin.is_staff
    assert admin.is_superuser
