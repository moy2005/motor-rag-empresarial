"""Prototipo navegable de la fase 2: solo con DEBUG y con datos ficticios.

Sirve para revisar el sistema de diseño con contenido realista antes de
conectar la lógica real. Se retira cuando las pantallas reales existan.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from django.conf import settings
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from motor_rag.shared.interface.prototype import data

CHAT_STATES = {
    "respuesta": "Respuesta con citas",
    "escribiendo": "Escribiendo",
    "sin-evidencia": "Sin evidencia",
    "revocada": "Fuente revocada",
    "interrumpida": "Interrumpida",
    "cuota": "Cuota agotada",
    "vacia": "Conversación nueva",
}

REVIEWED_KEY = "prototipo_revisadas"


@dataclass(frozen=True, slots=True)
class Paragraph:
    before: str
    evidence: str
    after: str


def _paragraphs(page: data.Page, *, highlight: bool) -> list[Paragraph]:
    result = []
    for text in page.paragraphs:
        if highlight and page.evidence and page.evidence in text:
            before, _, after = text.partition(page.evidence)
            result.append(Paragraph(before, page.evidence, after))
        else:
            result.append(Paragraph(text, "", ""))
    return result


def _base(active: str, *, quota_left: int = 38) -> dict[str, Any]:
    total = 100
    tone = "empty" if quota_left == 0 else "low" if quota_left < 15 else ""
    return {
        "demo": True,
        "active": active,
        "person": data.PERSON,
        "nav": {
            "chat": reverse("prototype:chat"),
            "buscar": reverse("prototype:pending", args=["buscar"]),
            "biblioteca": reverse("prototype:library"),
            "departamento": reverse("prototype:pending", args=["departamento"]),
        },
        "quota": {
            "left": quota_left,
            "total": total,
            "tone": tone,
            "label": f"Te quedan {quota_left} preguntas hoy"
            if quota_left
            else "Sin preguntas por hoy",
            "detail": "Se renuevan a las 18:00",
        },
    }


def _reviewed(request: HttpRequest) -> set[int]:
    return set(request.session.get(REVIEWED_KEY, []))


def _source_rows(
    request: HttpRequest, *, current: int | None, revoked: set[int]
) -> list[dict[str, Any]]:
    reviewed = _reviewed(request)
    rows = []
    for s in data.SOURCES:
        doc = data.BY_FOLIO[s.folio]
        rows.append(
            {
                "n": s.n,
                "title": doc.title,
                "meta": f"Página {s.page} · {s.loc} · {doc.department}",
                "url": reverse("prototype:viewer", args=[s.n]),
                "current": s.n == current,
                "reviewed": s.n in reviewed,
                "revoked": s.n in revoked,
            }
        )
    return rows


def _viewer_context(n: int, *, page_number: int | None, as_text: bool) -> dict[str, Any]:
    source = next((s for s in data.SOURCES if s.n == n), None)
    if source is None:
        raise Http404
    doc = data.BY_FOLIO[source.folio]
    number = page_number or source.page
    page = doc.content.get(number)
    if page is None:
        raise Http404
    numbers = sorted(doc.content)
    index = numbers.index(number)
    url = reverse("prototype:viewer", args=[n])
    return {
        "n": n,
        "doc": doc,
        "page": page,
        "loc": source.loc,
        "is_cited_page": number == source.page,
        "paragraphs": _paragraphs(page, highlight=number == source.page),
        "as_text": as_text,
        "prev_url": f"{url}?pagina={numbers[index - 1]}" if index > 0 else "",
        "next_url": f"{url}?pagina={numbers[index + 1]}" if index < len(numbers) - 1 else "",
        "toggle_url": f"{url}?pagina={number}{'' if as_text else '&texto=1'}",
    }


@require_GET
def chat(request: HttpRequest) -> HttpResponse:
    state = request.GET.get("estado", "respuesta")
    if state not in CHAT_STATES:
        state = "respuesta"
    ctx = _base("chat", quota_left=0 if state == "cuota" else 38)
    revoked = {2} if state == "revocada" else set()
    open_n = 1 if state in {"respuesta", "revocada"} else None
    if open_n:
        reviewed = _reviewed(request) | {open_n}
        request.session[REVIEWED_KEY] = sorted(reviewed)
        ctx["viewer"] = _viewer_context(open_n, page_number=None, as_text=False)
    ctx.update(
        {
            "state": state,
            "state_label": CHAT_STATES[state],
            "states": [
                (key, label, f"{reverse('prototype:chat')}?estado={key}")
                for key, label in CHAT_STATES.items()
            ],
            "sources": _source_rows(request, current=open_n, revoked=revoked),
            "history": data.HISTORY,
            "scopes": [
                ("rh-general", "RH y General"),
                ("todos", "Todos mis departamentos"),
                ("rh", "Solo RH"),
            ],
        }
    )
    return render(request, "prototype/chat.html", ctx)


@require_GET
def viewer(request: HttpRequest, n: int) -> HttpResponse:
    raw_page = request.GET.get("pagina", "")
    page_number = int(raw_page) if raw_page.isdigit() else None
    ctx = _viewer_context(n, page_number=page_number, as_text=request.GET.get("texto") == "1")
    reviewed = _reviewed(request) | {n}
    request.session[REVIEWED_KEY] = sorted(reviewed)
    ctx["open"] = True
    ctx["oob_sources"] = _source_rows(request, current=n, revoked=set())
    return render(request, "prototype/_viewer.html", ctx)


@require_POST
def ask(request: HttpRequest) -> HttpResponse:
    question = request.POST.get("pregunta", "").strip()[:2000]
    if not question:
        return render(request, "prototype/_ask_error.html", status=422)
    return render(
        request,
        "prototype/_exchange_no_evidence.html",
        {"question": question, "person": data.PERSON},
    )


def _row(doc: data.Document) -> dict[str, Any]:
    tone, label = data.STATUS[doc.status]
    return {
        "doc": doc,
        "tone": tone,
        "status": label,
        "visibility": data.VISIBILITY[doc.visibility],
    }


@require_GET
def library(request: HttpRequest) -> HttpResponse:
    q = request.GET.get("q", "").strip()
    department = request.GET.get("departamento", "")
    status = request.GET.get("estado", "")
    docs = [
        d
        for d in data.DOCUMENTS
        if (not q or q.lower() in f"{d.folio} {d.title}".lower())
        and (not department or d.department == department)
        and (not status or d.status == status)
    ]
    ctx = _base("biblioteca")
    ctx.update(
        {
            "documents": [_row(d) for d in docs],
            "total": len(data.DOCUMENTS),
            "q": q,
            "department": department,
            "status": status,
            "department_options": [("", "Todos"), *[(d, d) for d in data.DEPARTMENTS]],
            "status_options": [("", "Todos"), *[(k, v[1]) for k, v in data.STATUS.items()]],
        }
    )
    template = (
        "prototype/_library_results.html"
        if request.headers.get("HX-Request")
        else "prototype/library.html"
    )
    return render(request, template, ctx)


@require_GET
def document(request: HttpRequest, folio: str) -> HttpResponse:
    doc = data.BY_FOLIO.get(folio)
    if doc is None:
        raise Http404
    tab = request.GET.get("tab", "vista")
    if tab not in {"vista", "versiones", "accesos", "procesamiento"}:
        tab = "vista"
    numbers = sorted(doc.content)
    raw_page = request.GET.get("pagina", "")
    number = (
        int(raw_page)
        if raw_page.isdigit() and int(raw_page) in doc.content
        else (numbers[0] if numbers else 0)
    )
    base_url = reverse("prototype:document", args=[folio])
    ctx = _base("biblioteca")
    ctx.update(
        {
            "doc": doc,
            "tab": tab,
            "base_url": base_url,
            "row": _row(doc),
            "versions": data.VERSIONS,
            "access": data.ACCESS,
            "processing": data.PROCESSING,
        }
    )
    if number:
        index = numbers.index(number)
        ctx.update(
            {
                "page": doc.content[number],
                "paragraphs": _paragraphs(doc.content[number], highlight=False),
                "prev_url": f"{base_url}?pagina={numbers[index - 1]}" if index > 0 else "",
                "next_url": f"{base_url}?pagina={numbers[index + 1]}"
                if index < len(numbers) - 1
                else "",
            }
        )
    return render(request, "prototype/document.html", ctx)


PENDING = {
    "buscar": ("Buscar", "La búsqueda directa en documentos llega en la fase 5."),
    "departamento": ("Mi departamento", "La gestión de miembros y accesos llega en la fase 3."),
    "contrasena": ("Recuperar contraseña", "La recuperación de contraseña llega en la fase 3."),
}


@require_http_methods(["GET", "POST"])
def login(request: HttpRequest) -> HttpResponse:
    """Portada con inicio de sesión. En el prototipo no valida cuentas ni guarda nada."""
    errors: dict[str, str] = {}
    email = ""
    if request.method == "POST":
        email = request.POST.get("correo", "").strip()
        if not email:
            errors["correo"] = "Escribe tu correo de trabajo."
        if not request.POST.get("contrasena"):
            errors["contrasena"] = "Escribe tu contraseña."
        if not errors:
            return redirect("prototype:chat")
    ctx = {
        "demo": True,
        "email": email,
        "errors": errors,
        "recover_url": reverse("prototype:pending", args=["contrasena"]),
    }
    return render(request, "prototype/login.html", ctx, status=422 if errors else 200)


@require_GET
def pending(request: HttpRequest, name: str) -> HttpResponse:
    if name not in PENDING:
        raise Http404
    title, text = PENDING[name]
    ctx = _base(name)
    ctx.update({"title": title, "text": text})
    return render(request, "prototype/pending.html", ctx)


@require_GET
def catalog(request: HttpRequest) -> HttpResponse:
    ctx = _base("")
    ctx.update(
        {
            "colors": [
                ("canvas", "Fondo (papel)"),
                ("surface", "Superficie (hoja)"),
                ("panel", "Panel"),
                ("line", "Filete"),
                ("control", "Borde de control"),
                ("ink", "Tinta"),
                ("ink-2", "Tinta secundaria"),
                ("rail", "Barra lateral"),
                ("accent", "Citas"),
                ("evidence", "Evidencia (marcatextos)"),
                ("ok", "Éxito"),
                ("warn", "Advertencia"),
                ("err", "Error"),
                ("info", "Información"),
            ],
            "icons": [
                "check",
                "alert",
                "error",
                "info",
                "search",
                "upload",
                "download",
                "file",
                "text",
                "copy",
                "prev",
                "next",
                "send",
                "menu",
                "close",
                "clock",
                "lock",
                "user",
                "theme",
                "sort",
                "thumb-up",
                "thumb-down",
            ],
            "sources": _source_rows(request, current=1, revoked={2}),
            "status_map": data.STATUS,
            "department_options": [("", "Todos"), *[(d, d) for d in data.DEPARTMENTS]],
        }
    )
    return render(request, "prototype/catalog.html", ctx)


@require_GET
def axe(_request: HttpRequest) -> FileResponse:
    """axe-core para revisar accesibilidad desde el navegador; solo en desarrollo."""
    path = Path(settings.BASE_DIR) / "tests" / "a11y" / "axe-4.14.1.min.js"
    return FileResponse(path.open("rb"), content_type="text/javascript")
