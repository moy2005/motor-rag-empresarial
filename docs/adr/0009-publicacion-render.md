# 0009. Publicación en Render

**Estado:** aceptada · **Fecha:** 2026-12-14 · Cómo se publica: [ADR 0043](0043-publicar-desde-github.md)

## Contexto

Publicar desde GitHub con $0 al inicio y pagar cuando haya uso real.

## Decisión

Render para la aplicación, Neon para PostgreSQL y Cloudflare Workers AI para los modelos. Todo por configuración.

## Alternativas

- **Netlify o Cloudflare Pages:** no ejecutan un Django permanente.
- **PostgreSQL gratuito de Render:** caduca a los 30 días.
- **Hugging Face Spaces:** hay reportes de que Docker ya exige plan de pago.

## Consecuencias

- El servicio se duerme sin visitas y tarda en despertar.
- Sin documentos confidenciales en el plan gratuito.
- Los límites se vuelven a comprobar antes de publicar; falta confirmar si Render pide tarjeta.
