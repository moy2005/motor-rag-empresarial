"""Etiquetas de plantilla de la interfaz.

La cita va como etiqueta y no como componente de django-cotton porque vive
dentro de un párrafo: cotton añade saltos de línea que se verían como espacios.
"""

from django import template
from django.utils.html import format_html
from django.utils.safestring import SafeString, mark_safe

register = template.Library()


@register.simple_tag
def cite(
    n: int, url: str, title: str = "", current: bool = False, target: str = "#visor"
) -> SafeString:
    label = f"Fuente {n}: {title}" if title else f"Fuente {n}"
    return format_html(
        '<a class="cite" href="{url}" hx-get="{url}" hx-target="{target}" '
        'hx-swap="outerHTML show:#pasaje:top" aria-label="{label}" '
        'data-cite="{n}"{current}>{n}</a>',
        url=url,
        target=target,
        label=label,
        n=n,
        current=mark_safe(' aria-current="true"') if current else "",
    )
