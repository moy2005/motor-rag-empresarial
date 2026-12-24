from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView

from motor_rag.shared.interface import health

handler403 = "motor_rag.shared.interface.errors.forbidden"
handler404 = "motor_rag.shared.interface.errors.not_found"
handler500 = "motor_rag.shared.interface.errors.server_error"

urlpatterns = [
    path("health/live", health.live, name="health-live"),
    path("health/ready", health.ready, name="health-ready"),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("api/v1/", include([])),
    path("", include("motor_rag.identity.interface.urls")),
    path("", include("motor_rag.access.interface.urls")),
    path("", include("motor_rag.library.interface.urls")),
    path("", include("motor_rag.ingestion.interface.urls")),
    path("", include("motor_rag.retrieval.interface.urls")),
    path("", include("motor_rag.chat.interface.urls")),
    path("", include("motor_rag.insights.interface.urls")),
    path("", include("motor_rag.demo.interface.urls")),
    path("", RedirectView.as_view(pattern_name="chat:new"), name="home"),
]

if settings.DEBUG:
    urlpatterns += [
        path("admin/", admin.site.urls),
        # Prototipo de la fase 2 con datos ficticios; nunca en producción.
        path("dev/prototipo/", include("motor_rag.shared.interface.prototype.urls")),
    ]
