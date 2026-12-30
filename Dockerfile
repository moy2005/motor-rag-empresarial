# syntax=docker/dockerfile:1.7
FROM ghcr.io/astral-sh/uv:0.13.0 AS uv

# Lo que corre en producción: sin pip ni uv, que solo sirven para instalar (ADR 0035).
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/opt/venv/bin:$PATH"
RUN python -m pip uninstall --yes --root-user-action=ignore pip \
    && rm -rf /usr/local/lib/python3.13/ensurepip \
    && useradd --create-home --uid 10001 app
WORKDIR /app

FROM runtime AS base
COPY --from=uv /uv /usr/local/bin/uv

FROM base AS dev
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-project
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked && chown -R app:app /app
USER app
CMD ["uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000"]

# Extractor aislado (ADR 0017): LibreOffice para Word y Tesseract para escaneos. Sin red ni
# base de datos; recibe un archivo y devuelve sus páginas.
FROM runtime AS extractor-tools
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libreoffice-writer-nogui tesseract-ocr tesseract-ocr-spa fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

FROM extractor-tools AS extractor-dev
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-project
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked && chown -R app:app /app
USER app
ENV HOME=/tmp

FROM base AS extractor-build
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable

FROM extractor-tools AS extractor
COPY --from=extractor-build /opt/venv /opt/venv
USER app
ENV HOME=/tmp
EXPOSE 8001
CMD ["python", "-m", "motor_rag.ingestion.interface.extractor_server"]

# Recorrido completo en un navegador de verdad (tests/e2e). Solo para pruebas.
FROM base AS e2e
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --group e2e --no-install-project
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --group e2e \
    && chown -R app:app /app
USER app
CMD ["pytest", "tests/e2e", "-p", "no:cacheprovider"]

FROM base AS production-build
# Aparte: así un cambio de código no vuelve a bajar 17 MB.
COPY scripts/fetch_tokenizer.py ./scripts/
RUN python scripts/fetch_tokenizer.py
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable \
    && DJANGO_SECRET_KEY=build-only DATABASE_URL=postgres://build@localhost/build \
       DJANGO_SETTINGS_MODULE=config.settings.local python manage.py collectstatic --noinput

FROM runtime AS production
ENV DJANGO_SETTINGS_MODULE=config.settings.production
COPY --from=production-build /opt/venv /opt/venv
# El código es de root: quien tome el proceso no lo puede cambiar. Solo se escriben los archivos.
COPY --from=production-build /app /app
RUN mkdir -p media && chown app:app media
USER app
EXPOSE 8000
CMD ["sh", "-c", "uvicorn config.asgi:application --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers --ws-max-size 65536 --lifespan off"]

# Todo en un contenedor, para un alojamiento que da un solo servicio (ADR 0039).
FROM production AS single
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends valkey-server \
    && rm -rf /var/lib/apt/lists/*
# El commit, para saber desde fuera qué versión atiende (/health/live).
ARG VERSION=""
ENV DOCTA_VERSION=$VERSION
USER app
CMD ["bash", "infra/unico/arrancar.sh"]
