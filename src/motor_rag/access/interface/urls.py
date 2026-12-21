from django.urls import path

from motor_rag.access.interface import views

app_name = "access"

urlpatterns = [
    path("gestion/departamentos/", views.departments, name="departments"),
    path("gestion/departamentos/<uuid:department_id>/", views.department, name="department"),
    path("gestion/departamentos/<uuid:department_id>/renombrar/", views.rename, name="rename"),
    path("gestion/departamentos/<uuid:department_id>/archivar/", views.archive, name="archive"),
    path("gestion/departamentos/<uuid:department_id>/reglas/", views.rules, name="rules"),
    path(
        "gestion/departamentos/<uuid:department_id>/miembros/<uuid:user_id>/rol/",
        views.change_role,
        name="change_role",
    ),
    path(
        "gestion/departamentos/<uuid:department_id>/miembros/<uuid:user_id>/quitar/",
        views.remove,
        name="remove",
    ),
]
