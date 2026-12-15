"""Sesiones en base de datos con la persona, la IP y el navegador (ADR 0006)."""

from typing import Any

from asgiref.sync import sync_to_async
from django.contrib.sessions.backends.base import CreateError, UpdateError
from django.contrib.sessions.backends.db import SessionStore as DbSessionStore
from django.db import DatabaseError, IntegrityError, router, transaction

from motor_rag.identity.infrastructure.models import UserSession

# Claves que la vista de inicio de sesión guarda en la sesión para copiarlas a columnas.
IP_KEY = "_client_ip"
USER_AGENT_KEY = "_client_user_agent"
# Columnas que se actualizan en cada guardado; `public_id` y `created_at` no cambian.
UPDATE_FIELDS = ["session_data", "expire_date", "user", "ip", "user_agent"]


class SessionStore(DbSessionStore):
    @classmethod
    def get_model_class(cls) -> type[UserSession]:
        return UserSession

    def create_model_instance(self, data: dict[str, Any]) -> UserSession:
        session = super().create_model_instance(data)
        assert isinstance(session, UserSession)  # noqa: S101
        session.user_id = data.get("_auth_user_id")
        session.ip = data.get(IP_KEY)
        session.user_agent = (data.get(USER_AGENT_KEY) or "")[:200]
        return session

    def save(self, must_create: bool = False) -> None:
        # Igual que el original de Django, pero sin reescribir `public_id` ni `created_at`.
        if self.session_key is None:
            return self.create()
        data = self._get_session(no_load=must_create)  # type: ignore[attr-defined]
        session = self.create_model_instance(data)
        using = router.db_for_write(UserSession, instance=session)
        try:
            with transaction.atomic(using=using):
                if must_create:
                    session.save(force_insert=True, using=using)
                else:
                    session.save(force_update=True, update_fields=UPDATE_FIELDS, using=using)
        except IntegrityError as error:
            if must_create:
                raise CreateError from error
            raise
        except DatabaseError as error:
            if not must_create:
                raise UpdateError from error
            raise
        return None

    async def asave(self, must_create: bool = False) -> None:
        await sync_to_async(self.save)(must_create)
