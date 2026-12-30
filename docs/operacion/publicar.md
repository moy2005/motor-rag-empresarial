# Publicar en internet

Docta corre en Render, con la base en Neon, los documentos en Cloudinary, el correo en Brevo y la IA en Cloudflare, todo en planes gratuitos. Las razones están en el [ADR 0043](../adr/0043-publicar-desde-github.md).

Después de configurarlo una vez, cada cambio que llega a `main` y pasa las pruebas se publica solo.

> Solo documentos ficticios: la demo abierta deja entrar a cualquiera.

## Antes de empezar

- Docker encendido y el proyecto en tu computadora.
- `.env` con los valores de [Cloudflare](entorno.md), [Cloudinary](cloudinary.md) y [Brevo](correo.md).
- Una cuenta gratuita en <https://neon.com> y otra en <https://render.com>. No registres ninguna tarjeta: sin ella no hay forma de que te cobren.

## 1. La base en Neon

1. Crea un proyecto: nombre `docta`, PostgreSQL **17**, AWS, región **US East 1 (N. Virginia)**.
2. En la configuración del cómputo, deja mínimo y máximo en **0.25 CU**. Así alcanzan las horas gratuitas.
3. Pulsa **Connect**, activa **Show password** y copia la conexión completa. Empieza con `postgresql://`.
4. En la carpeta del proyecto, corre esto y pega la conexión cuando la pida. No se ve al pegarla:

   ```powershell
   docker compose run --rm preparar-neon
   ```

Debe terminar con «listo». Quedan dos archivos en la carpeta del proyecto, que git ignora: `.env.render` y `.env.github`. Son contraseñas.

## 2. GitHub

El ambiente `produccion` solo acepta la rama `main`. Se crea en **Settings → Environments** del repositorio. Guarda la conexión que migra:

```powershell
gh secret set --env produccion --env-file .env.github
```

La imagen se sube sola con cada cambio en `main`, pero nace privada. Una sola vez, en tu perfil de GitHub: **Packages → motor-rag-empresarial → Package settings → Change visibility → Public**.

Crea las tablas y publica la imagen: **Actions → Publicar → Run workflow**, sin escribir nada.

## 3. El servicio en Render

1. **New → Web Service → Existing Image** y escribe `ghcr.io/moy2005/motor-rag-empresarial:publicada`.
2. Nombre `docta`, región **Virginia** y tipo **Free**.
3. En las variables de entorno, elige **Add from .env** y pega todo el contenido de `.env.render`.
4. En **Advanced**, escribe `/health/live` como **Health Check Path**.
5. Crea el servicio y copia su dirección, `https://….onrender.com`.
6. En **Settings → Deploy Hook**, copia la dirección. Es una contraseña: quien la tenga puede publicar.

Guarda las dos en GitHub. La primera orden pide el valor sin mostrarlo:

```powershell
gh secret set RENDER_DEPLOY_HOOK --env produccion
```

```powershell
gh variable set DOCTA_URL --env produccion --body "https://….onrender.com"
```

Vuelve a correr **Actions → Publicar**. Debe terminar en verde: la versión nueva ya contesta.

## 4. La demo y la primera cuenta

Render gratis no tiene terminal, así que esto corre en tu computadora contra la base en línea. Agrega `DOCTA_URL=https://….onrender.com` a tu `.env` y carga los documentos ficticios, una sola vez:

```powershell
docker compose run --rm en-linea python manage.py cargar_corpus --demo
```

Abre la dirección de Docta y déjala abierta: en unos minutos encuentra los documentos y empieza a prepararlos.

Tu cuenta de administración llega por correo:

```powershell
docker compose run --rm en-linea python manage.py invitar tu-correo "Tu Nombre" --rol admin
```

Al entrar, activa el segundo factor en «Seguridad». En «Operación» se ve cuándo terminan los documentos.

## Volver a una versión anterior

1. En la [lista de commits de `main`](https://github.com/moy2005/motor-rag-empresarial/commits/main), copia el identificador completo del último que funcionaba.
2. **Actions → Publicar → Run workflow**, pega el identificador y córrelo.
3. Revierte en `main` el cambio que falló. Si no, la siguiente publicación lo trae de regreso.

La base no retrocede. Por eso cada migración debe servirle también a la versión anterior: quitar una columna toma dos publicaciones.

## Si algo falla

| Qué pasa | Qué revisar |
|---|---|
| Tarda cerca de un minuto en abrir | Es normal: se duerme tras 15 minutos sin visitas |
| «Publicar» no termina en verde | El paso en rojo dice la causa. Si es la espera, **Logs** en Render |
| Render no encuentra la imagen | El paquete en GitHub sigue privado |
| Todo da error a fin de mes | Neon: ¿se acabaron las 100 horas de cómputo? Vuelve el mes siguiente |
| Los documentos no avanzan | Docta dormida. Ábrela y espera 5 minutos |

No uses un servicio que visite Docta para mantenerla despierta: gastaría las horas de Neon antes de fin de mes.

## Si se filtra una contraseña

- **De la base:** corre otra vez `preparar-neon`. Cambia las tres, y hay que pegar de nuevo `.env.render` en Render y repetir `gh secret set` con `.env.github`. Si fue la del dueño, cámbiala antes en Neon.
- **La dirección que avisa a Render:** en **Settings → Deploy Hook**, genera otra y guárdala en GitHub.
- **`DJANGO_SECRET_KEY`:** primero quita el segundo factor de tu cuenta en «Seguridad», porque con la clave nueva deja de servir. Después borra esa línea de `.env.render`, corre `preparar-neon` y actualiza Render y GitHub como arriba. Cierra todas las sesiones e invalida los enlaces enviados. Quien conserve su segundo factor no podrá entrar.
