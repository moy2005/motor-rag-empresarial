from datetime import datetime, time, timedelta

from django import forms
from django.utils import timezone

from motor_rag.audit.api import AuditFilter
from motor_rag.identity.api import user_id_by_email
from motor_rag.insights.domain.audit_labels import GROUPS
from motor_rag.shared.domain.ids import uuid7


class AuditFilterForm(forms.Form):
    accion = forms.ChoiceField(choices=GROUPS, required=False)
    persona = forms.EmailField(required=False, max_length=254)
    desde = forms.DateField(required=False)
    hasta = forms.DateField(required=False)

    def clean(self) -> dict[str, object]:
        data = super().clean() or {}
        since, until = data.get("desde"), data.get("hasta")
        if since and until and since > until:
            self.add_error("hasta", "La fecha final debe ser igual o posterior a la inicial.")
        return data

    def criteria(self) -> tuple[AuditFilter, bool]:
        """Filtro para la consulta y si el correo buscado existe."""
        data = self.cleaned_data
        person_id, known = None, True
        if data.get("persona"):
            person_id = user_id_by_email(data["persona"])
            if person_id is None:
                # Un id que no existe: la consulta no devuelve nada.
                person_id, known = uuid7(), False
        return (
            AuditFilter(
                action_prefix=data.get("accion") or "",
                person_id=person_id,
                since=_start_of(data.get("desde")),
                until=_start_of(data["hasta"] + timedelta(days=1)) if data.get("hasta") else None,
            ),
            known,
        )


def _start_of(day: object) -> datetime | None:
    if day is None:
        return None
    return timezone.make_aware(datetime.combine(day, time.min))  # type: ignore[arg-type]
