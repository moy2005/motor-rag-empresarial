from uuid import UUID

from django import forms

from motor_rag.access.api import Visibility
from motor_rag.library.domain.documents import TITLE_MAX_LENGTH

VISIBILITY_CHOICES = [
    (Visibility.DEPARTMENT.value, "Solo el departamento"),
    (Visibility.ORGANIZATION.value, "Toda la organización"),
    (Visibility.RESTRICTED.value, "Restringido: solo tú, hasta que des accesos"),
]


class UploadForm(forms.Form):
    file = forms.FileField(
        label="Archivo",
        error_messages={
            "required": "Elige un archivo.",
            "empty": "El archivo está vacío.",
            "invalid": "Elige un archivo.",
        },
    )
    title = forms.CharField(label="Título", required=False, max_length=TITLE_MAX_LENGTH)
    department = forms.ChoiceField(label="Departamento")
    visibility = forms.ChoiceField(
        label="Quién lo puede leer", choices=VISIBILITY_CHOICES, initial=Visibility.DEPARTMENT
    )

    def __init__(self, *args: object, departments: list[tuple[str, str]], **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.fields["department"].choices = departments  # type: ignore[attr-defined]

    def clean_department(self) -> UUID:
        return UUID(self.cleaned_data["department"])

    def clean_visibility(self) -> Visibility:
        return Visibility(self.cleaned_data["visibility"])


class DetailsForm(forms.Form):
    title = forms.CharField(
        label="Título",
        max_length=TITLE_MAX_LENGTH,
        error_messages={"required": "Escribe un título."},
    )
    tags = forms.CharField(label="Etiquetas", required=False, max_length=500)


class VisibilityForm(forms.Form):
    visibility = forms.ChoiceField(label="Quién lo puede leer", choices=VISIBILITY_CHOICES)

    def clean_visibility(self) -> Visibility:
        return Visibility(self.cleaned_data["visibility"])


class GrantForm(forms.Form):
    email = forms.EmailField(
        label="Correo de la persona",
        required=False,
        error_messages={"invalid": "Escribe un correo válido."},
    )
    department = forms.ChoiceField(label="O un departamento", required=False)
    expires_on = forms.DateField(
        label="Hasta",
        required=False,
        error_messages={"invalid": "Escribe una fecha válida."},
    )

    def __init__(self, *args: object, departments: list[tuple[str, str]], **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.fields["department"].choices = [("", "Ninguno"), *departments]  # type: ignore[attr-defined]

    def clean_department(self) -> UUID | None:
        value = self.cleaned_data["department"]
        return UUID(value) if value else None


class PurgeForm(forms.Form):
    confirm = forms.BooleanField(
        label="Entiendo que se elimina para siempre y no se puede deshacer.",
        error_messages={"required": "Marca la casilla para confirmar."},
    )
