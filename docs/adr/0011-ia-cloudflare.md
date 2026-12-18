# 0011. Cloudflare Workers AI desde el desarrollo

**Estado:** aceptada · **Fecha:** 2026-12-14

## Contexto

El presupuesto es de $0, y la versión publicada usará Cloudflare. Mantener otra IA en local ocupa unos 10 GB y puede dar respuestas distintas a las de producción.

## Decisión

Usar Cloudflare Workers AI en desarrollo y en línea, tras los puertos `LLMProvider` y `EmbeddingProvider`. Las pruebas automáticas usan un adaptador simulado y determinista.

## Primera prueba (14/12/2026)

`bge-m3` entregó 1024 dimensiones y ordenó primero el fragmento correcto, aunque la pregunta usaba otras palabras. Modelos de chat, con una pregunta con respuesta y otra sin ella:

| Modelo | Resultado | Tiempo |
|---|---|---|
| `gpt-oss-20b` | Correcto, con cita y abstención | 1 s |
| `gemma-4-26b-a4b-it` | Correcto, pero razona mucho antes de responder | 7 a 26 s |
| `glm-4.7-flash` | Correcto, pero razona mucho antes de responder | 3 a 11 s |
| `llama-3.1-8b-instruct-fp8-fast` | Solo devolvió la cita, sin la respuesta | < 1 s |
| `qwen3-30b-a3b-fp8` | Retirado por Cloudflare el 20/11/2026 | - |

Se usa `gpt-oss-20b` de forma provisional. Son solo dos preguntas: la elección definitiva se hace en la fase 6. Se repite con `python scripts/check_ai.py`.

## Confirmación (fase 6, 17/12/2026)

Se confirma `gpt-oss-20b`. Con 9 preguntas del corpus y sus 5 mejores pasajes respondió bien todas: 6 con cita y 3 abstenciones. Gasta unas 20 neuronas por pregunta, no 60: alcanza para unas 500 preguntas de chat al día. Necesita `max_tokens` de al menos 1024, porque su razonamiento usa el mismo espacio; con razonamiento «low» tarda alrededor de 1 s. `qwen3-30b-a3b-fp8` ya no existe y `glm-5.3-flash` exige el plan de pago. Detalle en `docs/evaluacion/fase-6.md`.

## Alternativas

- **Ollama en desarrollo:** sin cuota ni internet, pero con otro modelo, más espacio y más memoria. Queda como adaptador futuro para empresas que no permitan enviar datos fuera.
- **OpenAI:** de pago.

## Consecuencias

- Lo que se prueba es lo que se publica.
- Se necesita internet y una cuenta gratuita.
- Desarrollo y producción comparten 10,000 neuronas al día.
- Las preguntas y los fragmentos salen del equipo: solo documentos no confidenciales.
