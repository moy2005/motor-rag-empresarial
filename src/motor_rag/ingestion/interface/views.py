"""La imagen de una página, con el permiso revisado en cada petición."""

from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.views.decorators.http import require_GET

from motor_rag.ingestion.api import PageImageUnavailableError, page_image


@login_required
@require_GET
def page_png(request: HttpRequest, version_id: UUID, number: int) -> HttpResponse:
    user_id = request.user.pk
    if not isinstance(user_id, UUID):
        raise Http404
    try:
        image = page_image(user_id, version_id, number)
    except PageImageUnavailableError:
        return HttpResponse(status=503)
    if image is None:
        raise Http404
    response = HttpResponse(image, content_type="image/png")
    response["Content-Security-Policy"] = "default-src 'none'"
    # Es contenido: no queda en la caché del navegador ni de un intermediario.
    response["Cache-Control"] = "private, no-store"
    return response
