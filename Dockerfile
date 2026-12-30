# syntax=docker/dockerfile:1
# FallbackVerdict gateway/worker image. Build from the repository root.
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

LABEL org.opencontainers.image.title="FallbackVerdict" \
      org.opencontainers.image.description="Reproducible evaluation of LLM fallback policies" \
      org.opencontainers.image.source="https://github.com/SergeyGer/FallbackVerdict" \
      org.opencontainers.image.version="1.0.0b4" \
      org.opencontainers.image.licenses="Apache-2.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FV_CONFIG_FILE=/app/config/routes.yaml \
    FV_DATA_DIR=/app/var

WORKDIR /app

RUN groupadd --system --gid 10001 fallbackverdict \
    && useradd --system --uid 10001 --gid fallbackverdict --home-dir /app --shell /usr/sbin/nologin fallbackverdict

COPY pyproject.toml README.md LICENSE ./
COPY backend ./backend
COPY eval ./eval
COPY config ./config
COPY examples ./examples
COPY schemas ./schemas
COPY scripts ./scripts
COPY FallbackVerdict_Acceptance_Example.py ./

RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir . \
    && rm -rf /app/build /app/fallback_verdict.egg-info \
    && mkdir -p /app/var \
    && chown -R fallbackverdict:fallbackverdict /app

USER fallbackverdict

VOLUME ["/app/var"]
EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health/live', timeout=2)"]

CMD ["fv", "serve", "--host", "0.0.0.0", "--port", "8080"]
