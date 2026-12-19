import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

from motor_rag.chat.interface.routing import (  # noqa: E402
    websocket_urlpatterns as chat_urlpatterns,
)
from motor_rag.ingestion.interface.routing import (  # noqa: E402
    websocket_urlpatterns as ingestion_urlpatterns,
)

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(
            AuthMiddlewareStack(URLRouter([*chat_urlpatterns, *ingestion_urlpatterns]))
        ),
    }
)
