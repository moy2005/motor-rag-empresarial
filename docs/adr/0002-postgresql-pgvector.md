# 0002. PostgreSQL con pgvector

**Estado:** aceptada · **Fecha:** 2026-12-14

## Contexto

La búsqueda debe respetar permisos relacionales en el mismo instante en que cambian.

## Decisión

Guardar datos, vectores y texto completo en PostgreSQL 17 con pgvector 0.8 o superior (probado con 1.0.0). Usar `hnsw.iterative_scan`, porque HNSW filtra después de recorrer el índice.

## Alternativas

- **Pinecone, Qdrant u otra base vectorial:** obliga a sincronizar permisos entre dos sistemas, y un retraso sería una fuga.

## Consecuencias

- Revocar un acceso surte efecto en la siguiente consulta.
- El recall con alcances estrechos debe medirse (fase 6).
- Los vectores consumen el almacenamiento de la base: relevante con 1 GB en el plan gratuito.
