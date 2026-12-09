# The whole product in one container, for hosting (DECISIONS.md D-82).
# The database lives inside the container: it is rebuilt with the demo data on every start.

FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY . .
COPY --from=web /web/dist web/dist
ENV PATH="/app/.venv/bin:$PATH" EXTERNAL_CALLS=live GMAIL_DIR=/tmp/gmail
# Demo data is read by the built-in sample reader, so starting up spends nothing.
CMD ["sh", "-c", "EXTERNAL_CALLS=replay python -m app.demo.seed; python -m app.gmail.hosted; exec uvicorn app.api.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
