# 0023. Respuesta escrita: opcional, con citas comprobadas y gasto contado

**Estado:** aceptada · **Fecha:** 2026-12-19

## Contexto

Las frases copiadas (ADR 0021) responden gratis y sin inventar, pero no unen varias fuentes ni contestan «sí» o «no». Un modelo de lenguaje lo hace, con tres riesgos: puede inventar, un documento puede traerle instrucciones ocultas, y cada respuesta gasta de las 10,000 neuronas diarias gratuitas, que también usan la búsqueda y la ingesta.

## Decisión

**Se pide con un botón.** Las frases copiadas siguen siendo la respuesta normal. La escrita aparece debajo, sin reemplazarlas. Usa `gpt-oss-20b` (ADR 0011).

**Qué recibe el modelo.** Los 8 mejores pasajes que la persona puede leer, de una búsqueda nueva con sus permisos del momento, hasta 4 del mismo documento. Van numerados y delimitados, y un documento no puede cerrar su delimitador. No tiene herramientas ni recibe respuestas anteriores. Sin pasajes, no se llama al modelo.

**Su texto no es de confianza.** Se lee como texto simple: sin HTML, Markdown ni enlaces. Después se comprueba:

1. Cada oración se compara con las frases de los pasajes citados, como en la respuesta extractiva. Se guarda la frase exacta, no el pasaje.
2. Si cita un pasaje por otro y el otro respalda mucho mejor, se corrige la cita.
3. Se descarta toda la respuesta si ninguna cita se sostiene, o si trae una cifra que no está en los pasajes citados ni en la pregunta.

Mientras se escribe, el texto se ve sin números de cita, porque aún no están comprobados. Lo que no se pudo comprobar no se guarda.

**Gasto.** Cada llamada es una fila de `ai_call`: quién, para qué, modelo y neuronas; nunca el contenido. Antes de llamar se aparta lo más que podría gastar (unas 60 neuronas) y al terminar se anota lo que cobró Cloudflare. Las cuentas del día son sumas de esas filas, sin contadores aparte. Dos límites, que se renuevan a las 00:00 UTC como la cuota:

- `AI_CHAT_DAILY_NEURONS`: 8,000 entre todos. Deja 2,000 para buscar y procesar documentos.
- `AI_CHAT_DAILY_ANSWERS`: 40 por persona. Una falla que no gastó no cuenta.

**En vivo** (ADR 0007). El botón crea la respuesta como pendiente y la pantalla abre un WebSocket. Quien toma la pendiente primero la escribe; las demás conexiones esperan el resultado. Se manda HTML cada 0.15 s. Detener o cerrar la página corta la llamada y guarda lo comprobado como interrumpida. La base no se ocupa mientras el modelo escribe. Sin JavaScript, la misma ruta espera y redirige.

**Preguntas de seguimiento.** Si la pregunta parece depender de la anterior (empieza con «¿Y…», señala algo o es muy corta), el modelo la completa con las últimas 3 preguntas de la persona. Nunca recibe las respuestas: podrían tener contenido de un documento al que ya perdió acceso. La pantalla muestra cómo se entendió. Si el modelo falla, se junta con la pregunta anterior.

**Instrucciones con versión en el código.** Cada respuesta guarda el nombre de las que usó (`respuesta-v1`), y una prueba con su huella impide cambiarlas sin cambiar el nombre. Reemplaza a la tabla `prompt_version` del plan: Git ya guarda cada versión y no hay pantalla para editarlas. Los precios tampoco van en una tabla: Cloudflare informa las neuronas de cada llamada.

## Resultado

Con las 100 preguntas del corpus (`docs/evaluacion/fase-7.md`): se abstuvo en las 25 sin respuesta o sin permiso. De las otras 75, mostró 71 respuestas, leídas una por una y correctas; descartó 1 y en 3 dijo no encontrar el dato. En 67 de las 71, las citas incluyen toda la evidencia esperada. Cuesta 27 neuronas en promedio: unas 290 respuestas al día.

## Alternativas

- **Responder siempre con el modelo:** la cuota alcanzaría para unas 290 preguntas en total, y sin ella no habría respuestas.
- **Confiar en las citas del modelo:** a veces cita un pasaje por otro, y un pasaje entero cuesta más de comprobar que una frase.
- **Que otro modelo revise la respuesta:** duplica el gasto y también se equivoca.
- **Quitar solo la oración con la cifra dudosa:** el resto puede quedar con otro sentido.
- **SSE en lugar de WebSocket:** ya se usa Channels, y el WebSocket permite detener por la misma conexión.

## Consecuencias

- La pregunta y los pasajes salen a Cloudflare, igual que ya salían los textos para sus vectores. La pantalla lo dice.
- Una cifra calculada por el modelo («12 más 2 por año son 16») se descarta aunque sea correcta: no está en el documento.
- **La comprobación no entiende tablas aplanadas.** Al extraer un PDF, una tabla puede quedar en un renglón, y el modelo confunde sus columnas: para un viaje internacional dijo «750 pesos o 70 dólares», cuando 750 es el tope nacional. Las dos cifras están en la fuente, así que pasa. Cambiar las instrucciones no lo corrigió. Se resolvió en la extracción (ADR 0024); sigue pasando con tablas que no se reconocen, como las de un escaneo.
- Una oración sin respaldo claro se muestra sin cita, si el resto de la respuesta sí la tiene.
- Si el proceso se cae a la mitad, lo apartado cuenta como gastado ese día y la respuesta se ve como interrumpida a los 2 minutos.
