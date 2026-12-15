from django.urls import include, path

urlpatterns = [path("dev/prototipo/", include("motor_rag.shared.interface.prototype.urls"))]
