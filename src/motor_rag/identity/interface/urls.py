from django.urls import path

from motor_rag.identity.interface import views

app_name = "identity"

urlpatterns = [
    path("entrar/", views.sign_in, name="login"),
    path("entrar/verificacion/", views.second_factor, name="second_factor"),
    path("salir/", views.sign_out, name="logout"),
    path("recuperar/", views.forgot_password, name="forgot"),
    path("recuperar/<str:uidb64>/<str:token>/", views.reset_password, name="reset"),
    path("invitacion/<str:token>/", views.accept_invitation, name="invitation"),
    path("cuenta/seguridad/", views.security, name="security"),
    path("cuenta/contrasena/", views.change_password, name="change_password"),
    path("cuenta/sesiones/<uuid:public_id>/cerrar/", views.revoke_session, name="revoke_session"),
    path("cuenta/sesiones/cerrar-otras/", views.revoke_other_sessions, name="revoke_others"),
    path("cuenta/verificacion/activar/", views.enable_second_factor, name="enable_2fa"),
    path("cuenta/verificacion/desactivar/", views.disable_second_factor, name="disable_2fa"),
    path("cuenta/verificacion/codigos/", views.regenerate_codes, name="regenerate_codes"),
]
