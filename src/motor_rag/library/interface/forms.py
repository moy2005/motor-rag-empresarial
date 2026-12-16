from uuid import UUID

from django import forms

from motor_rag.access.api import Visibility
from motor_rag.library.domain.documents import (
    SEARCH_MAX_LENGTH,
    TAG_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    DocumentSearch,
)
from motor_rag.library.domain.files import FileKind

VISIBILITY_CHOICES = [
    (Visibility.DEPARTMENT.value, "Solo el departamento"),
    (Visibility.ORGANIZATION.value, "Toda la organización"),
    (Visibility.RESTRICTED.value, "Restringido: solo tú, hasta que des accesos"),
]


MAX_FILES_PER_UPLOAD = 20


class UploadForm(forms.Form):
    """Los archivos se leen aparte (`request.FILES.getlist("file")`): pueden ser varios."""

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


class SearchForm(forms.Form):
    """Filtros del listado, en la dirección de la página: se pueden guardar y compartir."""

    q = forms.CharField(label="Buscar", required=False, max_length=SEARCH_MAX_LENGTH)
    departamento = forms.ChoiceField(label="Departamento", required=False)
    etiqueta = forms.CharField(label="Etiqueta", required=False, max_length=TAG_MAX_LENGTH)
    tipo = forms.ChoiceField(
        label="Tipo",
        required=False,
        choices=[("", "Todos"), *((kind.value, kind.label) for kind in FileKind)],
    )
    visibilidad = forms.ChoiceField(
        label="Quién lo lee", required=False, choices=[("", "Todas"), *VISIBILITY_CHOICES]
    )
    archivados = forms.BooleanField(required=False)
    antes = forms.UUIDField(required=False)

    def __init__(self, *args: object, departments: list[tuple[str, str]], **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.fields["departamento"].choices = [("", "Todos"), *departments]  # type: ignore[attr-defined]

    def criteria(self) -> DocumentSearch:
        """Un filtro inválido se ignora: el listado nunca falla por la dirección."""
        data = self.cleaned_data if self.is_valid() else {}
        department = data.get("departamento") or ""
        return DocumentSearch(
            text=" ".join((data.get("q") or "").split()),
            department_id=UUID(department) if department else None,
            tag=(data.get("etiqueta") or "").strip(),
            kind=data.get("tipo") or "",
            visibility=data.get("visibilidad") or "",
            archived=bool(data.get("archivados")),
            before=data.get("antes"),
        )


class BatchForm(forms.Form):
    """Los documentos marcados llegan aparte (`ids`): cada uno se revisa en la acción."""

    accion = forms.ChoiceField(choices=[("archivar", "Archivar"), ("restaurar", "Restaurar")])
