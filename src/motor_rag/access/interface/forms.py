from django import forms

from motor_rag.access.infrastructure.models import Membership

ROLE_CHOICES = [(choice.value, choice.label) for choice in Membership.Role]


class DepartmentForm(forms.Form):
    name = forms.CharField(max_length=80)


class AddMemberForm(forms.Form):
    email = forms.EmailField(max_length=254)
    role = forms.ChoiceField(choices=ROLE_CHOICES)


class RoleForm(forms.Form):
    role = forms.ChoiceField(choices=ROLE_CHOICES)
