# 0024. Tablas: se reconocen por posición y se escriben por filas

**Estado:** aceptada · **Fecha:** 2026-12-19

Reemplaza la parte de tablas del [ADR 0004](0004-extraccion-pypdfium2.md), que proponía `pdfplumber`.

## Contexto

Un PDF no dice que algo es una tabla: solo trae textos con su lugar. La ingesta los unía en un renglón: «Concepto Nacional Internacional Hospedaje 2,200 pesos 180 dólares Alimentos 750 pesos 70 dólares…». La respuesta escrita confundía las columnas, y la comprobación de citas no lo detecta porque la cifra sí está en la fuente (ADR 0023).

## Decisión

- **Reconocer la tabla con las cajas de texto que ya se guardan** (`ingestion/domain/tables.py`). Los textos se juntan en celdas y filas según su posición y el orden en que se dibujaron. Las filas seguidas con las mismas columnas son una tabla. Python puro, sin bibliotecas nuevas, menos de 1 ms por página.
- **Se escribe en Markdown**, dentro del texto de la página. La fragmentación ya sabía no partir esas tablas y repetir su encabezado, y el modelo entiende el formato.
- **Ante la duda, la página queda como estaba.** Se descartan listas, índices con puntos, texto a dos columnas y renglones sueltos. Un párrafo convertido en tabla es peor que una tabla sin reconocer.
- **Casos cubiertos:** celdas de varios renglones, vacías, centradas o a la derecha; subtítulos dentro de la tabla; encabezado con la esquina vacía o en dos pisos («Nacional Mínimo»); cantidades que se cortan al final de la celda, y el signo de pesos separado de su cifra.
- **Word sin LibreOffice** (el plan gratuito, ADR 0017): las tablas se leen del propio archivo, que sí las marca.
- **Una fila citada dice sus columnas:** «Alimentos · Nacional: 750 pesos · Internacional: 70 dólares». La cita sigue apuntando a la fila tal como está en el documento. El encabezado solo ya no se puede citar.
- **Comando `reprocesar`** para lo ya publicado. Corre con el rol del worker. El documento sigue disponible mientras tanto, y también si falla. Un texto que no cambió conserva sus vectores y no gasta cuota.

## Resultado

Detalle en [fase-7.md](../evaluacion/fase-7.md). Las 10 tablas del corpus salen iguales a su fuente y ninguna otra página cambió. Con la IA real, las respuestas correctas sobre tablas pasaron de 26 a 31 de 32.

## Alternativas

- **`pdfplumber`:** lee el PDF otra vez con otro motor, más lento, y depende sobre todo de las líneas dibujadas. Las cajas ya estaban guardadas.
- **Un modelo que lea la imagen de la página:** gasta cuota por página y puede inventar cifras.
- **Explicarle las tablas al modelo en las instrucciones:** se probó y no cambió ninguna respuesta.
- **Citar la tabla completa:** en una tabla larga no se ve cuál fila responde.

## Consecuencias

- **Los documentos anteriores conservan el texto viejo** hasta correr `reprocesar`. Las respuestas guardadas que citaban un fragmento que cambió se ocultan y piden volver a preguntar, como cuando hay una versión nueva.
- **No cubre:** tablas en escaneos (el OCR entrega el renglón completo), tablas dibujadas columna por columna, ni la continuación de una tabla en otra página, que queda sin encabezado.
- La vista de texto de la página muestra las tablas con barras, igual que un Markdown.
