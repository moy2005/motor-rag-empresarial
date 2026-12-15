from django.contrib.auth.backends import ModelBackend


class EmailBackend(ModelBackend):
    """Inicio de sesión por correo, sin distinguir mayúsculas.

    El correo se normaliza en `UserManager.get_by_natural_key`.
    """
