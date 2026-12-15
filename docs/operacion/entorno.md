# Preparar el entorno

Para Windows 11 con WSL2. Espacio libre recomendado: 30 GB.

## 1. Docker Desktop

```powershell
winget install --id Docker.DockerDesktop --exact
```

Reinicia Windows si lo pide, abre Docker Desktop y espera a que indique que está en ejecución. Comprueba:

```powershell
docker run --rm hello-world
```

## 2. Cloudflare Workers AI

Cuenta gratuita, **sin contratar el plan de pago**: así, al agotar la cuota diaria, las llamadas fallan en vez de cobrarse.

1. Crea la cuenta en <https://dash.cloudflare.com/sign-up>.
2. Copia el identificador de la cuenta (Account ID).
3. Crea un token de API con la plantilla **Workers AI**, sin otros permisos.
4. Guarda ambos valores en el archivo `.env` del proyecto, que git ignora:

```ini
CLOUDFLARE_ACCOUNT_ID=
CLOUDFLARE_API_TOKEN=
```

El token es como una contraseña: no se sube a GitHub ni se comparte en el chat. Conviene usar uno para desarrollo y otro para Render. Ambos gastan la misma cuota.

## 3. Límite de memoria de WSL

Por defecto Docker toma hasta 8 GB, la mitad de la RAM. Basta mientras la computadora no se vuelva lenta; si pasa, limítalo. Crea `C:\Users\<usuario>\.wslconfig` con:

```ini
[wsl2]
memory=6GB
processors=6
swap=4GB
```

Aplica el cambio con Docker Desktop cerrado:

```powershell
wsl --shutdown
```

## Puertos

| Servicio | Puerto en Windows |
|---|---|
| Aplicación | 8000 |
| PostgreSQL del proyecto | **5434** (5432 y 5433 los usan las instalaciones locales) |
| Redis | 6379 |

## Lista de cierre de la fase 0

- [x] `docker run --rm hello-world` termina bien (Docker 29.10.1)
- [x] `pgvector/pgvector:pg17` levanta PostgreSQL 17.12 con pgvector 1.0.0, índice HNSW e `iterative_scan`
- [x] Una llamada de prueba a Cloudflare responde (`python scripts/check_ai.py`)
- [x] Alcance, historias y reglas de visibilidad aprobados (14/12/2026)
