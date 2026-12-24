# 0008. Trabajos en segundo plano

**Estado:** aceptada; el adaptador embebido lo reemplaza el [ADR 0039](0039-un-solo-contenedor.md) · **Fecha:** 2026-12-14

## Contexto

La ingesta es lenta, y el alojamiento gratuito elegido no ofrece workers.

## Decisión

El estado de cada trabajo vive en PostgreSQL y se ejecuta tras el puerto `JobDispatcher`, con dos adaptadores: **Celery con Redis** (local y plan de pago) y **embebido**, que toma trabajos de la base con `FOR UPDATE SKIP LOCKED` dentro del mismo servicio (plan gratuito).

## Alternativas

- **Solo Celery:** no puede publicarse sin costo.
- **Solo embebido:** compite con las peticiones web y no escala.

## Consecuencias

- Mismo código de etapas en ambos casos; cambia la configuración.
- Las etapas deben ser idempotentes y reanudables.
- Las pruebas de ingesta corren con los dos adaptadores.
