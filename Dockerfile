# syntax=docker/dockerfile:1

# --- Stage 1: build the SPA ---
FROM node:24-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Stage 2: API + static frontend ---
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1

# Mirror the repository layout: settings resolve relative paths against /app.
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/ ./
COPY sample_data/ /app/sample_data/
COPY --from=frontend /src/frontend/dist /app/frontend/dist

# Runs as the image's default user: a non-root user cannot write the ./data bind mount, which
# Docker creates root-owned on Linux (or which belongs to the host user from local dev).
# The port is published on host loopback only.
RUN mkdir -p /app/data

ENV DATA_DIR=/app/data \
    FRONTEND_DIST=/app/frontend/dist \
    HF_HOME=/app/data/hf
EXPOSE 8000
# 0.0.0.0 is container-internal; compose publishes the port on host loopback only.
# One worker: embedded Qdrant must be owned by a single process.
CMD ["uvicorn", "app.main:create_default_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
