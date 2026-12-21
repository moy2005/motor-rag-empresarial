from django import forms

from motor_rag.access.domain.organization import RETENTION_CHOICES
from motor_rag.access.infrastructure.models import Membership

ROLE_CHOICES = [(choice.value, choice.label) for choice in Membership.Role]
NO_LIMIT = "sin-limite"
RETENTION_LABELS = [
    (str(days) if days else NO_LIMIT, f"{days} días" if days else "Sin límite")
    for days in RETENTION_CHOICES
]


class DepartmentForm(forms.Form):
    name = forms.CharField(max_length=80)


class AddMemberForm(forms.Form):
    email = forms.EmailField(max_length=254)
    role = forms.ChoiceField(choices=ROLE_CHOICES)


class RoleForm(forms.Form):
    role = forms.ChoiceField(choices=ROLE_CHOICES)


class RulesForm(forms.Form):
    retention = forms.ChoiceField(choices=RETENTION_LABELS)
    writing = forms.BooleanField(required=False)

    @property
    def retention_days(self) -> int | None:
        value = self.cleaned_data["retention"]
        return None if value == NO_LIMIT else int(value)
