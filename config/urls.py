from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

from motor_rag.shared.interface import health

urlpatterns = [
    path("health/live", health.live, name="health-live"),
    path("health/ready", health.ready, name="health-ready"),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("api/v1/", include([])),
]

if settings.DEBUG:
    urlpatterns += [
        path("admin/", admin.site.urls),
        # Prototipo de la fase 2 con datos ficticios; nunca en producción.
        path("dev/prototipo/", include("motor_rag.shared.interface.prototype.urls")),
    ]
