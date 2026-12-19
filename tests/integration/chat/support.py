"""Personas del corpus de evaluación, para preguntar como ellas."""

from uuid import UUID

from django.test import Client

from motor_rag.identity.models import User
from tests.integration.library.support import PASSWORD, logged


def user_id(key: str) -> UUID:
    return User.objects.get(email=f"{key}@evaluacion.test").id


def login(key: str) -> Client:
    user = User.objects.get(email=f"{key}@evaluacion.test")
    user.set_password(PASSWORD)
    user.save()
    return logged(user.email)
