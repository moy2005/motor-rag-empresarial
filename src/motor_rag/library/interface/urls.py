from django.urls import path

from motor_rag.library.interface import views

app_name = "library"

urlpatterns = [
    path("biblioteca/", views.index, name="index"),
    path("biblioteca/subir/", views.upload, name="upload"),
]
