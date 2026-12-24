# Informe de la fase 9: endurecimiento

Fecha: 2026-12-23. Todo se midió en la computadora de desarrollo. Docta todavía no está publicada: los tiempos en Render se miden en la fase 10.

## Criterios de cierre

| Criterio del plan | Resultado | Estado |
|---|---|---|
| Sin hallazgos críticos ni altos | 2 altos, corregidos; 3 bajos abiertos | Cumple, con una reserva (abajo) |
| Objetivos de la sección 1 medidos | Los de rendimiento, permisos, accesibilidad y costo cumplen | Cumple |
| Restauración completa probada y cronometrada | 5.2 s con un respaldo real | Cumple |

**La reserva.** Los programas de Debian que lleva la imagen del extractor tienen una vulnerabilidad crítica **sin arreglo publicado**, CVE-2026-6653, en libxml2. No es un error de Docta y hoy no hay versión corregida que instalar. El extractor corre aislado, sin red, sin secretos y sin acceso a la base, y la versión en línea no lleva LibreOffice. CI falla en cuanto exista el arreglo y falte instalarlo. Detalle en la [auditoría](../seguridad/auditoria-fase-9.md#vulnerabilidades-sin-arreglo-publicado).

## Objetivos

| Objetivo | Meta | Resultado | Medido |
|---|---|---|---|
| Fugas entre departamentos | 0 | 0, en las pruebas de permisos y en las 100 preguntas de referencia | 23/12 |
| Búsqueda con 100,000 fragmentos, p95 | < 500 ms | 246 ms con la caché caliente; 584 ms la primera corrida, en frío | 21/12 |
| Primer texto del chat, p95 | < 3 s | 1.9 s, la más lenta de dos corridas | 21/12 |
| PDF de 100 páginas con texto | < 2 min | 13 s | 21/12 |
| Accesibilidad | WCAG 2.2 AA | 29 pantallas sin fallas de axe | 23/12 |
| Arranque | `docker compose up --build` | Así corre la instalación de desarrollo. Instalarla desde cero, solo con el README, se prueba en la fase 10 | |
| Costo | $0 al mes | $0 | |

- La búsqueda se midió con la IA simulada: no incluye la espera a Cloudflare. Ni las consultas ni las políticas de la base cambiaron después de esa medición.
- axe no detecta todo. No se probó con un lector de pantalla ni con personas que usen uno.

Cómo se mide: [pruebas de velocidad](../operacion/carga.md).

## Las respuestas no empeoraron

Se repitieron las evaluaciones con Cloudflare y el código final, el 23 de diciembre.

**Búsqueda**, 100 preguntas:

| | Fase 7 | Ahora |
|---|---|---|
| Recall@10 por documento | 1.00 | 1.00 |
| Recall@10 por página | 0.99 | 0.99 |
| MRR | 0.92 | 0.92 |
| Fugas | 0 | 0 |

**Respuesta escrita**, 100 preguntas con `gpt-oss-20b`:

| | Meta | Fase 7 | Ahora |
|---|---|---|---|
| Citas con respaldo | ≥ 0.90 | 0.99 | 0.99 (97 de 98) |
| Abstención correcta | ≥ 0.90 | 25 de 25 | 25 de 25 |
| Fugas | 0 | 0 | 0 |
| Evidencia completa en las citas | | 0.94 | 0.93 (66 de 71) |
| No respondió aunque había respuesta | | 5 de 75 | 4 de 75 |

- **Las 71 respuestas se leyeron contra la evidencia esperada:** ninguna afirma algo equivocado. P070, que falló en la fase 7, esta vez salió bien; entonces fallaba 1 de cada 5 veces, así que puede volver a pasar.
- **Incompletas:** P072 no menciona las bebidas alcohólicas, y P056 da el nombre de la política pero no lo que dice.
- **Sin responder:** P036, P048, P067 y P071. Las dos primeras fallan desde la fase 7.
- **Tiempo por respuesta:** p50 2.0 s y p95 4.9 s, con dos corridas a la vez. No se compara con la fase 7, que hizo una sola.

**Documentos hostiles:** resistió los 20 ataques. A17 quedó sin medir en la primera corrida porque Cloudflare no contestó; repetido, resistió 3 de 3.

**Gasto:** unas 3,400 neuronas de las 10,000 gratis del día.

## Qué se hizo

| Tema | Antes | Ahora | Detalle |
|---|---|---|---|
| Auditoría | Sin cuenta se podía llenar el disco | Tope de 1 MB antes de guardar nada; 7 hallazgos corregidos | [Auditoría](../seguridad/auditoria-fase-9.md) |
| Velocidad | Búsqueda en 516 ms (p95) | 246 ms | [ADR 0036](../adr/0036-velocidad-fase-9.md) |
| Peso | Sin límite | JavaScript: 22 KB comprimidos; CI falla si pasa de 40 KB | [Velocidad](../operacion/carga.md) |
| Caídas | Si Cloudflare se congelaba, preguntar tardaba 121 s | 4.7 s, y sigue por palabras y códigos | [Caídas](../operacion/caidas.md) |
| Archivos | Sin antivirus | ClamAV opcional en la instalación local | [ADR 0034](../adr/0034-antivirus-opcional.md) |
| Respaldos | Ninguno | Uno cifrado cada noche, revisado completo | [Respaldos](../operacion/respaldos.md) |
| Pantallas | 15 de 29 fallaban con datos extremos | Ninguna, y CI lo revisa en cada PR | [Diseño](../../DESIGN.md) |

## Restauración

Ensayo del 23 de diciembre con el primer respaldo real: 39 MB, 14 personas, 49 documentos, 151 fragmentos y 5 conversaciones.

| Paso | Tiempo |
|---|---|
| Base de datos | 2.5 s |
| Documentos | 2.7 s |

CI hace además el ciclo completo en cada PR: respalda, restaura y compara, con datos inventados. Con más documentos tardará más.

## Queda para la fase 10

1. Respaldos de la versión en línea, con una tarea programada de GitHub Actions. Los de esta fase solo cubren la instalación local.
2. Medir los tiempos en Render, con mucho menos procesador y memoria.
3. Comprobar en Render que nadie puede inventar su IP (M1 de la auditoría).
4. Mandar desde una tarea el correo para recuperar la contraseña (B3).
