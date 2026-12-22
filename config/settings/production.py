"""Producción. Rechaza arrancar con valores inseguros."""

from django.core.exceptions import ImproperlyConfigured

from config.settings.base import *  # noqa: F403
from config.settings.base import ALLOWED_HOSTS, ENV, SECRET_KEY

INSECURE_MARKERS = ("insecure", "local", "change", "prueba", "dev")
if len(SECRET_KEY) < 50 or any(marker in SECRET_KEY.lower() for marker in INSECURE_MARKERS):
    raise ImproperlyConfigured("DJANGO_SECRET_KEY debe ser aleatoria y de al menos 50 caracteres.")
if ENV.django_debug:
    raise ImproperlyConfigured("DJANGO_DEBUG debe ser false en producción.")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS no puede estar vacío en producción.")

DEBUG = False
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Render está detrás de Cloudflare, que siempre reescribe este encabezado (ADR 0035).
CLIENT_IP_HEADER = ENV.client_ip_header or "CF-Connecting-IP"
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^health/"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
