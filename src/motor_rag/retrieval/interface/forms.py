from uuid import UUID

from django import forms

from motor_rag.retrieval.api import MAX_LENGTH

FIRST_PAGE = 10
MORE = 30


class VoteForm(forms.Form):
    busqueda = forms.CharField(max_length=2000)
    sirvio = forms.ChoiceField(choices=[("si", "Sí"), ("no", "No")])
    volver = forms.CharField(required=False)


class SearchForm(forms.Form):
    q = forms.CharField(label="Qué buscas", required=False, max_length=MAX_LENGTH, strip=True)
    departamento = forms.ChoiceField(label="Departamento", required=False)
    limite = forms.ChoiceField(
        required=False, choices=[(str(FIRST_PAGE), FIRST_PAGE), (str(MORE), MORE)]
    )

    def __init__(self, *args: object, departments: list[tuple[str, str]], **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.fields["departamento"].choices = [("", "Todos"), *departments]  # type: ignore[attr-defined]

    def clean_departamento(self) -> frozenset[UUID] | None:
        value = self.cleaned_data["departamento"]
        return frozenset({UUID(value)}) if value else None

    def clean_limite(self) -> int:
        value = self.cleaned_data["limite"]
        return int(value) if value else FIRST_PAGE
