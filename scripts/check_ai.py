"""Comprueba la conexión con Cloudflare Workers AI. Gasta una parte mínima de la cuota.

Uso: python scripts/check_ai.py
"""

import json
import math
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, cast

EMBEDDING_MODEL = "@cf/baai/bge-m3"
CHAT_MODELS = (
    "@cf/google/gemma-4-26b-a4b-it",
    "@cf/zai-org/glm-4.7-flash",
    "@cf/openai/gpt-oss-20b",
    "@cf/meta/llama-3.1-8b-instruct-fp8-fast",
)

PASSAGES = [
    "El personal con tres años de antigüedad tiene derecho a 16 días de vacaciones al año.",
    "El formulario MX-409 se usa para solicitar viáticos.",
    "La puerta principal se cierra a las 20:00 horas.",
]
SYSTEM = (
    "Responde en español y en una sola oración, usando únicamente los fragmentos numerados. "
    "Cita el fragmento así: [1]. Si no contienen la respuesta, contesta exactamente: "
    "No encontré esa información."
)


def load_env() -> dict[str, str]:
    path = Path(__file__).resolve().parent.parent / ".env"
    pairs = (
        line.split("=", 1)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    return {key.strip(): value.strip().strip("\"'") for key, value in pairs}


def call(env: dict[str, str], path: str, payload: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{env['CLOUDFLARE_ACCOUNT_ID']}/ai/{path}",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {env['CLOUDFLARE_API_TOKEN']}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return cast(dict[str, Any], json.load(response))


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True)) / (math.hypot(*a) * math.hypot(*b))


def ask(env: dict[str, str], model: str, context: str, question: str) -> None:
    start = time.perf_counter()
    answer = call(
        env,
        "v1/chat/completions",
        {
            "model": model,
            "max_tokens": 1500,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Fragmentos:\n{context}\n\nPregunta: {question}"},
            ],
        },
    )
    elapsed = time.perf_counter() - start
    usage = answer.get("usage", {})
    print(f"  P: {question}")
    print(f"  R: {answer['choices'][0]['message']['content']}")
    print(
        f"     {elapsed:.1f} s, {usage.get('prompt_tokens')} tokens leídos, "
        f"{usage.get('completion_tokens')} escritos"
    )


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    env = load_env()
    missing = [k for k in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN") if not env.get(k)]
    if missing:
        print("Faltan valores en .env:", ", ".join(missing))
        return 1

    try:
        question = "¿Cuánto descanso me toca si llevo 3 años en la empresa?"
        result = call(env, f"run/{EMBEDDING_MODEL}", {"text": [question, *PASSAGES]})["result"]
        query, *vectors = result["data"]
        print(f"Embeddings: {len(query)} dimensiones")
        for text, vector in zip(PASSAGES, vectors, strict=True):
            print(f"  {cosine(query, vector):.3f}  {text}")

        context = "\n".join(f"[{i}] {text}" for i, text in enumerate(PASSAGES, 1))
        for model in CHAT_MODELS:
            print(f"\n{model}")
            try:
                ask(env, model, context, question)
                ask(env, model, context, "¿Se permiten mascotas en la oficina?")
            except urllib.error.HTTPError as error:
                print(
                    f"  No disponible ({error.code}): {error.read().decode(errors='replace')[:200]}"
                )
    except urllib.error.HTTPError as error:
        print(f"Cloudflare respondió {error.code}: {error.read().decode(errors='replace')[:400]}")
        return 1
    except urllib.error.URLError as error:
        print(f"Sin conexión con Cloudflare: {error.reason}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
