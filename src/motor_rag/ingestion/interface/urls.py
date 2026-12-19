from django.urls import path

from motor_rag.ingestion.interface import views

app_name = "ingestion"

urlpatterns = [
    path("paginas/<uuid:version_id>/<int:number>.png", views.page_png, name="page_image"),
]
