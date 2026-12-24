# Correo

En tu computadora todos los correos llegan a Mailpit (<http://localhost:8025>) y ninguno sale a internet. En línea salen por la API de Brevo ([ADR 0041](../adr/0041-correo-por-brevo.md)). El plan gratuito permite 300 al día y no pide tarjeta.

## Crear la cuenta y comprobarla

1. Entra a <https://www.brevo.com> y crea una cuenta gratuita. No registres ninguna tarjeta.
2. En **Senders, Domains & Dedicated IPs → Senders**, agrega el correo que enviará y confírmalo con el mensaje que te llega.
3. En **SMTP & API → API Keys**, crea una clave. Empieza con `xkeysib-`; la que empieza con `xsmtpsib-` es la de SMTP y no sirve aquí.
4. En **Security → Authorized IPs**, revisa que «Block unknown IP addresses» esté apagado: la dirección de Render cambia.
5. Abre `.env` y agrega estas tres líneas con tus valores:

   ```
   BREVO_API_KEY=
   BREVO_FROM_EMAIL=
   BREVO_FROM_NAME="Docta"
   ```

6. Comprueba la clave. Esto no manda ningún correo:

   ```powershell
   docker compose run --rm --no-deps web python manage.py probar_correo
   ```

7. Manda uno de verdad a tu dirección y revisa que llegue, también en spam:

   ```powershell
   docker compose run --rm --no-deps web python manage.py probar_correo tu-correo
   ```

La clave es una contraseña: no se sube a GitHub ni se comparte en el chat. Aunque esté en `.env`, Docta sigue usando Mailpit en tu computadora.

## En línea

El servicio necesita las tres variables y **no** debe tener `EMAIL_HOST`. En Render, el nombre se escribe sin comillas.

## Si un correo no llega

1. Spam.
2. Los registros: `email_skipped` es una dirección ficticia; «Brevo rechazó el correo» trae la causa; «Brevo no responde» se reintenta solo durante unos diez minutos.
3. En Brevo, **Transactional → Logs**, si rebotó.

Después, pide otro enlace o vuelve a invitar: la invitación anterior deja de servir.

## Si se filtra la clave

En **SMTP & API → API Keys**, bórrala, crea otra y cámbiala donde se use.
