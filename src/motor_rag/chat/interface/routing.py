from django.urls import path

from motor_rag.chat.interface.consumers import WrittenAnswerConsumer

websocket_urlpatterns = [
    path("ws/preguntar/<uuid:message_id>/", WrittenAnswerConsumer.as_asgi()),
]
