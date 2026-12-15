from django.urls import path

from motor_rag.shared.interface.prototype import views

app_name = "prototype"

urlpatterns = [
    path("", views.chat, name="chat"),
    path("visor/<int:n>/", views.viewer, name="viewer"),
    path("preguntar/", views.ask, name="ask"),
    path("biblioteca/", views.library, name="library"),
    path("biblioteca/<str:folio>/", views.document, name="document"),
    path("pendiente/<str:name>/", views.pending, name="pending"),
    path("entrar/", views.login, name="login"),
    path("catalogo/", views.catalog, name="catalog"),
    path("axe.js", views.axe, name="axe"),
]
