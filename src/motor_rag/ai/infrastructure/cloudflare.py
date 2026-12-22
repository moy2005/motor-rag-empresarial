"""bge-m3 y gpt-oss-20b en Cloudflare Workers AI (ADR 0003 y 0011)."""

import http.client
import json
import urllib.error
import urllib.request
from typing import Any, cast

from motor_rag.ai.domain.chat import ChatModel, ChatRequest, FinishReason, Usage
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
# Multilingüe, 1024 dimensiones como bge-m3: se puede cambiar sin tocar las tablas (ADR 0032).
QWEN3_EMBEDDING = EmbeddingModel("cloudflare", "@cf/qwen/qwen3-embedding-0.6b")
GPT_OSS_20B = ChatModel("cloudflare", "@cf/openai/gpt-oss-20b", 18_182, 27_273)
# Código de Cloudflare cuando se acaban las 10,000 neuronas gratuitas del día.
DAILY_QUOTA_CODE = 4006
TIMEOUT_SECONDS = 60  # sin nadie esperando, como en la ingesta
NETWORK_ERRORS = (
    urllib.error.URLError,
    TimeoutError,
    ConnectionError,
    http.client.HTTPException,  # p. ej. la conexión se cortó a mitad de la respuesta
)


def _cut(error: Exception) -> AIUnavailableError:
    return AIUnavailableError(f"Cloudflare no respondió completo: {type(error).__name__}")


def _request(
    account: str, token: str, model: str, payload: dict[str, Any]
) -> urllib.request.Request:
    if not (account and token):
        raise AINotConfiguredError("CLOUDFLARE_ACCOUNT_ID y CLOUDFLARE_API_TOKEN")
    return urllib.request.Request(  # noqa: S310 (URL fija de Cloudflare)
        API.format(account=account, model=model),
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )


class CloudflareEmbeddings:
    batch_size = 32

    def __init__(
        self,
        account_id: str,
        api_token: str,
        model: EmbeddingModel = BGE_M3,
        timeout: int = TIMEOUT_SECONDS,
    ) -> None:
        self._account = account_id
        self._token = api_token
        self.model = model
        self._timeout = timeout

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self.embed_metered(texts)[0]

    def embed_metered(self, texts: list[str]) -> tuple[list[list[float]], Usage]:
        if not texts:
            return [], Usage()
        request = _request(self._account, self._token, self.model.name, {"text": texts})
        body = self._read(request)
        try:
            vectors = cast(list[list[float]], body["result"]["data"])
        except (KeyError, TypeError) as error:
            raise AIResponseError("respuesta sin vectores") from error
        check_vectors(vectors, len(texts), self.model)
        return vectors, embedding_usage(body)

    def _read(self, request: urllib.request.Request) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:  # noqa: S310
                return cast(dict[str, Any], json.load(response))
        except urllib.error.HTTPError as error:
            raise classify(error.code, error.read()) from None
        except NETWORK_ERRORS as error:
            raise _cut(error) from None
        except ValueError:
            raise AIResponseError("respuesta que no es JSON") from None


class CloudflareStream:
    """Lee los eventos SSE. Cada uno trae lo que gastó; el último, el total."""

    def __init__(self, response: http.client.HTTPResponse) -> None:
        self._response = response
        self._total: Usage | None = None
        self._partial = Usage()
        self.finish_reason: FinishReason | None = None

    @property
    def usage(self) -> Usage:
        return self._total or self._partial

    def __iter__(self) -> "CloudflareStream":
        return self

    def __next__(self) -> str:
        try:
            for raw in self._response:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line.removeprefix("data:").strip()
                if data == "[DONE]":
                    break
                return self._event(data)
        except (*NETWORK_ERRORS, OSError) as error:
            raise _cut(error) from None
        self.close()
        if self.finish_reason is None:
            raise AIUnavailableError("Cloudflare cortó la respuesta")
        raise StopIteration

    def _event(self, data: str) -> str:
        try:
            event = json.loads(data)
            self._count(event.get("usage") or {})
            choices = event.get("choices") or []
            if not choices:
                return ""
            reason = choices[0].get("finish_reason")
            if reason:
                known = {r.value for r in FinishReason}
                self.finish_reason = FinishReason(reason) if reason in known else FinishReason.OTHER
            return str((choices[0].get("delta") or {}).get("content") or "")
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            raise AIResponseError("pedazo de respuesta ilegible") from None

    def _count(self, usage: dict[str, Any]) -> None:
        read = int(usage.get("prompt_tokens") or 0)
        written = int(usage.get("completion_tokens") or 0)
        neurons = float(usage.get("neurons") or 0.0)
        if read and written:
            self._total = Usage(read, written, neurons)
            return
        self._partial = Usage(
            self._partial.input_tokens + read,
            self._partial.output_tokens + written,
            self._partial.neurons + neurons,
        )

    def close(self) -> None:
        self._response.close()


class CloudflareChat:
    model = GPT_OSS_20B

    def __init__(self, account_id: str, api_token: str) -> None:
        self._account = account_id
        self._token = api_token

    def stream(self, request: ChatRequest) -> CloudflareStream:
        payload = {
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "reasoning_effort": "low",
            "stream": True,
        }
        http_request = _request(self._account, self._token, self.model.name, payload)
        try:
            response = urllib.request.urlopen(http_request, timeout=request.timeout)  # noqa: S310
        except urllib.error.HTTPError as error:
            raise classify(error.code, error.read()) from None
        except NETWORK_ERRORS as error:
            raise _cut(error) from None
        return CloudflareStream(response)


def embedding_usage(body: dict[str, Any]) -> Usage:
    """Lo que cobró Cloudflare por los vectores, en `result.meta`. Sin ese dato, cero: los
    vectores sirven igual, y no se inventa un gasto."""
    meta = (body.get("result") or {}).get("meta") or {}
    try:
        tokens = int(meta.get("cost_metric_value_1") or 0)
        neurons = float(meta.get("neurons") or 0.0)
    except (TypeError, ValueError, AttributeError):
        return Usage()
    return Usage(input_tokens=max(tokens, 0), neurons=max(neurons, 0.0))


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
