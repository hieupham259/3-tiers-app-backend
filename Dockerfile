# syntax=docker/dockerfile:1.7

# --- Builder stage: install dependencies into a clean prefix --------------------
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# Build deps for psycopg2 + asyncpg (libpq + a C toolchain).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential \
      libpq-dev \
 && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./

# Install runtime deps into /install so we can copy them into the final image.
RUN pip install --prefix=/install \
      "fastapi>=0.115,<1.0" \
      "uvicorn[standard]>=0.32,<1.0" \
      "sqlalchemy[asyncio]>=2.0,<3.0" \
      "asyncpg>=0.30,<1.0" \
      "alembic>=1.14,<2.0" \
      "psycopg2-binary>=2.9,<3.0" \
      "pydantic>=2.9,<3.0" \
      "pydantic-settings>=2.6,<3.0" \
      "structlog>=24.4,<25.0" \
      "boto3>=1.35,<2.0" \
      "httpx>=0.27,<1.0"

# --- Runtime stage: minimal, non-root, contains curl for ECS healthcheck --------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

# curl is required by the ECS task definition's container healthCheck:
#   curl -f http://localhost:8080/health
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      curl \
      libpq5 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 1000 app \
 && useradd --system --uid 1000 --gid app --shell /usr/sbin/nologin app

COPY --from=builder /install /usr/local

WORKDIR /app
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini

USER app

EXPOSE 8080

# Container-level healthcheck mirrors the ECS task definition contract.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://localhost:${PORT}/health || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips=*"]
