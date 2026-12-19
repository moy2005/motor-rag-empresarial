from django.urls import path

from motor_rag.chat.interface import views

app_name = "chat"

urlpatterns = [
    path("preguntar/", views.new_conversation, name="new"),
    path("preguntar/cita/<uuid:message_id>/<int:marker>/", views.citation_page, name="citation"),
    path("preguntar/escrita/<uuid:question_id>/", views.write_answer, name="write"),
    path("preguntar/voto/<uuid:message_id>/", views.vote_answer, name="vote"),
    path("preguntar/<uuid:conversation_id>/", views.conversation_page, name="conversation"),
]
