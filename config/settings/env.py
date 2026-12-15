"""Variables de entorno, validadas al arrancar.

Un valor faltante o inválido detiene el arranque con un mensaje claro, en vez de fallar
más tarde durante una petición.
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Env(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    django_secret_key: SecretStr = Field(min_length=1)
    django_debug: bool = False
    django_allowed_hosts: Annotated[list[str], NoDecode] = Field(default_factory=list)
    django_csrf_trusted_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    database_url: str
    redis_url: str | None = None
    job_dispatcher: Literal["celery", "embedded"] = "celery"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True
    cloudflare_account_id: str = ""
    cloudflare_api_token: SecretStr = SecretStr("")

    @field_validator("django_allowed_hosts", "django_csrf_trusted_origins", mode="before")
    @classmethod
    def split_commas(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache
def get_env() -> Env:
    return Env()  # type: ignore[call-arg]
