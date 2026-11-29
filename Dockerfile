# Single combined image: FastAPI serves both the API (under /api) and the
# built frontend static files. No SSL here -- put a reverse proxy in front.

FROM node:22-slim AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build


FROM python:3.12-slim-bookworm AS backend

# exiftool is the only genuinely external native dependency -- rawpy and
# pillow-heif ship their own bundled shared libraries (libraw, libheif,
# libjpeg, etc.) inside their wheels. tzdata lets TZ (see .env.example) set
# the local time the scheduled tasks run at.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libimage-exiftool-perl \
        tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-install-project --no-dev

COPY backend/ .
RUN uv sync --frozen --no-dev

COPY --from=frontend-build /frontend/dist ./frontend_dist

ENV PATH="/app/.venv/bin:$PATH" \
    LOG_FORMAT=json

# Logged at startup so a running container can be traced back to its commit.
# CI passes this in; a local `docker compose build` leaves it unset.
ARG GIT_SHA=""
ENV GIT_SHA=${GIT_SHA}

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
