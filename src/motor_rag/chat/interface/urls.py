from django.urls import path

from motor_rag.chat.interface import views

app_name = "chat"

urlpatterns = [
    path("preguntar/", views.new_conversation, name="new"),
    path("preguntar/<uuid:conversation_id>/", views.conversation_page, name="conversation"),
]
