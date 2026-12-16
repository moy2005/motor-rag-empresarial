from django.urls import path

from motor_rag.library.interface import document_views, views

app_name = "library"

urlpatterns = [
    path("biblioteca/", views.index, name="index"),
    path("biblioteca/subir/", views.upload, name="upload"),
    path("biblioteca/lote/", views.batch, name="batch"),
    path("biblioteca/<uuid:document_id>/", document_views.document, name="document"),
    path("biblioteca/<uuid:document_id>/version/", document_views.new_version, name="version"),
    path("biblioteca/<uuid:document_id>/datos/", document_views.details, name="details"),
    path(
        "biblioteca/<uuid:document_id>/visibilidad/",
        document_views.visibility,
        name="visibility",
    ),
    path("biblioteca/<uuid:document_id>/accesos/", document_views.grant, name="grant"),
    path(
        "biblioteca/<uuid:document_id>/accesos/<uuid:grant_id>/quitar/",
        document_views.revoke,
        name="revoke",
    ),
    path("biblioteca/<uuid:document_id>/archivar/", document_views.archive, name="archive"),
    path("biblioteca/<uuid:document_id>/restaurar/", document_views.restore, name="restore"),
    path("biblioteca/<uuid:document_id>/eliminar/", document_views.purge, name="purge"),
    path("biblioteca/<uuid:document_id>/descargar/", document_views.download, name="download"),
    path(
        "biblioteca/<uuid:document_id>/versiones/<int:number>/reintentar/",
        document_views.retry,
        name="retry",
    ),
    path(
        "biblioteca/<uuid:document_id>/versiones/<int:number>/descargar/",
        document_views.download,
        name="download_version",
    ),
]
