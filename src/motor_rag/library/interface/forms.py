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
