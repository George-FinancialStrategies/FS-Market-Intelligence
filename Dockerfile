# syntax=docker/dockerfile:1
#
# FS Market Intelligence: one image serving the API and the built web app.
# NOTE: this file could not be built or run on the development machine (Docker is not installed there).
#       It follows the same steps as the Windows setup, which is tested. Build it once and run the
#       "Docker" checklist in README.md before relying on it.

# ---- 1. build the web app -------------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /src/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/ ./
RUN npm run build

# ---- 2. runtime -----------------------------------------------------------------------------
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FS_DB_PATH=/data/fsmi.db \
    FS_PROVIDER=fixture
WORKDIR /app

# Editable install on purpose: the app locates migrations/, config/ and apps/web/dist relative to the source tree.
COPY pyproject.toml ./
COPY apps/api apps/api
COPY migrations migrations
COPY config config
COPY scripts scripts
RUN pip install -e . \
 && (pip install "ta-lib>=0.6" || echo "TA-Lib wheel unavailable here: using the built-in indicator engine (identical results)")
COPY --from=web /src/apps/web/dist apps/web/dist

# Run as an unprivileged user; /data holds the SQLite database and survives container upgrades.
RUN useradd --system --uid 10001 --home-dir /app fsmi \
 && mkdir -p /data && chown fsmi /data
USER fsmi
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

# 0.0.0.0 is correct INSIDE the container; docker-compose.yml publishes the port on 127.0.0.1 only.
CMD ["uvicorn", "--factory", "app.main:asgi", "--app-dir", "apps/api", "--host", "0.0.0.0", "--port", "8000"]
