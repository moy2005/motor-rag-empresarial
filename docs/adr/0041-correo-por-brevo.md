# 0041. Correo por la API de Brevo, desde una tarea

**Estado:** aceptada · **Fecha:** 2026-12-24 · Resuelve el hallazgo B3 de la [auditoría](../seguridad/auditoria-fase-9.md)

## Contexto

Render gratis bloquea los puertos de SMTP (25, 465 y 587). Además, el correo salía dentro de la petición: si el servidor de correo tardaba, la persona esperaba, y al recuperar la contraseña esa espera delataba que la cuenta existe.

## Decisión

- **Brevo por HTTPS**, con su plan gratuito (300 correos al día). Es una sola llamada, con la biblioteca estándar de Python, igual que Workers AI y Cloudinary.
- **Qué se usa depende de la configuración:** con `EMAIL_HOST`, SMTP; sin él y con `BREVO_API_KEY`, Brevo; sin ninguno, no se envía nada y solo se registra que hubo un correo. En desarrollo `compose.yaml` pone `EMAIL_HOST`, así que tener la clave en `.env` no manda correos reales.
- **Lo manda el worker**, con seis reintentos en unos diez minutos si Brevo no responde o pide esperar. Lo que Brevo rechaza (clave, remitente, cuota) no se reintenta: queda en los registros con su causa.
- **El correo viaja cifrado por la cola**, con una llave que sale de `SECRET_KEY` y es distinta de la del 2FA. Lleva un enlace secreto; ni Valkey ni un registro de Celery deben poder leerlo.
- **El worker no consulta cuentas.** Recibe el correo ya preparado. Procesa documentos ajenos, y dejarlo leer cuentas le daría acceso a los hashes de las contraseñas.
- **Sin cuenta se hacen las mismas consultas y se encola lo mismo**, y el worker lo descarta. Así la respuesta tarda igual exista o no la cuenta.
- **Los registros del worker usan los de Docta.** Celery los cambiaba por los suyos, que no ocultan correos ni secretos.
- **Los dominios reservados** (`.test`, `example.com`…) no se mandan a Brevo: son los de las personas ficticias, y cada rebote daña la reputación de la cuenta.
- **`invitar` manda en el momento**, sin cola: quien usa la terminal ve si falló.

## Alternativas

- **Guardar los correos por enviar en la base:** sobrevivirían a un reinicio, pero habría enlaces secretos guardados. Pedir otro correo cuesta un clic.
- **Que el worker busque la cuenta:** también igualaría los tiempos, a cambio del acceso descrito arriba.
- **Otro proveedor o SMTP por el puerto 2525:** Brevo ya se había elegido por no pedir tarjeta ni dominio propio.

## Consecuencias

- Si el contenedor se reinicia o se duerme con un correo pendiente, ese correo se pierde. La persona pide otro, o quien administra vuelve a invitar.
- Quien invita no se entera en pantalla si Brevo rechazó el correo: el aviso dice «va en camino». Está en los registros.
- Si Brevo recibe el correo pero su respuesta no llega, el reintento lo manda dos veces.
- Medido en local con 400 peticiones de cada una: 11.4 ms con cuenta y 11.5 ms sin ella. Antes de igualar las consultas eran 12.0 y 8.8 ms.
- Brevo ve el contenido de los correos, con sus enlaces, y puede guardarlo en su historial. El de recuperar vale una hora y una sola vez; el de invitación, 7 días.
- Sin dominio propio, Brevo cambia el dominio del remitente por uno suyo, y es más fácil que el correo caiga en spam.
