from django.urls import path

from motor_rag.ingestion.interface.consumers import DocumentProgressConsumer

websocket_urlpatterns = [
    path("ws/documentos/<uuid:document_id>/avance/", DocumentProgressConsumer.as_asgi()),
]
