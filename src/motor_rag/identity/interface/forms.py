from typing import Any

from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from motor_rag.identity.infrastructure.models import User


class LoginForm(forms.Form):
    email = forms.EmailField(label="Correo de trabajo", max_length=254)
    password = forms.CharField(label="Contraseña", strip=False, max_length=200)


class CodeForm(forms.Form):
    code = forms.CharField(label="Código", max_length=20)


class EmailForm(forms.Form):
    email = forms.EmailField(label="Correo de trabajo", max_length=254)


class PasswordConfirmForm(forms.Form):
    password = forms.CharField(label="Contraseña actual", strip=False, max_length=200)


class NewPasswordForm(forms.Form):
    """Contraseña nueva escrita dos veces, con las reglas de `AUTH_PASSWORD_VALIDATORS`."""

    password1 = forms.CharField(label="Contraseña nueva", strip=False, max_length=200)
    password2 = forms.CharField(label="Repite la contraseña", strip=False, max_length=200)

    def __init__(self, *args: Any, email: str, full_name: str, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Para la regla que rechaza contraseñas parecidas al correo o al nombre.
        self.person = User(email=email, full_name=full_name)

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        first, second = data.get("password1"), data.get("password2")
        if first and second and first != second:
            self.add_error("password2", "Las contraseñas no coinciden.")
        elif first:
            try:
                validate_password(first, self.person)
            except ValidationError as error:
                self.add_error("password1", error)
        return data


class ChangePasswordForm(NewPasswordForm):
    current = forms.CharField(label="Contraseña actual", strip=False, max_length=200)


ROLE_CHOICES = [(choice.value, choice.label) for choice in User.Role]


class InviteForm(forms.Form):
    email = forms.EmailField(max_length=254)
    full_name = forms.CharField(min_length=2, max_length=150)
    platform_role = forms.ChoiceField(choices=ROLE_CHOICES)


class PlatformRoleForm(forms.Form):
    platform_role = forms.ChoiceField(choices=ROLE_CHOICES)
