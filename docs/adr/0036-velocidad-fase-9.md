# 0036. Permisos de los vectores revisados uno por uno, y vectores en tandas simultáneas

**Estado:** aceptada · **Fecha:** 2026-12-21

## Contexto

La fase 9 repitió la medición con 100,000 fragmentos ([guía](../operacion/carga.md)). La búsqueda había pasado de 336 a 516 ms (p95), arriba de la meta de 500. Con la IA de verdad, además, las primeras frases de una respuesta tardaban más que la respuesta escrita.

1. **La política RLS de `chunk_embedding`** pide que el fragmento se pueda leer. PostgreSQL la resolvía con una lista de todos los fragmentos que la persona puede leer (50,000 en la prueba) y la armaba en cada búsqueda, para revisar unos 50. Eran unos 180 ms, y crecían con la biblioteca.
2. **Las frases** se mandan a Cloudflare en tandas de 32, una después de otra.
3. **La pantalla «Personas»** mostraba a todas las personas en una sola página: 887 KB y 0.9 s con 500.

## Decisión

- **La misma regla, revisada solo en lo que se encuentra.** La política agrega `OFFSET 0` a su subconsulta. No cambia el resultado, pero impide que PostgreSQL la convierta en una lista. Una prueba revisa el plan.
- **Tandas simultáneas.** `MeteredEmbeddings` parte los textos y pide hasta 4 tandas a la vez. El gasto es el mismo. Lo que se cobró queda anotado aunque otra tanda falle.
- **«Personas» de 50 en 50**, con buscador por nombre o correo.
- **Presupuesto de JavaScript en CI:** menos de 40 KB comprimidos en total. Hoy son 22.

## Alternativas

- **Una función `SECURITY DEFINER` para los vectores**, como la de palabras (ADR 0019): más rápida, pero sería otra lectura que omite RLS.
- **Tandas más grandes:** dependen del límite de cada modelo.

## Consecuencias

- Búsqueda: p95 de 235 a 246 ms con la caché de la base caliente. Con la caché fría, las primeras búsquedas todavía pasan de 500 ms.
- Leer muchos vectores de golpe como persona es más lento que antes. Nadie lo hace: la ingesta y el cambio de modelo corren con el worker, que omite RLS.
- Las tandas simultáneas no bajaron el tiempo de las frases de forma medible: p95 de 5.5 a 5.4 s con 30 preguntas. Se quedan porque evitan sumar las esperas cuando hay varias tandas. El tiempo depende sobre todo de Cloudflare: las tandas tardaron entre 0.4 y 9.5 s. Qué hacer cuando se demora se decide con las pruebas de caídas de esta fase.
