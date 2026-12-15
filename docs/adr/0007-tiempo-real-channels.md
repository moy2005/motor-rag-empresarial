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
