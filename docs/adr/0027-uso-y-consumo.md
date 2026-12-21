# 0027. Uso y consumo: todo el gasto de Cloudflare queda anotado

**Estado:** aceptada · **Fecha:** 2026-12-20

## Contexto

La fase 8 pide un panel de uso y las neuronas gastadas al día por modelo. Hasta ahora `ai_call` solo anotaba la respuesta escrita (`gpt-oss-20b`, ADR 0023). Los vectores de `bge-m3` también gastan de la misma cuota de 10,000 neuronas: al buscar, al elegir frases, al procesar documentos y al evaluar. No quedaban en ningún lado.

Además, contar preguntas choca con RLS: cada quien ve solo sus conversaciones (ADR 0010), y quien administra no ve contenido.

Cloudflare sí dice cuánto cobró por los vectores: en `result.meta` vienen los tokens y las neuronas de cada llamada.

## Decisión

**Cada llamada de vectores se anota en `ai_call`**

- Con lo que cobró Cloudflare, el modelo y para qué: `search.query`, `chat.sentences`, `ingestion.chunks` o `evaluation`. Nunca el texto ni los vectores.
- Con la persona cuando la hay. La ingesta y la evaluación no tienen a nadie detrás: la base solo les permite ir sin persona.
- No se aparta nada antes, como en la respuesta escrita: el gasto es pequeño y se sabe al terminar. Si la llamada falla, no se anota.
- Si Cloudflare no informa el gasto, se anota cero: no se inventa.
- El worker se conecta como `motor_worker`. Solo recibe permiso para insertar en `ai_call`, no para leer.

**El límite diario cuenta todo**

`AI_CHAT_DAILY_NEURONS` ya no suma solo la respuesta escrita: también los vectores. Así el chat deja de escribir antes de que Cloudflare corte todo, incluida la búsqueda.

**Preguntas por día sin ver ninguna**

La función `chat_questions_by_day` cuenta preguntas y personas distintas por día. Corre como `motor_search`, igual que la búsqueda (ADR 0019), y aplica su propia regla: solo responde si la persona de la transacción administra la plataforma y está activa. Devuelve números, nunca texto ni quién preguntó.

**Panel «Uso»**

En Gestión, solo para administración. Cada tabla responde una pregunta: cuánta cuota queda hoy, cuántas neuronas se gastan cada día y con qué modelo, en qué se gastan y cuánto se pregunta. Los días son los de la cuota: de 00:00 a 00:00 UTC, que en México es de 18:00 a 18:00.

## Alternativas

- **Estimar el gasto de los vectores con el largo del texto:** Cloudflare ya da la cifra exacta.
- **Una tabla aparte para los vectores:** el límite diario tendría que sumar dos tablas, y el panel también.
- **Un contador por día en lugar de una fila por llamada:** varias búsquedas a la vez escribirían la misma fila, y se pierde el detalle por uso.
- **Contar preguntas con las llamadas de vectores:** la memoria de vectores evita llamar cuando se repite una búsqueda, y si Cloudflare falla no hay llamada; el conteo quedaría corto.
- **Dar al auditor el panel:** el auditor revisa la bitácora; el consumo es parte de operar la plataforma.

## Consecuencias

- `ai_call` crece con cada búsqueda y cada lote de ingesta. La retención llega con las reglas por departamento, en esta misma fase.
- `motor_search` ahora puede leer `message` y `conversation` para contar. Como antes, solo a través de sus funciones, que no devuelven texto.
- Un día de mucha ingesta puede dejar al chat sin respuestas escritas. Es lo correcto: Cloudflare cobra todo de la misma cuota.
- El gasto de vectores anterior a esta versión no se puede recuperar. El panel lo aclara.
- Las pruebas usan la IA simulada: anota tokens y cero neuronas, así no altera los límites.
