from django.urls import path

from motor_rag.insights.interface import views

app_name = "insights"

urlpatterns = [
    path("gestion/bitacora/", views.audit_log_page, name="audit_log"),
    path("gestion/bitacora.csv", views.audit_log_csv, name="audit_log_csv"),
    path("gestion/uso/", views.usage_page, name="usage"),
    path("gestion/calidad/", views.quality_page, name="quality"),
    path("gestion/calidad/neurona/", views.quality_retrain, name="quality_retrain"),
    path("gestion/operacion/", views.operation_page, name="operation"),
    path("gestion/operacion/reintentar/", views.operation_retry, name="operation_retry"),
    path("gestion/operacion/modelo/", views.operation_model_prepare, name="operation_model"),
    path(
        "gestion/operacion/modelo/cambiar/",
        views.operation_model_switch,
        name="operation_model_switch",
    ),
]
