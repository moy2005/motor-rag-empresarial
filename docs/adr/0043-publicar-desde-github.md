# 0043. Publicar desde GitHub la imagen que pasó las pruebas

**Estado:** aceptada · **Fecha:** 2026-12-29 · Concreta el [ADR 0009](0009-publicacion-render.md)

## Contexto

Render gratis puede construir el `Dockerfile` por su cuenta al recibir un cambio, pero publicaría algo distinto de lo que probó CI, sin esperar a que CI termine. Tampoco tiene terminal ni tareas de una sola vez, así que no hay dónde correr las migraciones, cargar la demo ni invitar a la primera administradora.

## Decisión

- **Se publica la imagen exacta que CI probó y revisó.** Al llegar un cambio a `main` y pasar las cinco revisiones, GitHub Actions la sube a su registro (`ghcr.io`) con el commit como etiqueta. Render solo la descarga.
- **Las migraciones corren antes, desde GitHub**, con la conexión de `motor_migrator`. Render nunca recibe esa conexión.
- **Cada migración debe servirle también a la versión que ya está en línea**, que sigue atendiendo mientras entra la nueva. Quitar o renombrar una columna toma dos publicaciones: primero se deja de usar y después se quita.
- **La publicación termina cuando la versión nueva contesta.** `/health/live` dice de qué commit es. Si no contesta en 15 minutos, la corrida falla y GitHub avisa por correo.
- **Volver atrás es publicar un commit anterior** con el mismo flujo. No deshace migraciones: por la regla de arriba, no hace falta.
- **Las contraseñas de producción viven en el ambiente `produccion` de GitHub**, que solo acepta la rama `main`. Son dos: la conexión que migra y la dirección que avisa a Render, que solo puede publicar este servicio.
- **La base se prepara con un comando** (`infra/neon/preparar.sh`) que crea roles, base y permisos, inventa las contraseñas y deja en un archivo todo lo que Render necesita. CI lo prueba contra un PostgreSQL que imita las restricciones de Neon.
- **Lo que se hace una sola vez corre desde la computadora de quien administra**, con la imagen publicada y la conexión de la web (`docker compose run --rm en-linea …`). Los documentos cargados así no llegan a la cola: la recuperación de Docta los encuentra y los prepara en unos minutos.

## Alternativas

- **Que Render construya desde el repositorio:** un paso menos al configurarlo, pero gasta sus minutos, tarda más y publica una imagen que nadie probó.
- **Migrar al encender el contenedor:** la web tendría la conexión que cambia tablas, y el despertar, que ya es lento, tardaría más.
- **La clave de la API de Render en lugar del aviso:** daría control de toda la cuenta.
- **`render.yaml`:** describe el servicio en el repositorio, pero al sincronizarse volvería a la imagen que dice el archivo, no a la que se publicó.

## Consecuencias

- La imagen es pública, como el código. No contiene secretos.
- Volver a una versión anterior tarda lo mismo que publicar. Si `main` conserva el error, la siguiente publicación lo trae de regreso: también hay que revertirlo ahí.
- Neon gratis da 100 horas de cómputo al mes por proyecto. Con el mínimo de 0.25 unidades son 400 horas despierto, menos que las 750 de Render. **Si algo mantiene a Docta despierta todo el mes, la base se detiene hasta el mes siguiente.** Por eso no se usa un servicio que la visite para que no se duerma.
