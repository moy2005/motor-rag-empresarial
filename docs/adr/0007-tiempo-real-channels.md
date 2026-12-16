# 0007. Tiempo real con Channels

**Estado:** aceptada · **Fecha:** 2026-12-14

## Contexto

El progreso de ingesta y el streaming del chat deben llegar sin recargar.

## Decisión

Django Channels con WebSocket, enviando fragmentos HTML. Redis como capa de canales; en memoria cuando haya un solo proceso.

## Alternativas

- **Server-Sent Events:** más simple y suficiente para streaming, pero el chat también necesita cancelar, y dos mecanismos duplican autenticación y pruebas.
- **Consultas periódicas:** más carga y peor experiencia.

## Consecuencias

- Validar `Origin` y permisos en la conexión y en cada mensaje.
- La generación se cancela si la persona se desconecta.
- El worker avisa por la capa de canales que algo cambió, sin datos: cada conexión vuelve a consultar con los permisos de su persona. Por eso el aviso del worker solo llega a la web si comparten Redis; sin él, la página muestra «Procesando» y se actualiza al recargar.
- La extensión WebSocket de HTMX (`htmx-ext-ws`) se aloja en el proyecto, como HTMX.
