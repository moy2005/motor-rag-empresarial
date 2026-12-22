import os
import re

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
from django.conf import settings  # noqa: E402

from motor_rag.chat.interface.routing import (  # noqa: E402
    websocket_urlpatterns as chat_urlpatterns,
)
from motor_rag.identity.interface.asgi import has_session  # noqa: E402
from motor_rag.ingestion.interface.routing import (  # noqa: E402
    websocket_urlpatterns as ingestion_urlpatterns,
)
from motor_rag.shared.interface.body_limit import BodyLimit  # noqa: E402

# Las únicas rutas que reciben archivos.
UPLOAD_PATHS = re.compile(r"/biblioteca/(subir|[0-9a-f-]{36}/version)/")

application = ProtocolTypeRouter(
    {
        "http": BodyLimit(
            django_asgi_app,
            small=settings.MAX_REQUEST_BYTES,
            large=settings.MAX_UPLOAD_REQUEST_BYTES,
            large_paths=UPLOAD_PATHS,
            has_session=has_session,
        ),
        "websocket": AllowedHostsOriginValidator(
            AuthMiddlewareStack(URLRouter([*chat_urlpatterns, *ingestion_urlpatterns]))
        ),
    }
)
