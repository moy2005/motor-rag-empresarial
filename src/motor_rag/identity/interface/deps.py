"""Raíz de composición: une los casos de uso con sus implementaciones."""

from django.conf import settings
from django.http import HttpRequest

from motor_rag.identity.application.ports import UrlBuilder
from motor_rag.identity.infrastructure.gateways import (
    DjangoAccounts,
    DjangoInvitations,
    DjangoMailer,
    DjangoPasswordResetLinks,
    DjangoSecondFactors,
    DjangoSessions,
)

accounts = DjangoAccounts()
invitations = DjangoInvitations()
mailer = DjangoMailer()
reset_links = DjangoPasswordResetLinks()
second_factors = DjangoSecondFactors()
sessions = DjangoSessions()


def url_builder(request: HttpRequest) -> UrlBuilder:
    return request.build_absolute_uri


def product_name() -> str:
    return str(settings.PRODUCT_DISPLAY_NAME)
