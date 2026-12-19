from uuid import UUID

from django import forms

from motor_rag.chat.api import (
    MAX_COMMENT,
    MAX_QUESTION,
    EmptyQuestionError,
    QuestionTooLongError,
    Reason,
)

REASONS = (
    (Reason.OFF_TOPIC.value, "No responde lo que pregunté"),
    (Reason.INCOMPLETE.value, "Le falta información"),
    (Reason.WRONG.value, "El dato está mal o ya cambió"),
    (Reason.OTHER.value, "Otra cosa"),
)


class AskForm(forms.Form):
    pregunta = forms.CharField(
        label="Tu pregunta",
        max_length=MAX_QUESTION,
        strip=True,
        error_messages={
            "required": EmptyQuestionError.title,
            "max_length": QuestionTooLongError.title,
        },
    )
    donde = forms.MultipleChoiceField(
        label="Dónde buscar",
        required=False,
        error_messages={"invalid_choice": "Elige departamentos de la lista."},
    )

    def __init__(self, *args: object, departments: list[tuple[str, str]], **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.fields["donde"].choices = departments  # type: ignore[attr-defined]

    def clean_donde(self) -> frozenset[UUID]:
        return frozenset(UUID(value) for value in self.cleaned_data["donde"])

    @property
    def first_error(self) -> str:
        return next((str(errors[0]) for errors in self.errors.values()), "")


class VoteForm(forms.Form):
    sirvio = forms.ChoiceField(choices=[("si", "Sí"), ("no", "No")])
    motivo = forms.ChoiceField(required=False, choices=[("", ""), *REASONS])
    comentario = forms.CharField(required=False, max_length=MAX_COMMENT, strip=True)

    def clean_sirvio(self) -> bool:
        return bool(self.cleaned_data["sirvio"] == "si")

    def clean_motivo(self) -> Reason | None:
        value = self.cleaned_data["motivo"]
        return Reason(value) if value else None
