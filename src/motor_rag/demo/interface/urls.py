from django.urls import path

from motor_rag.demo.interface import views

app_name = "demo"

urlpatterns = [path("demo/entrar/", views.enter, name="enter")]
