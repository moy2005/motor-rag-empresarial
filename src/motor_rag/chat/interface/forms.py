from django import forms

from motor_rag.chat.api import MAX_QUESTION, EmptyQuestionError, QuestionTooLongError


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
