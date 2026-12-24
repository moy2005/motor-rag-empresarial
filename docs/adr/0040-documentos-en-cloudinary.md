# 0040. Documentos en Cloudinary

**Estado:** aceptada · **Fecha:** 2026-12-23 · Completa el [ADR 0014](0014-biblioteca-archivos.md)

## Contexto

Render borra su disco cada vez que el servicio se duerme o se publica una versión. El ADR 0014 ya había elegido Cloudinary, con su plan gratuito, y dejó el adaptador para esta fase. Un almacén por red trae fallas que el disco no tenía: puede no responder al subir, al leer o al eliminar.

## Decisión

- **`LIBRARY_STORAGE=cloudinary`** lo activa; por omisión sigue siendo `disk`. Tener las claves en `.env` no basta, para que probar la cuenta no mande los documentos locales a internet.
- **Archivos `raw` y `authenticated`:** sin dirección pública. El servidor los sube, baja y borra con peticiones firmadas con SHA-256; el navegador nunca habla con Cloudinary. La dirección de descarga lleva la firma, así que nunca se registra.
- **Sin la biblioteca oficial.** Son tres llamadas, con la biblioteca estándar de Python, igual que Workers AI.
- **Al leer se comprueba el contenido.** La clave de cada archivo es su SHA-256: uno cortado o cambiado se rechaza.
- **Una copia en el disco local, que se puede perder.** El visor lee el PDF completo por cada página nueva; sin copia, lo bajaría cada vez. Las imágenes de página viven solo ahí: se vuelven a dibujar.
- **Los borrados se anotan en la base.** Eliminar un documento escribe la clave en `file_deletion` dentro de la misma transacción. Al confirmarse, se borra el archivo y se quita la nota. Si Cloudinary no responde, una tarea lo reintenta cada hora y al encender. Volver a subir ese contenido cancela el borrado; la fila bloqueada evita que ambas cosas se crucen.
- **Una falla de Cloudinary es transitoria** para la ingesta, que la reintenta. A la persona se le dice que el almacén no responde y que lo intente en unos minutos.
- **`CLOUDINARY_FOLDER`** separa ambientes que compartan la cuenta.
- **Tope de 10 MB por archivo** al usar Cloudinary, aunque `LIBRARY_MAX_UPLOAD_MB` diga más.

## Alternativas

- **Comparar cada día la lista de Cloudinary con la base y borrar lo que sobre:** también limpiaría lo que dejó una subida a medias. Pero si alguien conecta por error una base vacía o vieja, borraría todos los documentos.
- **Direcciones firmadas para que el navegador baje directo de Cloudinary:** ahorra tráfico de Render, pero un enlace copiado funcionaría sin revisar permisos hasta vencer.
- **Preguntar si un archivo existe con la API de administración:** tiene un límite por hora. Se abre la descarga y se cierra sin leerla.

## Consecuencias

- La copia local supone que la web y el worker comparten disco, como en el contenedor único (ADR 0039). En contenedores separados, eliminar un documento no quitaría la copia del otro.
- La copia no tiene tope de tamaño. Se vacía cada vez que Render se duerme.
- Una subida que falla después de guardar el archivo y antes de confirmar la base deja un archivo sin dueño en Cloudinary. Nadie puede verlo desde Docta y, si se vuelve a subir, se aprovecha.
- La subida espera a Cloudinary dentro de la transacción: hasta 20 s por paso si no responde.
- Quien tenga las claves puede leer todos los documentos, también desde otro proyecto que use la misma cuenta. Los créditos del plan gratuito también se comparten. En línea solo van ficticios.
