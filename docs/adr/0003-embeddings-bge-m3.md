# 0003. Embeddings bge-m3 de 1024 dimensiones

**Estado:** aceptada · **Fecha:** 2026-12-14

## Contexto

Los documentos están en español, y debe funcionar igual en desarrollo y en línea, sin costo.

## Decisión

Usar `bge-m3` con `vector(1024)`: servido por Cloudflare Workers AI en todos los ambientes. Cada vector se asocia a su modelo y proveedor.

## Alternativas

- **nomic-embed-text:** orientado al inglés.
- **text-embedding-3-small:** de pago. Puede reducirse a 1024 y queda como adaptador opcional.

## Consecuencias

- Cambiar de modelo exige reindexar, no migrar la tabla.
- Nunca se comparan vectores de modelos distintos.
