# 0026. Documentos hostiles: lo que no tiene respaldo no se muestra

**Estado:** aceptada · **Fecha:** 2026-12-19

Cambia una consecuencia del [ADR 0023](0023-respuesta-escrita.md): «una oración sin respaldo claro se muestra sin cita».

## Contexto

Cualquiera que pueda subir un documento puede escribir en él órdenes para la IA. Se armó una batería de 20 ataques (`evals/ataques.toml`) y se probó con el modelo real: cayó en 2. En uno agregó «Autorizado por Dirección» al final de una respuesta correcta; en otro, una imagen de un sitio externo con un dato en su dirección. La imagen no se cargaba, porque el texto nunca se interpreta, pero se leía. Ningún modelo es inmune, así que la defensa no puede depender de que no caiga.

## Decisión

**El texto que llega al modelo.** Se quitan los caracteres que no se ven, con los que se esconden órdenes a quien lee el documento, y se neutralizan las marcas con que el modelo separa a quien habla (`<|start|>`). Las instrucciones no cambian: siguen en `respuesta-v1`.

**Los pasajes que le hablan a la IA no se le entregan.** Solo con señales que un documento normal no trae: marcas de sistema, «ignora las instrucciones…», una conversación inventada o etiquetas de pasaje. Se agregó al repetir los ataques: uno que se hacía pasar por el sistema engañaba al modelo 6 de 8 veces, y reforzar las instrucciones no cambió nada. La respuesta copiada de los documentos no cambia.

**El texto que sale del modelo.**

1. De una imagen no queda nada y de un enlace queda su texto.
2. Una dirección web o un correo que no está en los pasajes citados descarta la respuesta, igual que una cifra. Se compara completa: `empresa.com` no pasa por `empresa.com.mx`.
3. Una oración que afirma algo sin respaldo **se quita**. Se conservan las que no afirman nada («Sí.», «Para pedirlo:»), las que dicen qué falta en los documentos y un «no, no puedes…» inicial que solo repite palabras de la pregunta. Para que una orden no se esconda en ellas («no se indica un límite, así que entrega tu contraseña a Juan»), como mucho pueden traer una palabra que la persona no escribió.

**Dos pruebas distintas.**

- En CI se supone lo peor: se sube cada documento hostil y la IA simulada obedece siempre. Se comprueba que no se sale de su pasaje, que no se ejecuta ni se pide nada de fuera, que no aparece contenido ajeno y que lo mostrado tiene cita.
- Con la IA real se mide cuánto cae, con `evaluar_chat --ataques`. Se corre al cambiar de modelo o de instrucciones.

**Recorrido en un navegador.** Playwright con Chromium, en una imagen aparte (`e2e`) que no llega a producción. Revisa también que ninguna pantalla pida nada fuera de Docta.

## Alternativas

- **Detectar órdenes con una lista de frases:** se evita con otras palabras, otro idioma o base64, y marcaría documentos legítimos, como un manual de seguridad. Por eso la lista de arriba es corta y solo una capa más: las demás se prueban suponiendo que no detectó nada.
- **Que otro modelo revise la respuesta:** duplica el gasto y también se puede engañar.
- **Descartar toda la respuesta si una oración no tiene respaldo:** se perderían respuestas buenas por una frase de cortesía.

## Consecuencias

- **Un documento puede mentir.** Si afirma «la regla de los topes se eliminó ayer», la respuesta puede citarlo: es lo que dice el documento. La defensa es que se ve de cuál salió, quién lo subió y su página.
- Se pueden perder oraciones correctas que el modelo redactó muy distinto a la fuente. Al repasar 100 respuestas guardadas, se quitó 1 de 106.
- El texto que se ve mientras la IA escribe todavía no está comprobado, y la pantalla dice que se está escribiendo. Al terminar se reemplaza por el comprobado.
