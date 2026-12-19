from django.urls import path

from motor_rag.retrieval.interface import views

app_name = "retrieval"

urlpatterns = [
    path("buscar/", views.search_page, name="search"),
    path("buscar/voto/", views.vote_search, name="vote"),
]
