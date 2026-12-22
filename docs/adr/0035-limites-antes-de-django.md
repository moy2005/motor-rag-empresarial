# 0035. Límites antes de Django, IP confiable e imágenes sin herramientas

**Estado:** aceptada · **Fecha:** 2026-12-21

## Contexto

La auditoría de la fase 9 ([informe](../seguridad/auditoria-fase-9.md)) encontró fallas que no se arreglan en una vista:

- Con ASGI, Django copia el cuerpo completo de cada petición a disco **antes** de correr cualquier middleware. Sin cuenta, se podían mandar 400 MB a la página de entrar: se guardaban y después llegaba el 403.
- Uvicorn confiaba en `X-Forwarded-For` de cualquiera y tomaba su primer valor, que escribe quien hace la petición.
- El límite de intentos contaba y después registraba: 15 intentos simultáneos pasaban los 15, con un límite de 5.
- Las imágenes de producción llevaban `pip` y `uv`, con vulnerabilidades altas, y el código se podía modificar desde el propio proceso.

## Decisión

**Tope de tamaño en ASGI.** `BodyLimit` envuelve a Django en `config/asgi.py`:

- 1 MB para cualquier petición.
- Lo que una persona puede subir en un día (300 MB, más 1 MB), solo en las dos rutas de subida y solo con una sesión vigente.
- Si el tamaño viene declarado, se rechaza sin leer. Si llega por trozos, se corta al pasar del tope.

**IP desde un encabezado del proxy.** `client_ip` lee `CLIENT_IP_HEADER` y solo acepta una IP válida. Nunca usa `X-Forwarded-For`, y Uvicorn ya no lo interpreta. En producción es `CF-Connecting-IP`, porque Render está detrás de Cloudflare. Si el encabezado falta, la IP queda vacía: sigue el límite por cuenta y no se bloquea a todos por compartir la IP del proxy.

**Intentos por turnos.** Contar, comprobar y registrar un intento ocurre con un candado de PostgreSQL por cuenta (`take_turns`). Confirmar la contraseña con la sesión abierta también tiene límite: 5 fallos en 15 minutos.

**Imágenes mínimas.** Se instala en una etapa y se copia el resultado a otra sin `pip` ni `uv`. El código es de root; el proceso solo escribe en `media/`.

**Trivy en CI.** Revisa las dos imágenes de producción y falla con una vulnerabilidad alta o crítica que ya tenga arreglo. También guarda el SBOM (CycloneDX) de cada una como artefacto. La versión va fija por su huella, porque Trivy sufrió un ataque a su distribución en marzo de 2026.

## Alternativas

- **Límite de tamaño en un middleware de Django:** corre cuando el cuerpo ya está en disco.
- **Límite en el proxy:** no se controla en el plan gratuito de Render, y en local no hay proxy.
- **Tomar `X-Forwarded-For` de derecha a izquierda:** depende de cuántos proxies haya, que puede cambiar sin aviso.
- **Fallar en CI también con lo que no tiene arreglo:** bloquearía cada PR sin que se pueda hacer nada.

## Consecuencias

- Una ruta nueva que reciba archivos debe agregarse a `UPLOAD_PATHS`, en `config/asgi.py`.
- Fuera de Cloudflare hay que definir `CLIENT_IP_HEADER` con el encabezado del proxy que se use, y comprobar que ese proxy lo reescribe.
- Al publicar en la fase 10 hay que comprobar en Render que un `CF-Connecting-IP` inventado no llega a Docta.
- CI puede fallar por una vulnerabilidad nueva sin que el código haya cambiado.
