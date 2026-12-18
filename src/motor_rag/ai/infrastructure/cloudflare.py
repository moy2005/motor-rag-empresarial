"""bge-m3 en Cloudflare Workers AI (ADR 0003 y 0011)."""

import http.client
import json
import urllib.error
import urllib.request
from typing import Any, cast

from motor_rag.ai.domain.embeddings import (
    AINotConfiguredError,
    AIQuotaExceededError,
    AIResponseError,
    AIUnavailableError,
    EmbeddingModel,
    check_vectors,
)

API = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
BGE_M3 = EmbeddingModel("cloudflare", "@cf/baai/bge-m3")
# Código de Cloudflare cuando se acaban las 10,000 neuronas gratuitas del día.
DAILY_QUOTA_CODE = 4006
TIMEOUT_SECONDS = 60


class CloudflareEmbeddings:
    model = BGE_M3
    batch_size = 32

    def __init__(self, account_id: str, api_token: str) -> None:
        self._account = account_id
        self._token = api_token

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not (self._account and self._token):
            raise AINotConfiguredError("CLOUDFLARE_ACCOUNT_ID y CLOUDFLARE_API_TOKEN")
        body = self._post({"text": texts})
        try:
            vectors = cast(list[list[float]], body["result"]["data"])
        except (KeyError, TypeError) as error:
            raise AIResponseError("respuesta sin vectores") from error
        check_vectors(vectors, len(texts), self.model)
        return vectors

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(  # noqa: S310 (URL fija de Cloudflare)
            API.format(account=self._account, model=self.model.name),
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                return cast(dict[str, Any], json.load(response))
        except urllib.error.HTTPError as error:
            raise classify(error.code, error.read()) from None
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.HTTPException,  # p. ej. la conexión se cortó a mitad de la respuesta
        ) as error:
            raise AIUnavailableError(
                f"Cloudflare no respondió completo: {type(error).__name__}"
            ) from None
        except ValueError:
            raise AIResponseError("respuesta que no es JSON") from None


def classify(status: int, body: bytes) -> Exception:
    """Traduce una respuesta de error de Cloudflare. Nunca incluye el token."""
    try:
        codes = {e.get("code") for e in json.loads(body).get("errors", [])}
    except (ValueError, AttributeError):
        codes = set()
    if DAILY_QUOTA_CODE in codes:
        return AIQuotaExceededError("cuota diaria agotada")
    if status in (401, 403):
        return AINotConfiguredError(f"Cloudflare rechazó las credenciales ({status})")
    if status == 429 or status >= 500:
        return AIUnavailableError(f"Cloudflare respondió {status}")
    return AIResponseError(f"Cloudflare respondió {status}")
